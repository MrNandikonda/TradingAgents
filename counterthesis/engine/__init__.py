"""The analysis engine behind Counterthesis.

A live run adapts the TradingAgents pipeline to the ``Engine`` protocol of
``counterthesis.contracts``; a sample run replays a bundled analysis of a
fictional company. The functions below are everything the server needs.

Importing this package is cheap. The model stack (LangChain, LangGraph,
TradingAgents, pandas, yfinance) is imported only inside the functions that
need it, so the server starts fast and sample runs work without it.
"""

from __future__ import annotations

from counterthesis.contracts import Engine, EngineContext, RunRequest, is_demo_ticker
from counterthesis.engine.catalog import (
    analysts_for,
    asset_type_of,
    benchmark_for,
    engine_info,
    list_providers,
)
from counterthesis.engine.demo import demo_tickers
from counterthesis.engine.demo_history import demo_history
from counterthesis.engine.demo_market import demo_prices
from counterthesis.engine.pricing import builtin_prices, estimate_run_cost
from counterthesis.engine.probe import test_provider


def get_engine(req: RunRequest, ctx: EngineContext) -> Engine:
    """The engine for a request: the sample replay for a sample run, else the live pipeline."""
    if req.demo or is_demo_ticker(req.ticker):
        from counterthesis.engine.demo import DemoEngine

        return DemoEngine(ctx)
    from counterthesis.engine.live import LiveEngine

    return LiveEngine(ctx)


__all__ = [
    "analysts_for",
    "asset_type_of",
    "benchmark_for",
    "builtin_prices",
    "demo_history",
    "demo_prices",
    "demo_tickers",
    "engine_info",
    "estimate_run_cost",
    "get_engine",
    "list_providers",
    "test_provider",
]
