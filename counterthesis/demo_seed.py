"""Seed the sample workspace: completed sample runs a new user can explore.

The engine supplies the history (fictional ``.DEMO`` companies, simulated
prices); this module stores each entry as a finished run flagged ``is_demo``.
Entries get a stable id derived from their position, so seeding again, on any
later day, never duplicates the sample workspace.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import UTC, date, datetime, timedelta
from typing import Any

from counterthesis.contracts import (
    ANALYST_SECTION,
    ANALYSTS,
    EV_STATS,
    ValidationError,
    normalize_rating,
    utc_today,
)
from counterthesis.engine_port import EnginePort
from counterthesis.run_events import clean_event
from counterthesis.run_request import build_run_request
from counterthesis.run_store import TIME_FORMAT, RunStore, is_backdated
from counterthesis.settings_store import SettingsStore
from counterthesis.symbols import SymbolRules

logger = logging.getLogger(__name__)

SEED_SOURCE = "demo"


def seed_run_id(index: int) -> str:
    """The id of the ``index``-th bundled sample run (same shape as any run id)."""
    digest = hashlib.sha256(f"counterthesis-sample-history-{index}".encode("ascii")).hexdigest()
    return f"run_{digest[:12]}"


def seed_demo_history(
    store: RunStore,
    settings: SettingsStore,
    engine: EnginePort,
    symbols: SymbolRules,
    *,
    today: date | None = None,
) -> int:
    """Insert the sample runs that are not stored yet. Returns how many were added."""
    today = today or utc_today()
    seeded = 0
    for index, entry in enumerate(engine.demo_history(today)):
        sections = {key: text for key, text in (entry.get("sections") or {}).items() if isinstance(text, str)}
        analysts = [analyst for analyst in ANALYSTS if ANALYST_SECTION[analyst] in sections]
        try:
            request = build_run_request(
                {
                    "ticker": entry.get("ticker"),
                    "trade_date": entry.get("trade_date"),
                    "analysts": analysts or None,
                    "demo": True,
                },
                settings,
                engine,
                symbols,
                today=today,
            )
        except ValidationError as exc:
            logger.warning("Skipped sample run %d: %s", index, exc.message)
            continue
        stats = clean_event(EV_STATS, entry.get("stats") or {}) or {}
        created = _created_at(entry.get("created_at"), request.trade_date)
        finished = created + timedelta(seconds=round(stats.get("elapsed_s", 0.0)))
        created_at = created.strftime(TIME_FORMAT)
        inserted = store.insert_finished(
            seed_run_id(index),
            request,
            source=SEED_SOURCE,
            backdated=is_backdated(request.trade_date, created_at),
            created_at=created_at,
            finished_at=finished.strftime(TIME_FORMAT),
            rating=normalize_rating(entry.get("rating")),
            stats=stats,
            sections=sections,
        )
        seeded += int(inserted)
    return seeded


def _created_at(value: Any, trade_date: str) -> datetime:
    """The entry's creation time in UTC; the evening of its trade date if absent."""
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            parsed = None
        if parsed is not None:
            return (parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)).astimezone(UTC)
    return datetime.fromisoformat(f"{trade_date}T21:00:00+00:00")
