"""Run orchestration: queue, worker threads, event persistence and fan-out.

Engines are blocking and slow (minutes of model calls), so each run executes
on its own worker thread, at most ``runtime.max_concurrent_runs`` at a time;
the rest wait in a FIFO queue. The event loop is never blocked: workers write
to SQLite and wake SSE subscribers through :class:`EventHub`.
"""

from __future__ import annotations

import builtins
import json
import logging
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from counterthesis.acknowledgement import Acknowledgement
from counterthesis.config import Config
from counterthesis.contracts import (
    EV_AGENT_STATUS,
    EV_DECISION,
    EV_MESSAGE,
    EV_SECTION,
    EV_STATS,
    RATINGS,
    RUN_SOURCES,
    RUN_STATUSES,
    SECTION_BY_KEY,
    TERMINAL_STATUSES,
    EngineContext,
    EngineError,
    RunCancelled,
    RunRequest,
    RunResult,
    ValidationError,
    is_demo_ticker,
    iso_now,
    new_id,
    normalize_ticker,
)
from counterthesis.db import Database
from counterthesis.demo_seed import seed_demo_history
from counterthesis.engine_port import EnginePort
from counterthesis.errors import ApiError, conflict, not_found, rate_limited, unavailable
from counterthesis.event_hub import EventHub
from counterthesis.run_events import agent_payload, clean_event, section_payload, system_message
from counterthesis.run_notices import KEYED_SOURCES, data_sources_for, run_notices
from counterthesis.run_request import build_run_request, require_api_key
from counterthesis.run_store import RunStore, StoredEvent, is_backdated
from counterthesis.security import secure_mkdir
from counterthesis.settings_store import SettingsStore
from counterthesis.symbols import SymbolRules

logger = logging.getLogger(__name__)

MAX_QUEUED_RUNS = 50
MAX_NOTE_CHARS = 5000
MAX_ERROR_CHARS = 2000
COST_HISTORY_SCAN = 200
COST_HISTORY_RUNS = 50

INTERRUPTED_CODE = "interrupted"
INTERRUPTED_MESSAGE = (
    "The server stopped before this analysis finished, so it has no result. Start it again to get one."
)
ENGINE_FAILURE_CODE = "engine_failure"
UNEXPECTED_MESSAGE = (
    "The analysis stopped because of an unexpected error. The details are in the server log."
)
CANCEL_NOTICE = "Cancellation requested. The analysis stops when the current step returns."

RunListener = Callable[[str, dict[str, Any]], None]

_UNSET: Any = object()


@dataclass
class _ActiveRun:
    """In-memory state of a run that has a worker thread."""

    run_id: str
    cancel: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread = field(init=False)
    cancel_requested: bool = False  # the user asked for it
    interrupted: bool = False  # the server is shutting down
    discarded: bool = False  # deleted or abandoned: nothing more is written
    decision: Any = _UNSET
    stats: dict[str, Any] | None = None


