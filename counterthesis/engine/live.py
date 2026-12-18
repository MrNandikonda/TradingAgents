"""The live engine: one TradingAgents v0.7.1 run behind the ``Engine`` protocol.

How a run is isolated from the others in the same process
---------------------------------------------------------
* Configuration. ``TradingAgentsGraph.stream_run`` runs every step inside a
  context that carries the graph's own config, and the data tools read their
  vendors and language from that context, so two runs with different settings
  cannot see each other's. The engine also keeps one process-wide config,
  written whenever a graph is built; this module reads it nowhere (the two
  calls made outside the stream are wrapped in ``run_config``).
* Credentials. v0.7.1 takes the provider key from the environment when it
  builds the model clients (the graph forwards nothing but callbacks to the
  client factory). The key is therefore set from ``EngineContext`` only while
  the graph is built, under ``envscope.BUILD_LOCK``, and removed again: the clients
  keep their own copy. Keys of the data vendors are read on every tool call,
  so they stay set for the length of the run (see ``envscope``).
* The memory log locks its own file; the usage meter is per run.
"""

from __future__ import annotations

import logging
import time
import traceback
from contextlib import ExitStack, nullcontext
from datetime import date, timedelta
from typing import Any, Callable, ContextManager, Dict, List, Mapping, Optional, Protocol, Tuple

from counterthesis.contracts import (
    EV_DECISION,
    EV_MESSAGE,
    SECTIONS,
    CancelCheck,
    Emitter,
    EngineContext,
    EngineError,
    RunCancelled,
    RunRequest,
    RunResult,
    normalize_rating,
)
from counterthesis.engine import runconfig
from counterthesis.engine.catalog import ENGINE_NAME, analysts_for, asset_type_of, provider_label
from counterthesis.engine.envscope import BUILD_LOCK, env_overlay
from counterthesis.engine.errors import (
    data_source_message,
    is_data_failure,
    no_data_message,
    scrub,
    to_engine_error,
)
from counterthesis.engine.translate import StreamTranslator
from counterthesis.engine.usage import StatsReporter, UsageMeter, make_callback_handler

logger = logging.getLogger(__name__)

# Calendar days of prices asked for before a run starts, to catch a symbol no
# vendor knows before any model call is paid for.
PRICE_CHECK_WINDOW_DAYS = 14
# A symbol every price vendor of the engine knows. Yahoo fails a request for a
# symbol it has never heard of the same way as a request it is throttling, so
# when the run's symbol fails, this one tells the two apart.
PRICE_CHECK_REFERENCE = "SPY"
# How the engine's data router starts the text it returns instead of prices.
_NO_DATA_SENTINEL = "NO_DATA_AVAILABLE"
_VENDOR_FAILED_SENTINEL = "DATA_UNAVAILABLE"
_PRICED, _NO_DATA, _VENDOR_FAILED, _UNCHECKED = "priced", "no_data", "vendor_failed", "unchecked"
_REVIEW = "REVIEW"


class RunHarness(Protocol):
    """Hooks that replace the model and the data vendors of a live run.

    Only ``counterthesis.engine.testing`` implements this; a real run has none.
    """

    def configure(self, config: Dict[str, Any], req: RunRequest) -> None:
        """Adjust the engine config before the graph is built."""

    def building(self) -> ContextManager[None]:
        """Active while the graph is built (under the build lock)."""

    def running(self) -> ContextManager[None]:
        """Active for the whole run."""


