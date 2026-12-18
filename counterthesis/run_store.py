"""SQL for runs: the run rows, their mirrored sections and agents, the event log.

Every event is appended with the next sequence number of its run and mirrored
into ``run_sections`` / ``run_agents`` / the stats columns in the same
transaction, so the rows always equal the replay of the stored events.

Rating codes are stored as the engine gave them. ``rating_label``, their
wording for people, is added when a payload is read, in the vocabulary in
force at that moment.
"""

from __future__ import annotations

import builtins
import json
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from counterthesis.contracts import (
    AGENT_TEAM,
    AGENTS,
    ANALYST_AGENT,
    DEFAULT_RATING_VOCABULARY,
    EV_AGENT_STATUS,
    EV_DECISION,
    EV_DONE,
    EV_RUN_STATUS,
    EV_SECTION,
    EV_STATS,
    SECTIONS,
    RunRequest,
    iso_now,
    rating_label,
    utc_now,
)
from counterthesis.db import Database

TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
ACTIVE_STATUSES = ("queued", "running")
# A run counts as backdated when its trade date is more than this many
# calendar days before the UTC date it was created on (see schema.sql). One
# day of slack keeps evening runs west of UTC, dated "today", in the live record.
BACKDATED_AFTER_DAYS = 1


@dataclass(frozen=True)
class StoredEvent:
    seq: int
    ts: str
    type: str
    data: str  # the payload as stored JSON text

    def to_json(self) -> str:
        """The wire form ``{"seq","ts","type","data"}`` without re-parsing the payload."""
        return f'{{"seq":{self.seq},"ts":{json.dumps(self.ts)},"type":{json.dumps(self.type)},"data":{self.data}}}'


def participating_agents(analysts: Sequence[str]) -> list[str]:
    """Agents that take part in a run with these analysts, in pipeline order."""
    chosen = {ANALYST_AGENT[analyst] for analyst in analysts}
    analyst_agents = set(ANALYST_AGENT.values())
    return [agent for agent in AGENTS if agent not in analyst_agents or agent in chosen]


def is_backdated(trade_date: str, created_at: str) -> bool:
    """True when the analysis date lies well before the UTC day the run was created on."""
    created_on = date.fromisoformat(created_at[:10])
    return (created_on - date.fromisoformat(trade_date)).days > BACKDATED_AFTER_DAYS


def parse_time(value: str) -> datetime:
    return datetime.strptime(value, TIME_FORMAT).replace(tzinfo=UTC)


def summary_from_row(
    row: sqlite3.Row, now: datetime | None = None, vocabulary: str = DEFAULT_RATING_VOCABULARY
) -> dict[str, Any]:
    """The run object in summary form (API.md)."""
    return {
        "id": row["id"],
        "ticker": row["ticker"],
        "trade_date": row["trade_date"],
        "status": row["status"],
        "source": row["source"],
        "is_demo": bool(row["is_demo"]),
        "backdated": bool(row["backdated"]),
        "rating": row["rating"],
        "rating_label": rating_label(row["rating"], vocabulary),
        "error_code": row["error_code"],
        "error": row["error"],
        "params": json.loads(row["params_json"]),
        "stats": {
            "llm_calls": row["llm_calls"],
            "tool_calls": row["tool_calls"],
            "tokens_in": row["tokens_in"],
            "tokens_out": row["tokens_out"],
            "est_cost_usd": row["est_cost_usd"],
            "elapsed_s": _elapsed_seconds(row, now),
        },
        "note": row["note"],
        "pinned": bool(row["pinned"]),
        "batch_id": row["batch_id"],
        "schedule_id": row["schedule_id"],
        "created_at": row["created_at"],
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
    }


def _elapsed_seconds(row: sqlite3.Row, now: datetime | None) -> float:
    if not row["started_at"]:
        return 0.0
    end = parse_time(row["finished_at"]) if row["finished_at"] else (now or utc_now())
    return max(0.0, (end - parse_time(row["started_at"])).total_seconds())


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def _labelled(event: StoredEvent, vocabulary: str) -> StoredEvent:
    """A ``decision`` event with the wording of its rating added."""
    data = json.loads(event.data)
    data["rating_label"] = rating_label(data.get("rating"), vocabulary)
    return StoredEvent(event.seq, event.ts, event.type, _dumps(data))