class RunManager:
    def __init__(
        self,
        db: Database,
        settings: SettingsStore,
        engine: EnginePort,
        config: Config,
        *,
        symbols: SymbolRules,
        acknowledgement: Acknowledgement,
        vendor_name: str | None = None,
    ) -> None:
        """``vendor_name`` is the seller named in the report disclaimer (``vendor.json``)."""
        self._db = db
        self._store = RunStore(db, settings.rating_vocabulary)
        self._settings = settings
        self._engine = engine
        self._config = config
        self._symbols = symbols
        self._acknowledgement = acknowledgement
        self._vendor_name = vendor_name
        self._lock = threading.Lock()
        self._queue: deque[str] = deque()
        self._active: dict[str, _ActiveRun] = {}
        self._stopping = False
        self.hub = EventHub()
        self.listeners: list[RunListener] = []

    # -- lifecycle ---------------------------------------------------------

    def start(self) -> None:
        """Accept work, after closing the runs a previous process left unfinished."""
        with self._lock:
            self._stopping = False
            known = set(self._queue) | set(self._active)
        self.hub.open()
        for run_id in self._store.unfinished_ids():
            if run_id not in known:
                logger.warning("Run %s was interrupted by a restart; marking it failed", run_id)
                self._finish_stored(run_id, "failed", INTERRUPTED_CODE, INTERRUPTED_MESSAGE)

    def shutdown(self, timeout: float = 10.0) -> None:
        """Stop accepting work, ask running engines to stop and wait for them.

        Runs that were still waiting or running are recorded as failed with
        the code ``interrupted``: the user did not cancel them.
        """
        with self._lock:
            self._stopping = True
            waiting = list(self._queue)
            self._queue.clear()
            active = list(self._active.values())
            for state in active:
                state.interrupted = True
                state.cancel.set()
        for run_id in waiting:
            self._finish_stored(run_id, "failed", INTERRUPTED_CODE, INTERRUPTED_MESSAGE)
        deadline = time.monotonic() + timeout
        for state in active:
            state.thread.join(max(0.0, deadline - time.monotonic()))
        for state in active:
            if state.thread.is_alive():
                logger.warning("Run %s did not stop within %.0f s; leaving it behind", state.run_id, timeout)
                state.discarded = True
                self._finish_stored(state.run_id, "failed", INTERRUPTED_CODE, INTERRUPTED_MESSAGE)
        self.hub.close()

    def kick(self) -> None:
        """Start waiting runs if there is room (call after raising the concurrency limit)."""
        self._dispatch()

    def add_listener(self, listener: RunListener) -> None:
        """Call ``listener(event_name, run_summary)`` on run lifecycle changes.

        Events: ``run.created``, ``run.started``, ``run.completed``,
        ``run.failed``, ``run.cancelled`` and ``run.deleted``. Listeners run on
        the thread that made the change (usually a worker) and should return
        quickly; an exception is logged and does not affect the run.
        """
        self.listeners.append(listener)

    # -- commands ----------------------------------------------------------

    def build_request(self, payload: Any, *, require_key: bool = True) -> RunRequest:
        return build_run_request(payload, self._settings, self._engine, self._symbols, require_key=require_key)

    def create_run(
        self,
        payload: Any,
        *,
        source: str = "manual",
        batch_id: str | None = None,
        schedule_id: str | None = None,
    ) -> dict[str, Any]:
        """Validate, store and queue one analysis. Returns the run detail.

        Any ticker but a sample one needs the notices to have been accepted
        (409 ``acknowledgement_required``); a live analysis also needs a key
        for its provider.
        """
        if source not in RUN_SOURCES:
            raise ValueError(f"unknown run source: {source!r}")
        if self._stopping:
            raise unavailable("The server is shutting down. Try again once it is back.")
        request = self.build_request(payload, require_key=False)
        if not is_demo_ticker(request.ticker):
            self._acknowledgement.require()
        require_api_key(request, self._settings, self._engine)
        if self._store.count_queued() >= MAX_QUEUED_RUNS:
            raise rate_limited(
                f"{MAX_QUEUED_RUNS} analyses are already waiting to start. Let some finish, then try again."
            )
        run_id = new_id("run")
        created_at = iso_now()
        self._store.insert_queued(
            run_id,
            request,
            source=source,
            backdated=is_backdated(request.trade_date, created_at),
            batch_id=batch_id,
            schedule_id=schedule_id,
            created_at=created_at,
            data_sources=self._data_sources(request),
        )
        self._notify("run.created", run_id)
        with self._lock:
            accepted = not self._stopping
            if accepted:
                self._queue.append(run_id)
        if accepted:
            self._dispatch()
        else:
            self._finish_stored(run_id, "failed", INTERRUPTED_CODE, INTERRUPTED_MESSAGE)
        return self.get(run_id)

    def cancel(self, run_id: str) -> dict[str, Any]:
        """Request cancellation. A waiting run is cancelled at once; a running
        one stops when its engine next checks. 409 for a finished run."""
        status = self._store.status(run_id)
        if status is None:
            raise _unknown_run()
        if status in TERMINAL_STATUSES:
            raise conflict(f"This analysis has already finished ({status}).")
        with self._lock:
            state = self._active.get(run_id)
            first_request = state is not None and not state.cancel_requested
            if state is not None:
                state.cancel_requested = True
                state.cancel.set()
            elif run_id in self._queue:
                self._queue.remove(run_id)
        if state is None:
            self._finish_stored(run_id, "cancelled")
        elif first_request:
            self._append(state, EV_MESSAGE, system_message(CANCEL_NOTICE))
        return self.get(run_id)

    def delete(self, run_id: str) -> None:
        """Delete a run and everything stored for it, cancelling it first if active."""
        summary = self._store.summary(run_id)
        if summary is None:
            raise _unknown_run()
        with self._lock:
            state = self._active.get(run_id)
            if state is not None:
                state.discarded = True
                state.cancel.set()
            elif run_id in self._queue:
                self._queue.remove(run_id)
        self._store.delete(run_id)
        self.hub.notify(run_id)
        self._call_listeners("run.deleted", summary)

    def update(self, run_id: str, *, note: str | None = None, pinned: bool | None = None) -> dict[str, Any]:
        if note is not None and (not isinstance(note, str) or len(note) > MAX_NOTE_CHARS):
            raise ValidationError("note", f"A note is text of up to {MAX_NOTE_CHARS} characters.")
        if pinned is not None and not isinstance(pinned, bool):
            raise ValidationError("pinned", "pinned must be true or false.")
        if self._store.status(run_id) is None:
            raise _unknown_run()
        self._store.update(run_id, note=note, pinned=pinned)
        return self.get(run_id)

    def seed_demo(self, today: date | None = None) -> dict[str, int]:
        """Insert the bundled sample history once. ``{"seeded", "total_demo_runs"}``."""
        seeded = seed_demo_history(self._store, self._settings, self._engine, self._symbols, today=today)
        return {"seeded": seeded, "total_demo_runs": len(self._store.demo_ids())}

    def delete_demo(self) -> int:
        """Delete every sample run, including one that is still running."""
        deleted = 0
        for run_id in self._store.demo_ids():
            try:
                self.delete(run_id)
            except ApiError:
                continue  # removed by another request in the meantime
            deleted += 1
        return deleted

    # -- queries -----------------------------------------------------------

    def get(self, run_id: str) -> dict[str, Any]:
        """The run in detail form, with its AI marker and report disclaimer."""
        detail = self._store.detail(run_id)
        if detail is None:
            raise _unknown_run()
        detail.update(run_notices(detail, self._vendor_name))
        return detail

    def list(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        ticker: str | None = None,
        status: str | None = None,
        rating: str | None = None,
        is_demo: bool | None = None,
        q: str | None = None,
        batch_id: str | None = None,
    ) -> dict[str, Any]:
        """``{"items": [summary...], "total": n}`` ordered pinned first, then newest.

        ``rating`` is one of the five ratings, or ``none`` for completed runs
        without a rating.
        """
        if not 1 <= limit <= 200:
            raise ValidationError("limit", "limit must be between 1 and 200.")
        if offset < 0:
            raise ValidationError("offset", "offset cannot be negative.")
        if status is not None and status not in RUN_STATUSES:
            raise ValidationError("status", f"status must be one of: {', '.join(RUN_STATUSES)}.")
        wanted_rating = rating.strip().upper() if rating else None
        if wanted_rating is not None and wanted_rating not in (*RATINGS, "NONE"):
            raise ValidationError("rating", f"rating must be one of: {', '.join(RATINGS)}, or none.")
        items, total = self._store.list(
            limit=limit,
            offset=offset,
            ticker=normalize_ticker(ticker) if ticker else None,
            status=status,
            rating=wanted_rating if wanted_rating != "NONE" else None,
            unrated=wanted_rating == "NONE",
            is_demo=is_demo,
            text=q.strip() if q else None,
            batch_id=batch_id or None,
        )
        return {"items": items, "total": total}

    def status(self, run_id: str) -> str | None:
        """The run's status, or ``None`` when there is no such run."""
        return self._store.status(run_id)

    def events_after(self, run_id: str, after: int, limit: int = 200) -> builtins.list[StoredEvent]:
        return self._store.events_after(run_id, after, limit)

    def queued_count(self) -> int:
        return self._store.count_queued()

    def cost_history(self, request: RunRequest) -> builtins.list[dict[str, Any]]:
        """What recent completed live runs on the same models cost, newest first.

        One flat record per run (``provider``, ``quick_model``, ``deep_model``,
        ``depth``, ``analysts``, ``est_cost_usd`` and the other usage figures):
        the history ``estimate_run_cost`` reads.
        """
        history: list[dict[str, Any]] = []
        for run in self._store.recent_completed(COST_HISTORY_SCAN):
            params = run["params"]
            models = (params.get("provider"), params.get("quick_model"), params.get("deep_model"))
            if models != (request.provider, request.quick_model, request.deep_model):
                continue
            history.append({
                "ticker": run["ticker"],
                "trade_date": run["trade_date"],
                "finished_at": run["finished_at"],
                "provider": models[0],
                "quick_model": models[1],
                "deep_model": models[2],
                "depth": params.get("depth"),
                "analysts": list(params.get("analysts") or ()),
                **run["stats"],
            })
            if len(history) == COST_HISTORY_RUNS:
                break
        return history

    # -- workers -----------------------------------------------------------

    def _dispatch(self) -> None:
        limit = int(self._settings.runtime()["max_concurrent_runs"])
        unstartable: list[str] = []
        with self._lock:
            while not self._stopping and self._queue and len(self._active) < limit:
                run_id = self._queue.popleft()
                state = _ActiveRun(run_id)
                state.thread = threading.Thread(target=self._work, args=(state,), name=f"ct-{run_id}", daemon=True)
                self._active[run_id] = state
                try:
                    # Started while the lock is held: shutdown, which joins every
                    # registered thread, never meets one that has not started.
                    state.thread.start()
                except RuntimeError:
                    logger.exception("Run %s: could not start a worker thread", run_id)
                    del self._active[run_id]
                    unstartable.append(run_id)
        for run_id in unstartable:
            self._finish_stored(run_id, "failed", ENGINE_FAILURE_CODE, UNEXPECTED_MESSAGE)

    def _work(self, state: _ActiveRun) -> None:
        """Thread body: run one analysis, then free the slot for the next."""
        try:
            self._run(state)
        except BaseException:  # a worker must always leave its run in a terminal state
            logger.exception("Run %s: the worker failed", state.run_id)
            try:
                self._finish(state, "failed", ENGINE_FAILURE_CODE, UNEXPECTED_MESSAGE)
            except Exception:
                logger.exception("Run %s: could not record the failure", state.run_id)
        finally:
            with self._lock:
                self._active.pop(state.run_id, None)
            try:
                self._dispatch()
            except Exception:
                logger.exception("Could not start the next waiting analysis")
            self._db.close_thread()

    def _run(self, state: _ActiveRun) -> None:
        run_id = state.run_id
        if state.cancel.is_set():
            self._finish_stopped(state)
            return
        if not self._store.mark_running(run_id):
            return
        self.hub.notify(run_id)
        self._notify("run.started", run_id)
        row = self._store.row(run_id)
        if row is None:
            return
        request = RunRequest.from_params(json.loads(row["params_json"]))
        try:
            engine = self._engine.get_engine(request, self._engine_context(request))
            result = engine.run(request, lambda kind, data: self._emit(state, kind, data), state.cancel.is_set)
        except RunCancelled:
            self._finish_stopped(state)
        except EngineError as exc:
            logger.info("Run %s failed: %s", run_id, exc.code)
            self._finish(state, "failed", exc.code, exc.message)
        except ApiError as exc:
            self._finish(state, "failed", ENGINE_FAILURE_CODE, exc.message)
        except Exception:
            logger.exception("Run %s failed with an unexpected error", run_id)
            self._finish(state, "failed", ENGINE_FAILURE_CODE, UNEXPECTED_MESSAGE)
        else:
            self._complete(state, result)

    def _data_sources(self, request: RunRequest) -> builtins.list[str]:
        with_key = [name for name in KEYED_SOURCES if self._settings.key_status(name)["configured"]]
        return data_sources_for(request, self._settings.data_vendors(), with_key)

    def _engine_context(self, request: RunRequest) -> EngineContext:
        runtime = self._settings.runtime()
        secure_mkdir(self._config.engine_dir)
        return EngineContext(
            data_dir=str(self._config.engine_dir),
            api_keys={} if request.demo else self._settings.resolved_keys(),
            data_vendors=self._settings.data_vendors(),
            prices=self._settings.price_table(),
            demo_speed=self._config.demo_speed,
            memory_enabled=bool(runtime["memory_log"]),
            sec_user_agent=runtime["sec_user_agent"],
        )

    def _emit(self, state: _ActiveRun, event_type: str, data: Any) -> None:
        """The engine's ``emit`` callback: store, mirror and announce one event."""
        payload = clean_event(event_type, data)
        if payload is None:
            logger.debug("Run %s: dropped a malformed or unknown %r event", state.run_id, event_type)
            return
        self._append(state, event_type, payload)

    def _append(self, state: _ActiveRun, event_type: str, payload: Mapping[str, Any]) -> None:
        if state.discarded:
            return
        if self._store.append_event(state.run_id, event_type, payload) is None:
            if self._store.status(state.run_id) is None:
                # The run was deleted while its engine was still working.
                state.discarded = True
                state.cancel.set()
            return
        if event_type == EV_DECISION:
            state.decision = payload["rating"]
        elif event_type == EV_STATS:
            state.stats = dict(payload)
        self.hub.notify(state.run_id)

    def _complete(self, state: _ActiveRun, result: RunResult) -> None:
        """Bring the stored report in line with the engine's result, then finish.

        Engines normally emit everything as they go; whatever they did not is
        emitted here, so the event log always replays to the final report.
        """
        run_id = state.run_id
        stored_sections = self._store.sections(run_id)
        for key, content in (result.sections or {}).items():
            if key in SECTION_BY_KEY and isinstance(content, str) and content and stored_sections.get(key) != content:
                self._append(state, EV_SECTION, section_payload(key, content))
        stats = clean_event(EV_STATS, result.stats or {})
        if stats is not None and result.stats and stats != state.stats:
            self._append(state, EV_STATS, stats)
        rating = result.rating if result.rating in RATINGS else None
        if state.decision is _UNSET or state.decision != rating:
            self._append(state, EV_DECISION, {"rating": rating})
        for agent, status in self._store.agents(run_id).items():
            if status != "completed":
                self._append(state, EV_AGENT_STATUS, agent_payload(agent, "completed"))
        self._finish(state, "completed")

    def _finish_stopped(self, state: _ActiveRun) -> None:
        if state.interrupted and not state.cancel_requested:
            self._finish(state, "failed", INTERRUPTED_CODE, INTERRUPTED_MESSAGE)
        else:
            self._finish(state, "cancelled")

    def _finish(self, state: _ActiveRun, status: str, code: str | None = None, message: str | None = None) -> None:
        if not state.discarded:
            self._finish_stored(state.run_id, status, code, message)

    def _finish_stored(
        self, run_id: str, status: str, code: str | None = None, message: str | None = None
    ) -> None:
        """Record a terminal status once, wake the streams and tell the listeners."""
        error = message[:MAX_ERROR_CHARS] if message else None
        if self._store.finish(run_id, status, error_code=code, error=error):
            self.hub.notify(run_id)
            self._notify(f"run.{status}", run_id)

    def _notify(self, event: str, run_id: str) -> None:
        summary = self._store.summary(run_id)
        if summary is not None:
            self._call_listeners(event, summary)

    def _call_listeners(self, event: str, summary: dict[str, Any]) -> None:
        for listener in list(self.listeners):
            try:
                listener(event, summary)
            except Exception:
                logger.exception("A run listener failed on %s", event)


def _unknown_run() -> ApiError:
    return not_found("There is no analysis with this id.")
