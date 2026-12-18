"""Usage and cost accounting for a run.

:class:`UsageMeter` is pure and thread safe (the analysts call their models
from several threads at once). :func:`make_callback_handler` wraps it in a
LangChain callback handler; LangChain is imported only there.
:class:`StatsReporter` paces the ``stats`` events of any run.

Cost is an estimate: every input token is charged at the model's base input
price and every output token at its output price. Cached-input discounts,
long-prompt surcharges and batch discounts are not modelled, so the estimate
errs on the high side for providers that cache prompts automatically.
"""

from __future__ import annotations

import functools
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Mapping, Optional, Protocol, Tuple

from counterthesis.contracts import EV_STATS, Emitter

Prices = Mapping[Tuple[str, str], Tuple[float, float]]
STATS_INTERVAL_S = 1.0
_PER_MTOK = 1_000_000


class Totals(Protocol):
    """Anything that can report the running totals of a run as a ``stats`` payload."""

    def totals(self) -> Dict[str, Any]: ...


class StatsReporter:
    """Emits ``stats`` events: at most one per interval, and one at the end."""

    def __init__(self, source: Totals, emit: Emitter, clock: Callable[[], float]) -> None:
        self._source = source
        self._emit = emit
        self._clock = clock
        self._last = clock()

    def tick(self) -> None:
        now = self._clock()
        if now - self._last >= STATS_INTERVAL_S:
            self._last = now
            self._emit(EV_STATS, self._source.totals())

    def final(self) -> Dict[str, Any]:
        totals = self._source.totals()
        self._emit(EV_STATS, totals)
        return totals


def cost_of(tokens_in: int, tokens_out: int, price: Tuple[float, float]) -> float:
    """USD for the given tokens at ``price`` (input, output; USD per million tokens)."""
    return (tokens_in * price[0] + tokens_out * price[1]) / _PER_MTOK


@dataclass
class _ModelUsage:
    llm_calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0


