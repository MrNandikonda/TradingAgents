"""Translate the engine's run stream into Counterthesis events.

``TradingAgentsGraph.stream_run`` yields ``(messages, state)`` pairs:

* for a step inside an analyst's own graph, the analyst's new messages and
  either ``None`` or that analyst's report (``{"market_report": "..."}``);
* for a step of the main graph, the shared message list and the full state.

:class:`StreamTranslator` turns those pairs into ``agent.status``, ``section``,
``message`` and ``tool.call`` events. It is pure: it imports nothing from
LangChain, LangGraph or TradingAgents and reads messages by attribute only
(``type``, ``id``, ``content``, ``tool_calls``, ``name``, ``tool_call_id``),
so it can be driven with hand-built pairs.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from counterthesis.contracts import (
    AGENT_STATUSES,
    AGENT_TEAM,
    ANALYST_AGENT,
    ANALYST_SECTION,
    ANALYSTS,
    EV_AGENT_STATUS,
    EV_MESSAGE,
    EV_SECTION,
    EV_TOOL_CALL,
    MESSAGE_MAX_CHARS,
    SECTION_BY_KEY,
    TOOL_RESULT_MAX_CHARS,
    Emitter,
)

# section key -> (key in the engine's debate state, speaker label the engine
# prefixes to every turn). The engine stores each debater's turns as
# "\n<label>: <text>" appended to one string.
_INVESTMENT_DEBATE: Tuple[Tuple[str, str, str], ...] = (
    ("bull_case", "bull_history", "Bull Analyst"),
    ("bear_case", "bear_history", "Bear Analyst"),
)
_RISK_DEBATE: Tuple[Tuple[str, str, str], ...] = (
    ("risk_aggressive", "aggressive_history", "Aggressive Analyst"),
    ("risk_conservative", "conservative_history", "Conservative Analyst"),
    ("risk_neutral", "neutral_history", "Neutral Analyst"),
)
_TURNS_PER_INVESTMENT_ROUND = len(_INVESTMENT_DEBATE)
_TURNS_PER_RISK_ROUND = len(_RISK_DEBATE)

_ELLIPSIS = "…"
_FULL_STATE_MARKER = "investment_debate_state"


def clip(text: str, limit: int) -> str:
    """``text`` cut to at most ``limit`` characters, marked when cut."""
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + _ELLIPSIS


def message_text(content: Any) -> str:
    """The readable text of a message's content (a string or a list of blocks)."""
    if isinstance(content, str):
        return content
    if isinstance(content, (list, tuple)):
        parts: List[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, Mapping) and block.get("type", "text") == "text":
                parts.append(str(block.get("text", "")))
        return "\n".join(part for part in parts if part)
    return "" if content is None else str(content)


def clean_turn(raw: str, label: str) -> str:
    """One debate turn without the engine's speaker prefix.

    Models often open with the same label again ("Bull Analyst: Bull Analyst:
    ..."), so a second one is removed as well.
    """
    text = raw.strip()
    prefix = re.compile(rf"\**\s*{re.escape(label)}\s*\**\s*:\s*\**\s*", re.IGNORECASE)
    for _ in range(2):
        match = prefix.match(text)
        if match is None:
            break
        text = text[match.end():].lstrip()
    return text


def render_rounds(turns: Sequence[str]) -> str:
    """A debater's turns as markdown, one small heading per round."""
    return "\n\n".join(f"#### Round {number}\n\n{turn}" for number, turn in enumerate(turns, start=1))


