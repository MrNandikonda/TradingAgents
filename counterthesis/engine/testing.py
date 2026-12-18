"""Run the live engine without a model provider or a market-data vendor.

For tests, and for exercising the live path end to end on a machine with no
API key. The REAL TradingAgents graph runs; only its two edges are replaced:

* the chat model, by a deterministic scripted one: analysts that have tools
  call them once and then write a short report, structured-output agents get
  valid structured answers, the Portfolio Manager writes a decision with the
  scripted rating;
* the data layer, by offline fixtures: an extra vendor registered in the
  engine's data router and selected per run through its ``tool_vendors``
  setting, plus stand-ins for the few lookups that bypass the router.

Two ways in:

* :func:`run_scripted` (or ``LiveEngine(ctx, harness=ScriptedHarness(...))``)
  for one run, from a test;
* the environment variable ``CT_FAKE_LLM=1``, a developer switch: every live
  run and every provider check in the process then uses the scripted model,
  needs no API key and touches no network. ``CT_FAKE_LLM_DELAY`` (seconds,
  default 0) slows each scripted model call down so a run can be watched or
  cancelled.

The stand-ins for the lookups that bypass the router are module attributes of
the engine, replaced while at least one scripted run is active; do not mix
scripted and real runs in one process at the same time.

Nothing here is imported by a real run, and LangChain and TradingAgents are
imported only inside the functions that need them.
"""

from __future__ import annotations

import functools
import os
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from counterthesis.contracts import (
    ANALYST_AGENT,
    CancelCheck,
    Emitter,
    EngineContext,
    RunRequest,
    RunResult,
)
from counterthesis.engine.translate import message_text

FAKE_LLM_ENV = "CT_FAKE_LLM"
FAKE_LLM_DELAY_ENV = "CT_FAKE_LLM_DELAY"
OFFLINE_VENDOR = "ct_offline"
# The offline price fixture has no rows for symbols that start with this.
NO_DATA_PREFIX = "NODATA"
MARKER = "Scripted test output, not an analysis."

_CHARS_PER_TOKEN = 4
_PORTFOLIO_DECISION = "PortfolioDecision"


@dataclass(frozen=True)
class Script:
    """What the scripted model does in one run.

    ``rating`` is the Portfolio Manager's rating on the engine's scale (Buy,
    Overweight, Hold, Underweight, Sell), or ``None`` for a decision that
    commits to none. ``structured`` False sends every structured-output agent
    down the engine's free-text path. ``tokens_in``/``tokens_out`` fix the
    usage reported per call (otherwise it follows the text length).
    ``fail_agent``/``failure`` make the named agent's model call raise.
    """

    rating: Optional[str] = "Overweight"
    structured: bool = True
    call_delay_s: float = 0.0
    tokens_in: Optional[int] = None
    tokens_out: Optional[int] = None
    fail_agent: Optional[str] = None
    failure: Optional[BaseException] = None


class _RunState:
    """What the quick and the deep scripted model of one run share."""

    def __init__(self, script: Script) -> None:
        self.script = script
        self.ticker = ""
        self.trade_date = ""
        self._lock = threading.Lock()
        self._turns: Dict[str, int] = {}
        self._calls: List[Dict[str, Any]] = []

    def begin_call(self, agent: str, model: str, prompt: str) -> int:
        """Record a model call and return the agent's turn number (from 1)."""
        with self._lock:
            turn = self._turns.get(agent, 0) + 1
            self._turns[agent] = turn
            self._calls.append({"agent": agent, "model": model, "prompt": prompt})
            return turn

    def calls(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._calls)


def fake_llm_enabled() -> bool:
    """Whether ``CT_FAKE_LLM=1`` asks every live run to use the scripted model."""
    return os.environ.get(FAKE_LLM_ENV) == "1"


def _script_from_environment() -> Script:
    try:
        delay = max(0.0, float(os.environ.get(FAKE_LLM_DELAY_ENV, "0") or 0))
    except ValueError:
        delay = 0.0
    return Script(call_delay_s=delay)


# -- the scripted chat model -------------------------------------------------


def _agent_of(run_manager: Any) -> str:
    """The graph node a model call was made from, read from LangGraph's metadata."""
    metadata = getattr(run_manager, "metadata", None) or {}
    namespace = str(metadata.get("langgraph_checkpoint_ns") or "")
    return namespace.split("|")[0].split(":")[0] or str(metadata.get("langgraph_node") or "") or "model"