class UsageMeter:
    """Counts model calls, tool calls and tokens per model, and prices them.

    ``provider`` and ``prices`` decide the price of a model. ``default_model``
    is charged when a call names no model at all. ``clock`` is a monotonic
    clock; ``elapsed_s`` is measured from construction.
    """

    def __init__(
        self,
        provider: str,
        prices: Prices,
        default_model: str,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._provider = provider
        self._prices = prices
        self._default_model = default_model
        self._clock = clock
        self._started = clock()
        self._lock = threading.Lock()
        self._models: Dict[str, _ModelUsage] = {}
        self._open_calls: Dict[Any, str] = {}
        self._closed_calls: set = set()
        self._tool_calls = 0

    # -- recording ---------------------------------------------------------

    def llm_started(self, call_id: Any, requested_model: Optional[str]) -> None:
        """A model call began. Repeated notices for one ``call_id`` count once."""
        with self._lock:
            if call_id in self._open_calls or call_id in self._closed_calls:
                return
            model = self._bill_as(None, requested_model)
            self._open_calls[call_id] = model
            self._usage(model).llm_calls += 1

    def llm_finished(
        self, call_id: Any, reported_model: Optional[str], tokens_in: int, tokens_out: int
    ) -> None:
        """A model call returned ``tokens_in``/``tokens_out`` under ``reported_model``.

        Repeated notices for one ``call_id`` count once.
        """
        with self._lock:
            if call_id in self._closed_calls:
                return
            self._closed_calls.add(call_id)
            requested = self._open_calls.pop(call_id, None)
            model = self._bill_as(reported_model, requested)
            if requested is None:
                self._usage(model).llm_calls += 1
            elif requested != model:
                self._usage(requested).llm_calls -= 1
                self._usage(model).llm_calls += 1
            usage = self._usage(model)
            usage.tokens_in += max(0, int(tokens_in))
            usage.tokens_out += max(0, int(tokens_out))

    def llm_failed(self, call_id: Any) -> None:
        """A model call raised: it stays counted, with no tokens."""
        with self._lock:
            self._open_calls.pop(call_id, None)
            self._closed_calls.add(call_id)

    def tool_started(self) -> None:
        with self._lock:
            self._tool_calls += 1

    # -- reading -----------------------------------------------------------

    def totals(self) -> Dict[str, Any]:
        """The payload of a ``stats`` event."""
        with self._lock:
            used = self._used()
            return {
                "llm_calls": sum(usage.llm_calls for usage in used.values()),
                "tool_calls": self._tool_calls,
                "tokens_in": sum(usage.tokens_in for usage in used.values()),
                "tokens_out": sum(usage.tokens_out for usage in used.values()),
                "est_cost_usd": self._cost(used),
                "elapsed_s": round(max(0.0, self._clock() - self._started), 1),
            }

    def by_model(self) -> Dict[str, Dict[str, Any]]:
        """Usage and estimated cost of every model that was called."""
        with self._lock:
            return {
                model: {
                    "llm_calls": usage.llm_calls,
                    "tokens_in": usage.tokens_in,
                    "tokens_out": usage.tokens_out,
                    "est_cost_usd": self._model_cost(model, usage),
                }
                for model, usage in self._used().items()
            }

    def cost(self) -> Optional[float]:
        """Estimated USD so far; ``None`` when a model in use has no price."""
        with self._lock:
            return self._cost(self._used())

    def unpriced_models(self) -> List[str]:
        """Models in use that have no price, in first-use order."""
        with self._lock:
            return [m for m in self._used() if (self._provider, m) not in self._prices]

    # -- internals (call with the lock held) -------------------------------

    def _usage(self, model: str) -> _ModelUsage:
        return self._models.setdefault(model, _ModelUsage())

    def _used(self) -> Dict[str, _ModelUsage]:
        return {model: usage for model, usage in self._models.items() if usage.llm_calls > 0}

    def _bill_as(self, reported: Optional[str], requested: Optional[str]) -> str:
        """The model a call is charged to.

        A provider may answer under a longer name than the one requested (a
        dated snapshot, a ``models/`` prefix), so the first name with a known
        price wins: the reported one, then the requested one.
        """
        names = [_normalize(name) for name in (reported, requested) if name]
        for name in names:
            if (self._provider, name) in self._prices:
                return name
        return names[0] if names else self._default_model

    def _model_cost(self, model: str, usage: _ModelUsage) -> Optional[float]:
        price = self._prices.get((self._provider, model))
        if price is None:
            return None
        return round(cost_of(usage.tokens_in, usage.tokens_out, price), 6)

    def _cost(self, used: Mapping[str, _ModelUsage]) -> Optional[float]:
        total = 0.0
        for model, usage in used.items():
            price = self._prices.get((self._provider, model))
            if price is None:
                return None
            total += cost_of(usage.tokens_in, usage.tokens_out, price)
        return round(total, 6)


def _normalize(model: str) -> str:
    name = str(model).strip()
    return name[len("models/"):] if name.startswith("models/") else name


def requested_model(callback_kwargs: Mapping[str, Any]) -> Optional[str]:
    """The model a call was sent to, from LangChain's ``on_*_start`` keyword arguments."""
    params = callback_kwargs.get("invocation_params") or {}
    metadata = callback_kwargs.get("metadata") or {}
    for value in (params.get("model"), params.get("model_name"), metadata.get("ls_model_name")):
        if isinstance(value, str) and value.strip():
            return value
    return None


def read_usage(response: Any) -> Tuple[Optional[str], int, int]:
    """``(reported model, input tokens, output tokens)`` of a LangChain ``LLMResult``."""
    message = None
    try:
        message = response.generations[0][0].message
    except (AttributeError, IndexError, TypeError):
        pass
    usage = getattr(message, "usage_metadata", None) or {}
    metadata = getattr(message, "response_metadata", None) or {}
    llm_output = getattr(response, "llm_output", None) or {}
    if usage:
        tokens_in, tokens_out = usage.get("input_tokens"), usage.get("output_tokens")
    else:
        legacy = llm_output.get("token_usage") or llm_output.get("usage") or {}
        tokens_in = legacy.get("prompt_tokens", legacy.get("input_tokens"))
        tokens_out = legacy.get("completion_tokens", legacy.get("output_tokens"))
    model = (
        metadata.get("model_name")
        or metadata.get("model")
        or llm_output.get("model_name")
        or llm_output.get("model")
    )
    return (model if isinstance(model, str) and model else None, _as_int(tokens_in), _as_int(tokens_out))


def _as_int(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


@functools.lru_cache(maxsize=1)
def _handler_class() -> type:
    from langchain_core.callbacks import BaseCallbackHandler

    class UsageCallbackHandler(BaseCallbackHandler):
        """Feeds a :class:`UsageMeter` from LangChain's model and tool callbacks."""

        def __init__(self, meter: UsageMeter) -> None:
            super().__init__()
            self.meter = meter

        def on_chat_model_start(self, serialized: Any, messages: Any, *, run_id: Any, **kwargs: Any) -> None:
            self.meter.llm_started(run_id, requested_model(kwargs))

        def on_llm_start(self, serialized: Any, prompts: Any, *, run_id: Any, **kwargs: Any) -> None:
            self.meter.llm_started(run_id, requested_model(kwargs))

        def on_llm_end(self, response: Any, *, run_id: Any, **kwargs: Any) -> None:
            self.meter.llm_finished(run_id, *read_usage(response))

        def on_llm_error(self, error: BaseException, *, run_id: Any, **kwargs: Any) -> None:
            self.meter.llm_failed(run_id)

        def on_tool_start(self, serialized: Any, input_str: Any, **kwargs: Any) -> None:
            self.meter.tool_started()

    return UsageCallbackHandler


def make_callback_handler(meter: UsageMeter) -> Any:
    """A LangChain callback handler that records into ``meter``."""
    return _handler_class()(meter)
