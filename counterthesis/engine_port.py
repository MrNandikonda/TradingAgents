"""The one doorway from the server to the analysis engine.

``counterthesis.engine`` pulls in the whole model stack, so it is imported on
first use, never at module import time. Everything the server (and the
commercial package) needs from the engine goes through an :class:`EnginePort`
stored on the app context as ``ctx.engine``; tests substitute a fake with the
same methods.
"""

from __future__ import annotations

import importlib
import logging
import threading
from datetime import date
from types import ModuleType
from typing import Any, Dict, List, Optional, Tuple

from counterthesis.contracts import Engine, EngineContext, RunRequest
from counterthesis.errors import ApiError

logger = logging.getLogger(__name__)

ENGINE_MODULE = "counterthesis.engine"

PriceTable = Dict[Tuple[str, str], Tuple[float, float]]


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
        self._module: Optional[ModuleType] = None
        self._failed = False
        self._lock = threading.Lock()

    def _engine(self) -> ModuleType:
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
                    self._module = module
        return self._module

    def get_engine(self, req: RunRequest, ctx: EngineContext) -> Engine:
        return self._engine().get_engine(req, ctx)

    def engine_info(self) -> Dict[str, Any]:
        return self._engine().engine_info()

    def list_providers(self) -> List[Dict[str, Any]]:
        return self._engine().list_providers()

    def builtin_prices(self) -> List[Dict[str, Any]]:
        return self._engine().builtin_prices()

    def estimate_run_cost(
        self, req: RunRequest, prices: PriceTable, history: Optional[List[Dict[str, Any]]]
    ) -> Dict[str, Any]:
        return self._engine().estimate_run_cost(req, prices, history)

    def test_provider(
        self,
        provider: str,
        model: str,
        api_key: Optional[str],
        backend_url: Optional[str] = None,
        timeout: float = 20.0,
    ) -> Dict[str, Any]:
        return self._engine().test_provider(provider, model, api_key, backend_url, timeout)

    def asset_type_of(self, ticker: str) -> str:
        return self._engine().asset_type_of(ticker)

    def analysts_for(self, ticker: str, requested: Tuple[str, ...]) -> Tuple[str, ...]:
        return tuple(self._engine().analysts_for(ticker, requested))

    def benchmark_for(self, ticker: str) -> str:
        return self._engine().benchmark_for(ticker)

    def demo_tickers(self) -> List[Dict[str, str]]:
        return self._engine().demo_tickers()

    def demo_prices(self, ticker: str, start: date, end: date) -> List[Tuple[str, float]]:
        return self._engine().demo_prices(ticker, start, end)

    def demo_history(self, today: date) -> List[Dict[str, Any]]:
        return self._engine().demo_history(today)
