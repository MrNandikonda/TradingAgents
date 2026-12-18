"""The Server-Sent Events stream of one run.

A stream replays the stored events after the client's cursor, then follows the
run live. It holds no event data of its own: the hub only wakes it, and it
reads what it has not sent yet from the database, so replay and live delivery
are the same code path and nothing can arrive twice or out of order.
"""

from __future__ import annotations

from typing import AsyncIterator, List, Optional, Tuple

from starlette.concurrency import run_in_threadpool

from counterthesis.contracts import EV_DONE, TERMINAL_STATUSES, ValidationError
from counterthesis.run_store import StoredEvent
from counterthesis.runs import RunManager

SSE_MEDIA_TYPE = "text/event-stream"
SSE_KEEPALIVE_SECONDS = 15.0
SSE_BATCH = 200
KEEPALIVE_COMMENT = ": keep-alive\n\n"
# Tells nginx-style proxies to pass events on as they are written.
SSE_HEADERS = {"X-Accel-Buffering": "no"}


def parse_after(value: Optional[str]) -> int:
    """The ``after`` query parameter: a sequence number, 0 when absent."""
    if value is None or value == "":
        return 0
    if not value.isascii() or not value.isdigit():
        raise ValidationError("after", "after must be the sequence number of the last event you have, or 0.")
    return int(value)


def parse_last_event_id(value: Optional[str]) -> int:
    """The ``Last-Event-ID`` a browser sends when it reconnects; anything else counts as 0."""
    text = (value or "").strip()
    return int(text) if text.isascii() and text.isdigit() else 0


def read_progress(runs: RunManager, run_id: str, after: int, limit: int = SSE_BATCH) -> Tuple[Optional[str], List[StoredEvent]]:
    """The run's status and its next events, the status read first.

    A run only becomes terminal together with its last events, so a terminal
    status read before the events guarantees those events are in the result
    (or in a following batch).
    """
    status = runs.status(run_id)
    return status, runs.events_after(run_id, after, limit)


def format_event(event: StoredEvent) -> str:
    return f"id: {event.seq}\nevent: {event.type}\ndata: {event.to_json()}\n\n"


async def stream_run_events(runs: RunManager, run_id: str, after: int) -> AsyncIterator[str]:
    """Yield SSE frames for ``run_id`` from ``after`` until its ``done`` event.

    Also ends when the run is deleted or the server is shutting down. A
    comment frame goes out whenever nothing happened for the keep-alive period.
    """
    subscription = runs.hub.subscribe(run_id)
    try:
        cursor = after
        while True:
            subscription.clear()
            status, events = await run_in_threadpool(read_progress, runs, run_id, cursor)
            for event in events:
                cursor = event.seq
                yield format_event(event)
                if event.type == EV_DONE:
                    return
            if len(events) == SSE_BATCH:
                continue
            if status is None or status in TERMINAL_STATUSES or runs.hub.closed:
                return
            if not await subscription.wait(SSE_KEEPALIVE_SECONDS):
                yield KEEPALIVE_COMMENT
    finally:
        runs.hub.unsubscribe(subscription)