class RunStore:
    def __init__(self, db: Database, vocabulary: Callable[[], str] = lambda: DEFAULT_RATING_VOCABULARY) -> None:
        """``vocabulary`` returns the rating vocabulary in force (``settings.display``)."""
        self._db = db
        self._vocabulary = vocabulary

    # -- creating ----------------------------------------------------------

    def insert_queued(
        self,
        run_id: str,
        request: RunRequest,
        *,
        source: str,
        backdated: bool,
        batch_id: str | None,
        schedule_id: str | None,
        created_at: str,
        data_sources: Sequence[str] = (),
    ) -> None:
        """Store a new run. ``data_sources`` (ids of ``notices.DATA_SOURCES``) is kept in its params."""
        with self._db.transaction() as conn:
            self._insert_run(
                conn, run_id, request, status="queued", source=source, backdated=backdated,
                batch_id=batch_id, schedule_id=schedule_id, created_at=created_at, data_sources=data_sources,
            )
            self._seed_agents(conn, run_id, request, "pending", created_at)
            self._insert_event(conn, run_id, EV_RUN_STATUS, {"status": "queued", "error": None}, created_at)

    def insert_finished(
        self,
        run_id: str,
        request: RunRequest,
        *,
        source: str,
        backdated: bool,
        created_at: str,
        finished_at: str,
        rating: str | None,
        stats: Mapping[str, Any],
        sections: Mapping[str, str],
    ) -> bool:
        """Insert a completed run with its report in one step. False if the id exists."""
        with self._db.transaction() as conn:
            if conn.execute("SELECT 1 FROM runs WHERE id = ?", (run_id,)).fetchone() is not None:
                return False
            self._insert_run(
                conn, run_id, request, status="completed", source=source, backdated=backdated,
                batch_id=None, schedule_id=None, created_at=created_at, data_sources=(),
            )
            conn.execute(
                "UPDATE runs SET started_at = ?, finished_at = ? WHERE id = ?", (created_at, finished_at, run_id)
            )
            self._seed_agents(conn, run_id, request, "completed", finished_at)
            for section in SECTIONS:
                if sections.get(section.key):
                    self._mirror_section(conn, run_id, {"key": section.key, "content": sections[section.key]}, finished_at)
            for event_type, payload in (
                (EV_STATS, dict(stats)),
                (EV_DECISION, {"rating": rating}),
                (EV_RUN_STATUS, {"status": "completed", "error": None}),
                (EV_DONE, {"status": "completed"}),
            ):
                self._insert_event(conn, run_id, event_type, payload, finished_at)
                self._mirror(conn, run_id, event_type, payload, finished_at)
        return True

    def _insert_run(
        self,
        conn: sqlite3.Connection,
        run_id: str,
        request: RunRequest,
        *,
        status: str,
        source: str,
        backdated: bool,
        batch_id: str | None,
        schedule_id: str | None,
        created_at: str,
        data_sources: Sequence[str],
    ) -> None:
        params = {**request.to_params(), "data_sources": list(data_sources)}
        conn.execute(
            "INSERT INTO runs (id, ticker, trade_date, status, source, is_demo, backdated, params_json, "
            "batch_id, schedule_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run_id, request.ticker, request.trade_date, status, source, int(request.demo), int(backdated),
                _dumps(params), batch_id, schedule_id, created_at,
            ),
        )

    def _seed_agents(self, conn: sqlite3.Connection, run_id: str, request: RunRequest, status: str, ts: str) -> None:
        conn.executemany(
            "INSERT INTO run_agents (run_id, agent, status, updated_at) VALUES (?, ?, ?, ?)",
            [(run_id, agent, status, ts) for agent in participating_agents(request.analysts)],
        )

    # -- events ------------------------------------------------------------

    def append_event(self, run_id: str, event_type: str, payload: Mapping[str, Any]) -> int | None:
        """Store one event with the run's next sequence number and mirror it.

        Returns ``None`` and stores nothing when the run is finished or gone,
        so ``done`` always stays the last event of a run.
        """
        ts = iso_now()
        with self._db.transaction() as conn:
            row = conn.execute("SELECT status FROM runs WHERE id = ?", (run_id,)).fetchone()
            if row is None or row["status"] not in ACTIVE_STATUSES:
                return None
            seq = self._insert_event(conn, run_id, event_type, payload, ts)
            self._mirror(conn, run_id, event_type, payload, ts)
        return seq

    def _insert_event(
        self, conn: sqlite3.Connection, run_id: str, event_type: str, payload: Mapping[str, Any], ts: str
    ) -> int:
        seq = int(
            conn.execute(
                "SELECT COALESCE(MAX(seq), 0) + 1 FROM run_events WHERE run_id = ?", (run_id,)
            ).fetchone()[0]
        )
        conn.execute(
            "INSERT INTO run_events (run_id, seq, ts, type, data) VALUES (?, ?, ?, ?, ?)",
            (run_id, seq, ts, event_type, _dumps(payload)),
        )
        return seq

    def _mirror(
        self, conn: sqlite3.Connection, run_id: str, event_type: str, payload: Mapping[str, Any], ts: str
    ) -> None:
        if event_type == EV_AGENT_STATUS:
            conn.execute(
                "INSERT INTO run_agents (run_id, agent, status, updated_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT (run_id, agent) DO UPDATE SET status = excluded.status, updated_at = excluded.updated_at",
                (run_id, payload["agent"], payload["status"], ts),
            )
        elif event_type == EV_SECTION:
            self._mirror_section(conn, run_id, payload, ts)
        elif event_type == EV_STATS:
            conn.execute(
                "UPDATE runs SET llm_calls = ?, tool_calls = ?, tokens_in = ?, tokens_out = ?, est_cost_usd = ? "
                "WHERE id = ?",
                (
                    payload.get("llm_calls", 0), payload.get("tool_calls", 0), payload.get("tokens_in", 0),
                    payload.get("tokens_out", 0), payload.get("est_cost_usd"), run_id,
                ),
            )
        elif event_type == EV_DECISION:
            conn.execute("UPDATE runs SET rating = ? WHERE id = ?", (payload.get("rating"), run_id))

    @staticmethod
    def _mirror_section(conn: sqlite3.Connection, run_id: str, payload: Mapping[str, Any], ts: str) -> None:
        conn.execute(
            "INSERT INTO run_sections (run_id, key, content, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (run_id, key) DO UPDATE SET content = excluded.content, updated_at = excluded.updated_at",
            (run_id, payload["key"], payload["content"], ts),
        )

    def events_after(self, run_id: str, after: int, limit: int) -> builtins.list[StoredEvent]:
        rows = self._db.query(
            "SELECT seq, ts, type, data FROM run_events WHERE run_id = ? AND seq > ? ORDER BY seq LIMIT ?",
            (run_id, after, limit),
        )
        events = [StoredEvent(row["seq"], row["ts"], row["type"], row["data"]) for row in rows]
        if any(event.type == EV_DECISION for event in events):
            vocabulary = self._vocabulary()
            events = [_labelled(event, vocabulary) if event.type == EV_DECISION else event for event in events]
        return events

    # -- status transitions ------------------------------------------------

    def mark_running(self, run_id: str) -> bool:
        """queued -> running. False when the run is gone or no longer queued."""
        ts = iso_now()
        with self._db.transaction() as conn:
            updated = conn.execute(
                "UPDATE runs SET status = 'running', started_at = ? WHERE id = ? AND status = 'queued'",
                (ts, run_id),
            ).rowcount
            if updated != 1:
                return False
            self._insert_event(conn, run_id, EV_RUN_STATUS, {"status": "running", "error": None}, ts)
        return True

    def finish(
        self, run_id: str, status: str, *, error_code: str | None = None, error: str | None = None
    ) -> bool:
        """Move an unfinished run to a terminal status and close its event log.

        A run that did not complete keeps no rating. False when the run is
        gone or was already finished.
        """
        ts = iso_now()
        with self._db.transaction() as conn:
            updated = conn.execute(
                "UPDATE runs SET status = ?, error_code = ?, error = ?, finished_at = ?, "
                "rating = CASE WHEN ? = 'completed' THEN rating ELSE NULL END "
                "WHERE id = ? AND status IN ('queued', 'running')",
                (status, error_code, error, ts, status, run_id),
            ).rowcount
            if updated != 1:
                return False
            self._insert_event(conn, run_id, EV_RUN_STATUS, {"status": status, "error": error}, ts)
            self._insert_event(conn, run_id, EV_DONE, {"status": status}, ts)
        return True

    # -- reading -----------------------------------------------------------

    def row(self, run_id: str) -> sqlite3.Row | None:
        return self._db.query_one("SELECT * FROM runs WHERE id = ?", (run_id,))

    def status(self, run_id: str) -> str | None:
        status: str | None = self._db.scalar("SELECT status FROM runs WHERE id = ?", (run_id,))
        return status

    def summary(self, run_id: str) -> dict[str, Any] | None:
        row = self.row(run_id)
        return summary_from_row(row, vocabulary=self._vocabulary()) if row is not None else None

    def detail(self, run_id: str) -> dict[str, Any] | None:
        # last_seq is read first: the rows read after it are at least that
        # fresh, so a client that streams from last_seq misses nothing.
        last_seq = self._db.scalar("SELECT COALESCE(MAX(seq), 0) FROM run_events WHERE run_id = ?", (run_id,))
        row = self.row(run_id)
        if row is None:
            return None
        agents = self.agents(run_id)
        sections = {
            section["key"]: section
            for section in self._db.query(
                "SELECT key, content, updated_at FROM run_sections WHERE run_id = ?", (run_id,)
            )
        }
        detail = summary_from_row(row, vocabulary=self._vocabulary())
        detail["agents"] = [
            {"agent": agent, "team": AGENT_TEAM[agent], "status": agents[agent]} for agent in AGENTS if agent in agents
        ]
        detail["sections"] = [
            {
                "key": section.key,
                "title": section.title,
                "agent": section.agent,
                "content": sections[section.key]["content"],
                "updated_at": sections[section.key]["updated_at"],
            }
            for section in SECTIONS
            if section.key in sections and sections[section.key]["content"]
        ]
        detail["last_seq"] = last_seq
        return detail

    def agents(self, run_id: str) -> dict[str, str]:
        rows = self._db.query("SELECT agent, status FROM run_agents WHERE run_id = ?", (run_id,))
        return {row["agent"]: row["status"] for row in rows}

    def sections(self, run_id: str) -> dict[str, str]:
        rows = self._db.query("SELECT key, content FROM run_sections WHERE run_id = ?", (run_id,))
        return {row["key"]: row["content"] for row in rows}

    def list(
        self,
        *,
        limit: int,
        offset: int,
        ticker: str | None = None,
        status: str | None = None,
        rating: str | None = None,
        unrated: bool = False,
        is_demo: bool | None = None,
        text: str | None = None,
        batch_id: str | None = None,
    ) -> tuple[builtins.list[dict[str, Any]], int]:
        """One page of run summaries (pinned first, then newest) and the total."""
        where: list[str] = []
        params: list[Any] = []
        for column, value in (("ticker", ticker), ("status", status), ("rating", rating), ("batch_id", batch_id)):
            if value is not None:
                where.append(f"{column} = ?")
                params.append(value)
        if unrated:
            where.append("rating IS NULL AND status = 'completed'")
        if is_demo is not None:
            where.append("is_demo = ?")
            params.append(int(is_demo))
        if text:
            pattern = "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            where.append("(ticker LIKE ? ESCAPE '\\' OR note LIKE ? ESCAPE '\\')")
            params.extend([pattern, pattern])
        clause = f" WHERE {' AND '.join(where)}" if where else ""
        total = self._db.scalar(f"SELECT COUNT(*) FROM runs{clause}", params)
        rows = self._db.query(
            f"SELECT * FROM runs{clause} ORDER BY pinned DESC, created_at DESC, rowid DESC LIMIT ? OFFSET ?",
            [*params, limit, offset],
        )
        now, vocabulary = utc_now(), self._vocabulary()
        return [summary_from_row(row, now, vocabulary) for row in rows], total

    def recent_completed(self, limit: int) -> builtins.list[dict[str, Any]]:
        """Summaries of the latest completed live (non-sample) runs, newest first."""
        rows = self._db.query(
            "SELECT * FROM runs WHERE status = 'completed' AND is_demo = 0 "
            "ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (limit,),
        )
        return [summary_from_row(row) for row in rows]

    def unfinished_ids(self) -> builtins.list[str]:
        rows = self._db.query("SELECT id FROM runs WHERE status IN ('queued', 'running') ORDER BY rowid")
        return [row["id"] for row in rows]

    def count_queued(self) -> int:
        return int(self._db.scalar("SELECT COUNT(*) FROM runs WHERE status = 'queued'"))

    def demo_ids(self) -> builtins.list[str]:
        return [row["id"] for row in self._db.query("SELECT id FROM runs WHERE is_demo = 1 ORDER BY rowid")]

    # -- editing -----------------------------------------------------------

    def update(self, run_id: str, *, note: str | None, pinned: bool | None) -> None:
        if note is not None:
            self._db.execute("UPDATE runs SET note = ? WHERE id = ?", (note, run_id))
        if pinned is not None:
            self._db.execute("UPDATE runs SET pinned = ? WHERE id = ?", (int(pinned), run_id))

    def delete(self, run_id: str) -> bool:
        return self._db.execute("DELETE FROM runs WHERE id = ?", (run_id,)).rowcount > 0