_ANALYST_TITLES = {
    ANALYST_AGENT["market"]: "Market report",
    ANALYST_AGENT["social"]: "Sentiment report",
    ANALYST_AGENT["news"]: "News report",
    ANALYST_AGENT["fundamentals"]: "Fundamentals report",
}
_STANCES = {
    "Bull Researcher": "The case for owning it",
    "Bear Researcher": "The case against owning it",
    "Aggressive Analyst": "Lean into the position",
    "Conservative Analyst": "Protect the capital first",
    "Neutral Analyst": "Size it between the two",
}
_ACTION_FOR_RATING = {"Buy": "Buy", "Overweight": "Buy", "Hold": "Hold", "Underweight": "Sell", "Sell": "Sell"}


def _free_text(agent: str, turn: int, state: _RunState) -> str:
    ticker = state.ticker or "the instrument"
    rating = state.script.rating
    if agent in _ANALYST_TITLES:
        return (
            f"## {_ANALYST_TITLES[agent]} for {ticker}\n\n{MARKER}\n\n"
            "| Item | Value |\n|---|---|\n"
            f"| Analysis date | {state.trade_date} |\n| Data source | offline fixture |\n\n"
            f"The {agent} read the offline fixtures and filed this placeholder."
        )
    if agent in _STANCES:
        return f"{_STANCES[agent]}, turn {turn}, on {ticker}. {MARKER}"
    if agent == "Research Manager":
        return f"**Recommendation**: {rating or 'Hold'}\n\n{MARKER} The debate was weighed for {ticker}."
    if agent == "Trader":
        action = _ACTION_FOR_RATING.get(rating or "Hold", "Hold")
        return (f"{MARKER} Plan for {ticker}: act in small steps.\n\n"
                f"FINAL TRANSACTION PROPOSAL: **{action.upper()}**")
    if agent == "Portfolio Manager":
        if rating is None:
            return f"{MARKER}\n\nThe committee could not agree on a call for {ticker}. Read the memo before acting."
        return f"**Rating**: {rating}\n\n{MARKER} Decision for {ticker} after the risk review."
    return f"{MARKER} ({agent})"


def _structured_answer(schema: Any, script: Script) -> Any:
    """A valid instance of one of the engine's structured-output schemas."""
    from tradingagents.agents import schemas

    rating = script.rating or "Hold"
    if schema is schemas.ResearchPlan:
        return schemas.ResearchPlan(
            recommendation=schemas.PortfolioRating(rating),
            rationale=f"{MARKER} The stronger arguments were weighed.",
            strategic_actions="Build the position in steps and review after the next report.",
        )
    if schema is schemas.TraderProposal:
        return schemas.TraderProposal(
            action=schemas.TraderAction(_ACTION_FOR_RATING[rating]),
            reasoning=f"{MARKER} The plan follows the research verdict.",
        )
    if schema is schemas.PortfolioDecision:
        return schemas.PortfolioDecision(
            rating=schemas.PortfolioRating(rating),
            executive_summary=f"{MARKER} The committee settled on {rating}.",
            investment_thesis="The scripted thesis balances the bull and the bear case.",
            time_horizon="3 to 6 months",
        )
    if schema is schemas.SentimentReport:
        return schemas.SentimentReport(
            overall_band=schemas.SentimentBand.NEUTRAL,
            overall_score=5.0,
            confidence="low",
            narrative=f"{MARKER} The offline fixtures carry no real posts.",
        )
    raise NotImplementedError(f"no scripted answer for {getattr(schema, '__name__', schema)}")


def _tool_arguments(trade_date: str) -> Dict[str, Any]:
    try:
        end = date.fromisoformat(trade_date)
    except ValueError:
        end = date(2000, 1, 3)
    return {
        "start_date": (end - timedelta(days=30)).isoformat(),
        "end_date": end.isoformat(),
        "curr_date": end.isoformat(),
        "indicator": "rsi",
        "look_back_days": 30,
        "topic": "interest rates",
        "limit": 5,
        "freq": "quarterly",
    }


def _tool_calls(tools: Tuple[Any, ...], state: _RunState) -> List[Dict[str, Any]]:
    """One call per bound tool that the offline vendor can serve."""
    served = set(_register_offline_vendor())
    values = _tool_arguments(state.trade_date)
    calls: List[Dict[str, Any]] = []
    for index, tool in enumerate(tools):
        if tool.name not in served:
            continue
        properties = tool.tool_call_schema.model_json_schema().get("properties", {})
        calls.append({
            "name": tool.name,
            "id": f"call_{tool.name}_{index}",
            "args": {name: values[name] for name in properties if name in values},
            "type": "tool_call",
        })
    return calls