class LiveEngine:
    """Runs the TradingAgents pipeline and reports it as Counterthesis events."""

    name = ENGINE_NAME

    def __init__(
        self,
        ctx: EngineContext,
        *,
        harness: Optional[RunHarness] = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ctx = ctx
        self._harness = harness
        self._clock = clock

    def run(self, req: RunRequest, emit: Emitter, should_cancel: CancelCheck) -> RunResult:
        if should_cancel():
            raise RunCancelled()
        try:
            return self._run(req, emit, should_cancel)
        except (RunCancelled, EngineError):
            raise
        except Exception as exc:  # noqa: BLE001 - every failure becomes a user-facing error
            secrets = [value for value in self._ctx.api_keys.values() if value]
            error = to_engine_error(
                exc,
                provider_label=provider_label(req.provider),
                ticker=req.ticker,
                models=(req.quick_model, req.deep_model),
                secrets=secrets,
            )
            detail = f"{type(exc).__name__}: {scrub(str(exc), secrets)}"
            if error.code == "engine_failure":
                # Unexpected: keep where it happened (frames only, no values).
                logger.error("Run on %s failed (%s): %s\n%s", req.ticker, error.code, detail,
                             "".join(traceback.format_tb(exc.__traceback__)))
            else:
                logger.warning("Run on %s failed (%s): %s", req.ticker, error.code, detail)
            # The original error is left out of the chain on purpose: its text
            # can carry an endpoint URL or a key, and callers log what they catch.
            raise error from None

    # -- the run -----------------------------------------------------------

    def _run(self, req: RunRequest, emit: Emitter, should_cancel: CancelCheck) -> RunResult:
        harness = self._harness or _harness_from_environment()
        provider = runconfig.validate_request(req)
        analysts = analysts_for(req.ticker, req.analysts)
        if not analysts:
            raise EngineError(
                runconfig.INVALID_REQUEST,
                f"None of the selected analysts applies to {req.ticker}. The Fundamentals "
                "Analyst does not cover crypto pairs: select at least one other analyst.",
            )
        asset_type = asset_type_of(req.ticker)
        config = runconfig.build_config(req, self._ctx)
        key_env: Dict[str, Optional[str]] = {}
        run_env: Dict[str, Optional[str]] = {}
        if harness is None:
            key_env = runconfig.provider_env(provider, self._ctx)
            run_env = runconfig.data_env(self._ctx)
        else:
            harness.configure(config, req)

        meter = UsageMeter(req.provider, self._ctx.prices, req.deep_model, self._clock)
        handler = make_callback_handler(meter)
        stats = StatsReporter(meter, emit, self._clock)
        budget = runconfig.budget_of(req)

        with ExitStack() as scope:
            scope.enter_context(env_overlay(run_env))
            scope.enter_context(harness.running() if harness is not None else nullcontext())
            _check_price_data(config, req.ticker, runconfig.trade_day(req))
            if should_cancel():
                raise RunCancelled()
            graph = _build_graph(config, analysts, handler, key_env, harness)
            translator = StreamTranslator(analysts, req.depth, emit, tool_agents=_tool_agents())
            final_state = self._stream(
                graph, config, req, asset_type, translator, handler, meter, stats, budget, emit,
                should_cancel,
            )
            translator.finish()
            rating = _rating_of(final_state)
            emit(EV_DECISION, {"rating": rating})
            _record(graph, req, final_state, emit)

        totals = stats.final()
        written = translator.sections
        return RunResult(
            rating=rating,
            sections={s.key: written[s.key] for s in SECTIONS if s.key in written},
            stats={**totals, "by_model": meter.by_model()},
        )

    def _stream(
        self,
        graph: Any,
        config: Dict[str, Any],
        req: RunRequest,
        asset_type: str,
        translator: StreamTranslator,
        handler: Any,
        meter: UsageMeter,
        stats: StatsReporter,
        budget: Optional[float],
        emit: Emitter,
        should_cancel: CancelCheck,
    ) -> Dict[str, Any]:
        from tradingagents.dataflows.config import run_config

        # The identity lookup behind the initial state reads vendor settings.
        with run_config(config):
            state = graph.create_run_state(req.ticker, req.trade_date, asset_type)
        translator.start()
        final_state: Dict[str, Any] = {}
        warned_unpriced = False
        stream = graph.stream_run(
            graph.checkpoint_input(state), **graph.propagator.get_graph_args(callbacks=[handler])
        )
        try:
            for messages, chunk in stream:
                translator.feed(messages, chunk)
                if chunk is not None:
                    final_state.update(chunk)
                stats.tick()
                if budget is not None:
                    cost = meter.cost()
                    if cost is None and not warned_unpriced:
                        warned_unpriced = True
                        emit(EV_MESSAGE, {"kind": "system", "agent": None,
                                          "content": _unpriced_notice(meter.unpriced_models())})
                    elif cost is not None and cost > budget:
                        raise EngineError(
                            "budget_exceeded",
                            f"The run was stopped: its estimated cost (${cost:.2f}) passed your "
                            f"limit of ${budget:.2f} per run. Raise the limit in Settings, lower "
                            "the depth, or pick cheaper models.",
                        )
                if should_cancel():
                    raise RunCancelled()
        finally:
            # Closing the generator closes the graph's own stream with it.
            stream.close()
        return final_state


# -- helpers ---------------------------------------------------------------


def _harness_from_environment() -> Optional[RunHarness]:
    from counterthesis.engine import testing

    return testing.ScriptedHarness() if testing.fake_llm_enabled() else None


def _build_graph(
    config: Dict[str, Any],
    analysts: Tuple[str, ...],
    handler: Any,
    key_env: Mapping[str, Optional[str]],
    harness: Optional[RunHarness],
) -> Any:
    from tradingagents.graph.trading_graph import TradingAgentsGraph

    with BUILD_LOCK, env_overlay(key_env), (harness.building() if harness is not None else nullcontext()):
        return TradingAgentsGraph(
            selected_analysts=list(analysts), debug=False, config=config, callbacks=[handler]
        )


def _tool_agents() -> Dict[str, str]:
    """Which analyst owns each data tool, from the engine's own analyst table."""
    from tradingagents.graph.analyst_execution import ANALYST_NODE_SPECS

    return {
        tool.name: spec.agent_node for spec in ANALYST_NODE_SPECS.values() for tool in spec.tools
    }


def _check_price_data(config: Dict[str, Any], ticker: str, trade_date: date) -> None:
    """Stop before any model call when the run's price vendors cannot price the symbol.

    Asks the engine's own data layer, with the run's vendors, for the last two
    weeks of prices. A run ends here when the vendors have no rows for the
    symbol, and when they fail the request: a symbol every vendor knows is
    then asked for, to say whether the symbol or the data source is the
    problem. A failure of the check itself is left for the run to report.
    """
    window = ((trade_date - timedelta(days=PRICE_CHECK_WINDOW_DAYS)).isoformat(), trade_date.isoformat())
    answer = _price_answer(config, ticker, window)
    if answer in (_PRICED, _UNCHECKED):
        return
    if answer == _VENDOR_FAILED:
        if ticker.upper() == PRICE_CHECK_REFERENCE or _price_answer(
            config, PRICE_CHECK_REFERENCE, window
        ) in (_VENDOR_FAILED, _UNCHECKED):
            raise EngineError("data_unavailable", data_source_message(ticker))
        # The data source works: a second try rules out a passing hiccup.
        if _price_answer(config, ticker, window) in (_PRICED, _UNCHECKED):
            return
    raise EngineError("data_unavailable", no_data_message(ticker, trade_date.isoformat()))


def _price_answer(config: Dict[str, Any], symbol: str, window: Tuple[str, str]) -> str:
    """How the run's price vendors answer a request for ``symbol`` over ``window``."""
    from tradingagents.dataflows.config import run_config
    from tradingagents.dataflows.errors import NoMarketDataError
    from tradingagents.dataflows.router import route_to_vendor

    try:
        with run_config(config):
            answer = str(route_to_vendor("get_stock_data", symbol, *window))
    except NoMarketDataError:
        return _NO_DATA
    except Exception as exc:  # noqa: BLE001 - classified, or left for the run to report
        if is_data_failure(exc):
            return _VENDOR_FAILED
        logger.info("Price check for %s skipped: %s", symbol, type(exc).__name__)
        return _UNCHECKED
    if answer.startswith(_NO_DATA_SENTINEL):
        return _NO_DATA
    return _VENDOR_FAILED if answer.startswith(_VENDOR_FAILED_SENTINEL) else _PRICED


def _rating_of(final_state: Mapping[str, Any]) -> Optional[str]:
    """The run's rating on the contract's scale; ``None`` when the engine says REVIEW."""
    from tradingagents.agents.rating import run_rating

    rating = run_rating(dict(final_state))
    return None if rating == _REVIEW else normalize_rating(rating)


def _record(graph: Any, req: RunRequest, final_state: Dict[str, Any], emit: Emitter) -> None:
    """Write the engine's state log and, when the memory log is on, store the decision."""
    try:
        graph.record_decision(req.ticker, req.trade_date, final_state)
    except Exception as exc:  # noqa: BLE001 - the analysis itself is complete
        logger.warning("Recording the run on %s failed: %s", req.ticker, type(exc).__name__)
        emit(EV_MESSAGE, {
            "kind": "system",
            "agent": None,
            "content": "The analysis finished, but the engine could not save its own record of "
                       f"this run ({type(exc).__name__}). The report is complete; later runs may "
                       "not learn from this decision.",
        })


def _unpriced_notice(models: List[str]) -> str:
    names = ", ".join(models) if models else "a model in use"
    return (
        f"The cost limit cannot be enforced for this run: no price is known for {names}. "
        "Add a price for it in Settings to enable the limit."
    )
