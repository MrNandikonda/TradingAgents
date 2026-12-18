"""Normalise the events an engine emits before they are stored and streamed.

The engine is trusted to follow ``contracts.py``, but everything a client
later replays comes from here, so each payload is rebuilt in its contract
shape: unknown agents, sections and event types are dropped, text is capped
and numbers are coerced.
"""

from __future__ import annotations

import math
from typing import Any, Callable, Dict, Mapping, Optional

from counterthesis.contracts import (
    AGENT_STATUSES,
    AGENT_TEAM,
    EV_AGENT_STATUS,
    EV_DECISION,
    EV_MESSAGE,
    EV_SECTION,
    EV_STATS,
    EV_TOOL_CALL,
    MESSAGE_MAX_CHARS,
    SECTION_BY_KEY,
    TOOL_RESULT_MAX_CHARS,
    normalize_rating,
)

MESSAGE_KINDS = ("agent", "tool_result", "system")
STAT_COUNTERS = ("llm_calls", "tool_calls", "tokens_in", "tokens_out")

Payload = Dict[str, Any]


def clean_event(event_type: str, data: Any) -> Optional[Payload]:
    """Return the contract-shaped payload, or ``None`` for an event to drop."""
    cleaner = _CLEANERS.get(event_type)
    if cleaner is None or not isinstance(data, Mapping):
        return None
    return cleaner(data)


def system_message(content: str) -> Payload:
    return {"kind": "system", "agent": None, "content": content[:MESSAGE_MAX_CHARS]}


def section_payload(key: str, content: str) -> Payload:
    section = SECTION_BY_KEY[key]
    return {"key": key, "title": section.title, "agent": section.agent, "content": content}


def agent_payload(agent: str, status: str) -> Payload:
    return {"agent": agent, "team": AGENT_TEAM[agent], "status": status}


def _agent_status(data: Mapping[str, Any]) -> Optional[Payload]:
    agent, status = data.get("agent"), data.get("status")
    if not isinstance(agent, str) or agent not in AGENT_TEAM or status not in AGENT_STATUSES:
        return None
    return agent_payload(agent, status)


def _section(data: Mapping[str, Any]) -> Optional[Payload]:
    key, content = data.get("key"), data.get("content")
    if not isinstance(key, str) or key not in SECTION_BY_KEY or not isinstance(content, str):
        return None
    return section_payload(key, content)


def _message(data: Mapping[str, Any]) -> Optional[Payload]:
    content = data.get("content")
    if not isinstance(content, str):
        return None
    kind = data.get("kind") if data.get("kind") in MESSAGE_KINDS else "system"
    limit = TOOL_RESULT_MAX_CHARS if kind == "tool_result" else MESSAGE_MAX_CHARS
    agent = data.get("agent")
    return {"kind": kind, "agent": agent if isinstance(agent, str) else None, "content": content[:limit]}


def _tool_call(data: Mapping[str, Any]) -> Optional[Payload]:
    name = data.get("name")
    if not isinstance(name, str):
        return None
    args = data.get("args")
    return {"name": name, "args": dict(args) if isinstance(args, Mapping) else {}}


def _stats(data: Mapping[str, Any]) -> Payload:
    cost = _finite(data.get("est_cost_usd"))
    return {
        **{name: _count(data.get(name)) for name in STAT_COUNTERS},
        "est_cost_usd": None if cost is None else max(0.0, cost),
        "elapsed_s": max(0.0, _finite(data.get("elapsed_s")) or 0.0),
    }


def _decision(data: Mapping[str, Any]) -> Payload:
    rating = data.get("rating")
    return {"rating": normalize_rating(rating) if isinstance(rating, str) else None}


def _finite(value: Any) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _count(value: Any) -> int:
    number = _finite(value)
    return max(0, int(number)) if number is not None else 0


_CLEANERS: Dict[str, Callable[[Mapping[str, Any]], Optional[Payload]]] = {
    EV_AGENT_STATUS: _agent_status,
    EV_SECTION: _section,
    EV_MESSAGE: _message,
    EV_TOOL_CALL: _tool_call,
    EV_STATS: _stats,
    EV_DECISION: _decision,
}