@functools.lru_cache(maxsize=1)
def _model_class() -> type:
    from langchain_core.language_models.chat_models import BaseChatModel
    from langchain_core.messages import AIMessage
    from langchain_core.outputs import ChatGeneration, ChatResult
    from langchain_core.runnables import RunnableLambda
    from pydantic import PrivateAttr

    class ScriptedChatModel(BaseChatModel):
        """A chat model that follows a :class:`Script` instead of calling a provider."""

        model: str = "scripted"

        _state: Any = PrivateAttr(default=None)
        _tools: Tuple[Any, ...] = PrivateAttr(default=())
        _schema: Any = PrivateAttr(default=None)

        @property
        def _llm_type(self) -> str:
            return "counterthesis-scripted"

        def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
            clone = self.model_copy()
            clone._tools = tuple(tools)
            return clone

        def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
            script = self._state.script
            undecided = script.rating is None and getattr(schema, "__name__", "") == _PORTFOLIO_DECISION
            if not script.structured or undecided:
                raise NotImplementedError("the script answers this agent in free text")
            clone = self.model_copy()
            clone._schema = schema
            return clone | RunnableLambda(lambda message: schema.model_validate_json(message.content))

        def _generate(self, messages: Any, stop: Any = None, run_manager: Any = None, **kwargs: Any) -> Any:
            state = self._state
            script = state.script
            agent = _agent_of(run_manager)
            prompt = "\n".join(message_text(getattr(m, "content", "")) for m in messages)
            turn = state.begin_call(agent, self.model, prompt)
            if script.call_delay_s > 0:
                time.sleep(script.call_delay_s)
            if script.failure is not None and script.fail_agent == agent:
                raise script.failure

            tool_calls: List[Dict[str, Any]] = []
            if self._schema is not None:
                content = _structured_answer(self._schema, script).model_dump_json()
            elif self._tools and not any(getattr(m, "type", "") == "tool" for m in messages):
                content = ""
                tool_calls = _tool_calls(self._tools, state)
            else:
                content = _free_text(agent, turn, state)
            if not content and not tool_calls:
                content = _free_text(agent, turn, state)

            written = len(content) + sum(len(str(call["args"])) + len(call["name"]) for call in tool_calls)
            tokens_in = script.tokens_in if script.tokens_in is not None else max(1, len(prompt) // _CHARS_PER_TOKEN)
            tokens_out = script.tokens_out if script.tokens_out is not None else max(1, written // _CHARS_PER_TOKEN)
            message = AIMessage(
                content=content,
                tool_calls=tool_calls,
                usage_metadata={
                    "input_tokens": tokens_in,
                    "output_tokens": tokens_out,
                    "total_tokens": tokens_in + tokens_out,
                },
                response_metadata={"model_name": self.model},
            )
            return ChatResult(generations=[ChatGeneration(message=message)])

    return ScriptedChatModel


def scripted_model(model: str, state: Optional[_RunState] = None, callbacks: Any = None) -> Any:
    """A scripted chat model answering as ``model``."""
    instance = _model_class()(model=model, callbacks=callbacks)
    instance._state = state if state is not None else _RunState(_script_from_environment())
    return instance


class _Client:
    """What the engine's client factory returns: something with ``get_llm``."""

    def __init__(self, llm: Any) -> None:
        self._llm = llm

    def get_llm(self) -> Any:
        return self._llm


# -- offline data ------------------------------------------------------------

_registry_lock = threading.Lock()


def _offline_data(method: str, *args: Any, **kwargs: Any) -> str:
    """The offline vendor's answer to any routed data call."""
    from tradingagents.dataflows.config import get_config

    if method == "get_stock_data" and args and str(args[0]).upper().startswith(NO_DATA_PREFIX):
        from tradingagents.dataflows.errors import NoMarketDataError

        raise NoMarketDataError(str(args[0]), detail="the offline fixture has no rows for this symbol")
    arguments = ", ".join(str(value) for value in args)
    return (
        f"## {method} (offline fixture)\n\nNo live market data was fetched. "
        f"Arguments: {arguments or 'none'}. Run language: {get_config().get('output_language')}."
    )


def _register_offline_vendor() -> Tuple[str, ...]:
    """Add the offline vendor to the engine's data router (once); returns the methods it serves.

    The entry is inert for every run that does not name it in ``tool_vendors``.
    """
    from tradingagents.dataflows.router import VENDOR_METHODS

    with _registry_lock:
        for method, vendors in VENDOR_METHODS.items():
            vendors.setdefault(OFFLINE_VENDOR, functools.partial(_offline_data, method))
        return tuple(VENDOR_METHODS)


def _offline_posts(*args: Any, **kwargs: Any) -> str:
    return "No posts: offline fixture."


def _offline_identity(ticker: str) -> Dict[str, str]:
    return {}


def _offline_screen(ticker: str) -> None:
    return None


def _offline_closes(symbol: str, start_date: str, end_date: str) -> Any:
    """Deterministic daily closes, so past decisions can be settled offline."""
    import pandas as pd

    days = pd.bdate_range(start=start_date, end=end_date, inclusive="left")
    level = 100.0 + sum(map(ord, symbol)) % 50
    drift = 0.001 + (sum(map(ord, symbol)) % 7) / 1000
    return pd.Series([level * (1 + drift * i) for i in range(len(days))], index=days, dtype=float)


_patch_lock = threading.Lock()
_patch_depth = 0
_patch_undo: List[Callable[[], None]] = []


def _replace(module: Any, name: str, stand_in: Any) -> None:
    original = getattr(module, name)
    setattr(module, name, stand_in)
    _patch_undo.append(lambda: setattr(module, name, original))


@contextmanager
def _offline_lookups() -> Iterator[None]:
    """Stand-ins for the engine's lookups that do not go through the data router.

    Shared by every scripted run that is active: installed by the first,
    removed by the last.
    """
    global _patch_depth
    with _patch_lock:
        if _patch_depth == 0:
            from tradingagents.agents.analysts import sentiment_analyst
            from tradingagents.graph import trading_graph
            from tradingagents.memory import settlement

            _replace(sentiment_analyst, "jev_screen", _offline_screen)
            _replace(sentiment_analyst, "fetch_stocktwits_messages", _offline_posts)
            _replace(sentiment_analyst, "fetch_reddit_posts", _offline_posts)
            _replace(trading_graph, "resolve_instrument_identity", _offline_identity)
            _replace(settlement, "get_closes", _offline_closes)
        _patch_depth += 1
    try:
        yield
    finally:
        with _patch_lock:
            _patch_depth -= 1
            if _patch_depth == 0:
                while _patch_undo:
                    _patch_undo.pop()()


# -- the harness -------------------------------------------------------------


class ScriptedHarness:
    """Plugs the scripted model and the offline data into one ``LiveEngine`` run."""

    def __init__(self, script: Optional[Script] = None) -> None:
        self.script = script if script is not None else _script_from_environment()
        self._state = _RunState(self.script)

    @property
    def calls(self) -> List[Dict[str, Any]]:
        """Every model call so far: ``{"agent", "model", "prompt"}``."""
        return self._state.calls()

    def configure(self, config: Dict[str, Any], req: RunRequest) -> None:
        self._state.ticker = req.ticker
        self._state.trade_date = req.trade_date
        config["tool_vendors"] = {method: OFFLINE_VENDOR for method in _register_offline_vendor()}

    @contextmanager
    def building(self) -> Iterator[None]:
        """Hand the graph scripted models instead of provider clients.

        The engine's client factory is replaced only while this run's graph is
        built, which ``LiveEngine`` does under its build lock.
        """
        from tradingagents.graph import trading_graph

        original = trading_graph.create_tier_client
        trading_graph.create_tier_client = self._tier_client
        try:
            yield
        finally:
            trading_graph.create_tier_client = original

    def running(self) -> Any:
        return _offline_lookups()

    def _tier_client(self, config: Dict[str, Any], tier: str, **extra: Any) -> _Client:
        return _Client(scripted_model(config[f"{tier}_think_llm"], self._state, extra.get("callbacks")))


@dataclass
class ScriptedRun:
    """What :func:`run_scripted` returns."""

    result: RunResult
    events: List[Tuple[str, Dict[str, Any]]]
    calls: List[Dict[str, Any]]


def run_scripted(
    req: RunRequest,
    ctx: EngineContext,
    emit: Optional[Emitter] = None,
    should_cancel: Optional[CancelCheck] = None,
    script: Optional[Script] = None,
) -> ScriptedRun:
    """Run ``req`` through ``LiveEngine`` with the scripted model and offline data.

    Events are collected and also passed to ``emit`` when one is given (a run
    that raises hands its events to ``emit`` only).
    """
    from counterthesis.engine.live import LiveEngine

    events: List[Tuple[str, Dict[str, Any]]] = []

    def record(event_type: str, data: Dict[str, Any]) -> None:
        events.append((event_type, data))
        if emit is not None:
            emit(event_type, data)

    harness = ScriptedHarness(script if script is not None else Script())
    result = LiveEngine(ctx, harness=harness).run(req, record, should_cancel or (lambda: False))
    return ScriptedRun(result=result, events=events, calls=harness.calls)
