"""The one doorway from the server to the analysis engine.

``counterthesis.engine`` pulls in the whole model stack, so it is imported on
first use, never at module import time. Everything the server (and the
commercial package) needs from the engine goes through an :class:`EnginePort`
stored on the app context as ``ctx.engine``; tests substitute a fake with the
same methods.
"""

from __future__ import annotations

import functools
import importlib
import logging
import threading
from collections.abc import Callable, Sequence
from datetime import date
from typing import Any, Protocol, cast

from counterthesis.contracts import Engine, EngineContext, RunRequest
from counterthesis.errors import ApiError

logger = logging.getLogger(__name__)

ENGINE_MODULE = "counterthesis.engine"
# Where TradingAgents turns the symbol a user typed into the one it asks its data vendors for.
SYMBOL_MODULE = "tradingagents.dataflows.symbols"

PriceTable = dict[tuple[str, str], tuple[float, float]]


class EngineApi(Protocol):
    """The functions of ``counterthesis.engine`` that the server calls."""

    def get_engine(self, req: RunRequest, ctx: EngineContext) -> Engine: ...

    def engine_info(self) -> dict[str, Any]: ...

    def list_providers(self) -> list[dict[str, Any]]: ...

    def builtin_prices(self) -> list[dict[str, Any]]: ...

    def estimate_run_cost(
        self, req: RunRequest, prices: PriceTable, history: list[dict[str, Any]] | None
    ) -> dict[str, Any]: ...

    def test_provider(
        self, provider: str, model: str, api_key: str | None, backend_url: str | None = None, timeout: float = 20.0
    ) -> dict[str, Any]: ...

    def asset_type_of(self, ticker: str) -> str: ...

    def analysts_for(self, ticker: str, requested: tuple[str, ...]) -> Sequence[str]: ...

    def benchmark_for(self, ticker: str) -> str: ...

    def demo_tickers(self) -> list[dict[str, str]]: ...

    def demo_prices(self, ticker: str, start: date, end: date) -> list[tuple[str, float]]: ...

    def demo_history(self, today: date) -> list[dict[str, Any]]: ...


class EngineUnavailable(ApiError):
    """The engine package could not be imported on this install."""

    def __init__(self) -> None:
        super().__init__(
            500,
            "internal_error",
            "The analysis engine could not be loaded. "
            "Run 'python -m counterthesis doctor' on the server for details.",
        )


class EnginePort:
    """Calls the real engine functions, resolving the module lazily."""

    def __init__(self) -> None:
        self._module: EngineApi | None = None
        self._failed = False
        self._lock = threading.Lock()

    def _engine(self) -> EngineApi:
        if self._module is None:
            with self._lock:
                if self._module is None:
                    # A broken install is reported once; retrying the import on
                    # every request would only repeat a slow failure.
                    if self._failed:
                        raise EngineUnavailable()
                    try:
                        module = importlib.import_module(ENGINE_MODULE)
                        if not hasattr(module, "get_engine"):
                            raise ImportError(f"{ENGINE_MODULE} does not provide the engine interface")
                    except Exception as exc:
                        self._failed = True
                        logger.exception("The analysis engine failed to import")
                        raise EngineUnavailable() from exc
                    self._module = cast(EngineApi, module)
        return self._module

    def get_engine(self, req: RunRequest, ctx: EngineContext) -> Engine:
        return self._engine().get_engine(req, ctx)

    def engine_info(self) -> dict[str, Any]:
        return self._engine().engine_info()

    def list_providers(self) -> list[dict[str, Any]]:
        return self._engine().list_providers()

    def builtin_prices(self) -> list[dict[str, Any]]:
        return self._engine().builtin_prices()

    def estimate_run_cost(
        self, req: RunRequest, prices: PriceTable, history: list[dict[str, Any]] | None
    ) -> dict[str, Any]:
        return self._engine().estimate_run_cost(req, prices, history)

    def test_provider(
        self,
        provider: str,
        model: str,
        api_key: str | None,
        backend_url: str | None = None,
        timeout: float = 20.0,
    ) -> dict[str, Any]:
        return self._engine().test_provider(provider, model, api_key, backend_url, timeout)

    def asset_type_of(self, ticker: str) -> str:
        return self._engine().asset_type_of(ticker)

    def analysts_for(self, ticker: str, requested: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(self._engine().analysts_for(ticker, requested))

    def benchmark_for(self, ticker: str) -> str:
        return self._engine().benchmark_for(ticker)

    def market_symbol(self, ticker: str) -> str:
        """The symbol the engine's data layer fetches for ``ticker``.

        TradingAgents rewrites broker-style names before it asks a vendor
        (``XAUUSD`` becomes the gold future ``GC=F``), so a rule about symbols
        has to look at this form as well. The ticker itself when nothing is
        rewritten, or when that symbol table cannot be loaded (logged once).
        """
        return str(self._normalize_symbol(ticker))

    @functools.cached_property
    def _normalize_symbol(self) -> Callable[[str], str]:
        try:
            resolver: Callable[[str], str] = importlib.import_module(SYMBOL_MODULE).normalize_symbol
        except Exception:
            logger.exception("The engine's symbol table could not be loaded; symbols are checked as typed")
            return lambda ticker: ticker
        return resolver

    def demo_tickers(self) -> list[dict[str, str]]:
        return self._engine().demo_tickers()

    def demo_prices(self, ticker: str, start: date, end: date) -> list[tuple[str, float]]:
        return self._engine().demo_prices(ticker, start, end)

    def demo_history(self, today: date) -> list[dict[str, Any]]:
        return self._engine().demo_history(today)