def _plain(value: Any) -> Any:
    """``value`` reduced to JSON types (tool arguments are stored and streamed)."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_plain(item) for item in value]
    return str(value)


def _filled(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _count(debate: Mapping[str, Any]) -> int:
    try:
        return int(debate.get("count") or 0)
    except (TypeError, ValueError):
        return 0


class StreamTranslator:
    """Stateful translator for one run.

    ``analysts`` are the analysts taking part (contract keys), ``depth`` the
    number of debate rounds, and ``tool_agents`` maps a tool name to the agent
    that owns it, used to attribute tool traffic.

    Call :meth:`start` once, :meth:`feed` for every pair and :meth:`finish`
    when the stream ended normally. ``sections`` holds the latest markdown of
    every section emitted so far.
    """

    def __init__(
        self,
        analysts: Iterable[str],
        depth: int,
        emit: Emitter,
        tool_agents: Optional[Mapping[str, str]] = None,
    ) -> None:
        chosen = set(analysts)
        self._analysts: Tuple[str, ...] = tuple(a for a in ANALYSTS if a in chosen)
        self._depth = max(1, int(depth))
        self._emit = emit
        self._tool_agents: Dict[str, str] = dict(tool_agents or {})
        self._stages: Tuple[Tuple[str, ...], ...] = (
            tuple(ANALYST_AGENT[a] for a in self._analysts),
            ("Bull Researcher", "Bear Researcher"),
            ("Research Manager",),
            ("Trader",),
            ("Aggressive Analyst", "Conservative Analyst", "Neutral Analyst"),
            ("Portfolio Manager",),
        )
        self._stage_of: Dict[str, int] = {
            agent: index for index, agents in enumerate(self._stages) for agent in agents
        }
        self._report_agent: Dict[str, str] = {
            ANALYST_SECTION[a]: ANALYST_AGENT[a] for a in self._analysts
        }
        self._stage = 0
        self._status: Dict[str, str] = {}
        self._seen: set = set()
        self._call_agent: Dict[str, Optional[str]] = {}
        self._history: Dict[str, str] = {}
        self._turns: Dict[str, List[str]] = {}
        self._notes: set = set()
        self._full_states = 0
        self.sections: Dict[str, str] = {}

    # -- lifecycle ---------------------------------------------------------

    @property
    def agents(self) -> Tuple[str, ...]:
        """Every agent taking part in this run, in pipeline order."""
        return tuple(agent for agents in self._stages for agent in agents)

    def start(self) -> None:
        """Announce the participants and put the analysts to work."""
        for agent in self.agents:
            self._set_status(agent, "pending")
        for agent in self._stages[0]:
            self._set_status(agent, "in_progress")
        if not self._stages[0]:
            self._advance_to(1)

    def feed(self, messages: Sequence[Any], state: Optional[Mapping[str, Any]]) -> None:
        """Translate one ``(messages, state)`` pair."""
        self._handle_messages(messages or (), state)
        if state:
            self._handle_state(state)

    def finish(self) -> None:
        """The stream ended normally: whatever is still open is done."""
        self._advance_to(len(self._stages))

    # -- statuses ----------------------------------------------------------

    def _set_status(self, agent: str, status: str) -> None:
        current = self._status.get(agent)
        if current is not None and AGENT_STATUSES.index(status) <= AGENT_STATUSES.index(current):
            return
        self._status[agent] = status
        self._emit(EV_AGENT_STATUS, {"agent": agent, "team": AGENT_TEAM[agent], "status": status})

    def _complete(self, agent: str) -> None:
        self._set_status(agent, "in_progress")
        self._set_status(agent, "completed")

    def _advance_to(self, stage: int) -> None:
        """Close every stage before ``stage`` and open ``stage`` itself."""
        while self._stage < stage:
            for agent in self._stages[self._stage]:
                self._complete(agent)
            self._stage += 1
            if self._stage < len(self._stages):
                for agent in self._stages[self._stage]:
                    self._set_status(agent, "in_progress")

    def _analysts_done(self) -> bool:
        return all(self._status.get(agent) == "completed" for agent in self._stages[0])

    # -- messages ----------------------------------------------------------

    def _handle_messages(self, messages: Sequence[Any], state: Optional[Mapping[str, Any]]) -> None:
        owner = self._pair_owner(state)
        for message in messages:
            kind = getattr(message, "type", None)
            text = message_text(getattr(message, "content", ""))
            key = getattr(message, "id", None) or (kind, text)
            if key in self._seen:
                continue
            self._seen.add(key)
            if kind == "ai":
                self._handle_ai(message, text, owner, state)
            elif kind == "tool":
                self._handle_tool_result(message, text, owner)
            # Human and system messages are the engine's own control traffic
            # (the ticker seed, "Continue", the wrap-up request): not shown.

    def _pair_owner(self, state: Optional[Mapping[str, Any]]) -> Optional[str]:
        """The analyst a pair belongs to, when its state is that analyst's report."""
        if not state or _FULL_STATE_MARKER in state:
            return None
        owners = [agent for key, agent in self._report_agent.items() if key in state]
        return owners[0] if len(owners) == 1 else None

    def _handle_ai(
        self, message: Any, text: str, owner: Optional[str], state: Optional[Mapping[str, Any]]
    ) -> None:
        agent = owner
        for call in getattr(message, "tool_calls", None) or ():
            name = str(call.get("name") or "")
            agent = agent or self._tool_agents.get(name)
            call_id = call.get("id")
            if call_id:
                self._call_agent[str(call_id)] = agent
            arguments = call.get("args")
            self._emit(
                EV_TOOL_CALL,
                {"name": name, "args": _plain(arguments) if isinstance(arguments, Mapping) else {}},
            )
        if text.strip():
            self._message("agent", agent or self._author_of(text, state), text, MESSAGE_MAX_CHARS)

    def _handle_tool_result(self, message: Any, text: str, owner: Optional[str]) -> None:
        agent = (
            owner
            or self._tool_agents.get(str(getattr(message, "name", "") or ""))
            or self._call_agent.get(str(getattr(message, "tool_call_id", "") or ""))
        )
        self._message("tool_result", agent, text, TOOL_RESULT_MAX_CHARS)

    def _author_of(self, text: str, state: Optional[Mapping[str, Any]]) -> Optional[str]:
        """Who wrote ``text``, when the state it arrived with says so."""
        if not state:
            return None
        if state.get("trader_investment_plan") == text:
            return "Trader"
        for key, agent in self._report_agent.items():
            if state.get(key) == text:
                return agent
        return None

    def _message(self, kind: str, agent: Optional[str], text: str, limit: int) -> None:
        self._emit(EV_MESSAGE, {"kind": kind, "agent": agent, "content": clip(text, limit)})

    # -- state -------------------------------------------------------------

    def _handle_state(self, state: Mapping[str, Any]) -> None:
        for key, agent in self._report_agent.items():
            if _filled(state.get(key)):
                self._section(key, state[key])
                self._complete(agent)
        if _FULL_STATE_MARKER not in state:
            if self._stage == 0 and self._analysts_done():
                self._advance_to(1)
            return

        self._full_states += 1
        note = state.get("memory_note")
        if _filled(note) and note not in self._notes:
            self._notes.add(note)
            self._message("system", None, note, MESSAGE_MAX_CHARS)

        debate = state.get("investment_debate_state") or {}
        risk = state.get("risk_debate_state") or {}
        for key, history_key, label in _INVESTMENT_DEBATE:
            self._debate_section(key, debate.get(history_key), label)
        self._authored_section("research_decision", state.get("investment_plan"), announce=True)
        # The Trader's plan is also in the message list, so it is not announced twice.
        self._authored_section("trader_plan", state.get("trader_investment_plan"), announce=False)
        for key, history_key, label in _RISK_DEBATE:
            self._debate_section(key, risk.get(history_key), label)
        self._authored_section("final_decision", state.get("final_trade_decision"), announce=True)
        self._advance_to(self._target_stage(state, debate, risk))

    def _target_stage(
        self, state: Mapping[str, Any], debate: Mapping[str, Any], risk: Mapping[str, Any]
    ) -> int:
        """The pipeline stage a full state shows the run has reached."""
        if _filled(state.get("final_trade_decision")):
            return 6
        if _count(risk) >= _TURNS_PER_RISK_ROUND * self._depth:
            return 5
        if _filled(state.get("trader_investment_plan")) or _count(risk) > 0:
            return 4
        if _filled(state.get("investment_plan")):
            return 3
        if _count(debate) >= _TURNS_PER_INVESTMENT_ROUND * self._depth:
            return 2
        # The first full state is the run's input; the second one closes the
        # analysts' step, whatever they filed.
        if _count(debate) > 0 or self._full_states >= 2 or self._analysts_done():
            return 1
        return 0

    def _section(self, key: str, content: str, announce: Optional[str] = None) -> None:
        """Emit a section when its text changed.

        ``announce`` is text to post first as the author's message, for agents
        whose words never reach the engine's message list.
        """
        if self.sections.get(key) == content:
            return
        definition = SECTION_BY_KEY[key]
        stage = self._stage_of.get(definition.agent)
        if stage is not None and self._stage < stage:
            self._advance_to(stage)
        if announce:
            self._message("agent", definition.agent, announce, MESSAGE_MAX_CHARS)
        self.sections[key] = content
        self._emit(
            EV_SECTION,
            {"key": key, "title": definition.title, "agent": definition.agent, "content": content},
        )

    def _authored_section(self, key: str, content: Any, announce: bool) -> None:
        if _filled(content):
            self._section(key, content, announce=content if announce else None)

    def _debate_section(self, key: str, history: Any, label: str) -> None:
        """Fold a debater's accumulated history into rounds.

        Every step of a debate appends exactly one turn, and the stream yields
        every step, so the text added since the last look is one turn even
        when the model wrote the speaker label somewhere inside it.
        """
        if not _filled(history):
            return
        previous = self._history.get(key, "")
        if history == previous:
            return
        turns = self._turns.setdefault(key, [])
        if previous and history.startswith(previous):
            added = history[len(previous):]
        else:
            turns.clear()
            added = history
        self._history[key] = history
        turn = clean_turn(added, label)
        if turn:
            turns.append(turn)
            self._section(key, render_rounds(turns), announce=turn)
