"""Fixtures for the server tests: a scriptable fake engine port and an app factory.

Nothing here imports ``counterthesis.engine``: the server is tested against
``FakeEnginePort``, which has the same functions and does what a test tells it.
"""

from __future__ import annotations

import copy
import json
import threading
import time
from collections.abc import Callable, Iterator
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from counterthesis import plugins
from counterthesis.api import create_app
from counterthesis.config import Config
from counterthesis.contracts import (
    ANALYSTS,
    TERMINAL_STATUSES,
    CancelCheck,
    Emitter,
    EngineContext,
    RunCancelled,
    RunRequest,
    RunResult,
    is_demo_ticker,
)
from counterthesis.notices import NOTICES_VERSION

BASE_URL = "http://localhost"
WAIT_SECONDS = 10.0
# Read before any test replaces it (see ``_community_edition``).
SHIPPED_PLUGIN_MODULES = plugins.PLUGIN_MODULES

PROVIDERS: list[dict[str, Any]] = [
    {
        "id": "openai", "label": "OpenAI", "key_env": "OPENAI_API_KEY", "needs_key": True,
        "needs_backend_url": False, "custom_models": False, "default_backend_url": None,
        "quick_models": [{"id": "gpt-quick", "label": "GPT Quick"}, {"id": "gpt-mini", "label": "GPT Mini"}],
        "deep_models": [{"id": "gpt-deep", "label": "GPT Deep"}],
        "options": [{"key": "openai_reasoning_effort", "label": "Reasoning effort", "values": ["low", "medium", "high"]}],
    },
    {
        "id": "anthropic", "label": "Anthropic", "key_env": "ANTHROPIC_API_KEY", "needs_key": True,
        "needs_backend_url": False, "custom_models": False, "default_backend_url": None,
        "quick_models": [{"id": "claude-quick", "label": "Claude Quick"}],
        "deep_models": [{"id": "claude-deep", "label": "Claude Deep"}],
        "options": [],
    },
    {
        "id": "ollama", "label": "Ollama (local models)", "key_env": None, "needs_key": False,
        "needs_backend_url": False, "custom_models": True, "default_backend_url": "http://localhost:11434/v1",
        "quick_models": [{"id": "qwen3:latest", "label": "Qwen 3"}],
        "deep_models": [{"id": "qwen3:latest", "label": "Qwen 3"}],
        "options": [],
    },
    {
        "id": "azure", "label": "Azure OpenAI", "key_env": "AZURE_OPENAI_API_KEY", "needs_key": True,
        "needs_backend_url": True, "custom_models": True, "default_backend_url": None,
        "quick_models": [], "deep_models": [], "options": [],
    },
]

BUILTIN_PRICES: list[dict[str, Any]] = [
    {"provider": "openai", "model": "gpt-quick", "input_per_mtok": 1.0, "output_per_mtok": 2.0,
     "source_url": "https://example.com/pricing", "verified_on": "2026-12-01"},
    {"provider": "openai", "model": "gpt-deep", "input_per_mtok": 10.0, "output_per_mtok": 30.0,
     "source_url": "https://example.com/pricing", "verified_on": "2026-12-01"},
]

# Names the engine's data layer reads as another symbol.
MARKET_SYMBOLS = {"XAUUSD": "GC=F", "GOLD": "GC=F", "EURUSD": "EURUSD=X"}

DEMO_TICKERS = [
    {"ticker": "NWR.DEMO", "name": "Northwind Robotics (fictional)"},
    {"ticker": "HLX.DEMO", "name": "Helix Foods (fictional)"},
]

MARKET_DRAFT = "## Market\n\nFirst look."
MARKET_REPORT = "## Market\n\nPrice is above the 50-day average."
FINAL_DECISION = "## Decision\n\nThe debate favours the bulls."
STATS = {"llm_calls": 3, "tool_calls": 1, "tokens_in": 1200, "tokens_out": 340, "est_cost_usd": 0.0123, "elapsed_s": 0.5}

Script = Callable[["FakeEnginePort", RunRequest, Emitter, CancelCheck], RunResult]


def default_script(port: FakeEnginePort, req: RunRequest, emit: Emitter, should_cancel: CancelCheck) -> RunResult:
    """A short analysis: one analyst reports, the run pauses at a checkpoint, the decision lands."""
    emit("agent.status", {"agent": "Market Analyst", "team": "Analyst Team", "status": "in_progress"})
    emit("message", {"kind": "agent", "agent": "Market Analyst", "content": "Reading the tape."})
    emit("tool.call", {"name": "get_stock_data", "args": {"ticker": req.ticker}})
    emit("section", {"key": "market_report", "content": MARKET_DRAFT})
    emit("section", {"key": "market_report", "content": MARKET_REPORT})
    emit("agent.status", {"agent": "Market Analyst", "team": "Analyst Team", "status": "completed"})
    port.checkpoint(should_cancel)
    if port.error is not None:
        raise port.error
    emit("agent.status", {"agent": "Portfolio Manager", "team": "Portfolio Management", "status": "in_progress"})
    emit("section", {"key": "final_decision", "content": FINAL_DECISION})
    emit("stats", dict(STATS))
    emit("decision", {"rating": port.rating})
    sections = {"market_report": MARKET_REPORT, "final_decision": FINAL_DECISION}
    return RunResult(rating=port.rating, sections=sections, stats=dict(STATS))


class _FakeEngine:
    name = "fake"

    def __init__(self, port: FakeEnginePort) -> None:
        self._port = port

    def run(self, req: RunRequest, emit: Emitter, should_cancel: CancelCheck) -> RunResult:
        return self._port.script(self._port, req, emit, should_cancel)


class FakeEnginePort:
    """Stands in for ``counterthesis.engine_port.EnginePort``.

    ``gate`` is open by default; a test clears it to hold every engine at its
    checkpoint (``waiting`` counts them) and sets it again to let them finish.
    """

    def __init__(self) -> None:
        self.providers = copy.deepcopy(PROVIDERS)
        self.script: Script = default_script
        self.rating: str | None = "BUY"
        self.error: BaseException | None = None
        self.gate = threading.Event()
        self.gate.set()
        self.waiting = 0
        self._lock = threading.Lock()
        self.requests: list[RunRequest] = []
        self.contexts: list[EngineContext] = []
        self.estimates: list[tuple[RunRequest, dict[Any, Any], list[dict[str, Any]] | None]] = []
        self.provider_tests: list[dict[str, Any]] = []
        self.provider_test_result: dict[str, Any] = {"ok": True, "latency_ms": 12, "error": None}
        self.demo_price_calls = 0

    def checkpoint(self, should_cancel: CancelCheck) -> None:
        """Wait while the gate is closed; stop with ``RunCancelled`` when asked to."""
        with self._lock:
            self.waiting += 1
        try:
            while not self.gate.wait(0.005):
                if should_cancel():
                    raise RunCancelled()
            if should_cancel():
                raise RunCancelled()
        finally:
            with self._lock:
                self.waiting -= 1

    # -- the engine interface ------------------------------------------------

    def get_engine(self, req: RunRequest, ctx: EngineContext) -> _FakeEngine:
        self.requests.append(req)
        self.contexts.append(ctx)
        return _FakeEngine(self)

    def engine_info(self) -> dict[str, Any]:
        return {"name": "TradingAgents", "version": "0.7.1", "license": "Apache-2.0"}

    def list_providers(self) -> list[dict[str, Any]]:
        return copy.deepcopy(self.providers)

    def builtin_prices(self) -> list[dict[str, Any]]:
        return copy.deepcopy(BUILTIN_PRICES)

    def estimate_run_cost(
        self, req: RunRequest, prices: dict[Any, Any], history: list[dict[str, Any]] | None
    ) -> dict[str, Any]:
        self.estimates.append((req, prices, history))
        if req.demo:
            return {"est_cost_usd_low": 0.0, "est_cost_usd_high": 0.0, "basis": None, "priced": True}
        if (req.provider, req.quick_model) not in prices or (req.provider, req.deep_model) not in prices:
            return {"est_cost_usd_low": None, "est_cost_usd_high": None, "basis": None, "priced": False}
        if history:
            return {"est_cost_usd_low": 0.01, "est_cost_usd_high": 0.02,
                    "basis": f"your last {len(history)} runs with this model pair", "priced": True}
        return {"est_cost_usd_low": 0.2, "est_cost_usd_high": 0.9, "basis": "typical token usage", "priced": True}

    def test_provider(
        self, provider: str, model: str, api_key: str | None, backend_url: str | None = None, timeout: float = 20.0
    ) -> dict[str, Any]:
        self.provider_tests.append(
            {"provider": provider, "model": model, "api_key": api_key, "backend_url": backend_url}
        )
        return dict(self.provider_test_result)

    def asset_type_of(self, ticker: str) -> str:
        return "crypto" if ticker.endswith("-USD") else "stock"

    def analysts_for(self, ticker: str, requested: tuple[str, ...]) -> tuple[str, ...]:
        crypto = self.asset_type_of(ticker) == "crypto"
        return tuple(a for a in ANALYSTS if a in requested and not (crypto and a == "fundamentals"))

    def benchmark_for(self, ticker: str) -> str:
        return "MKT.DEMO" if is_demo_ticker(ticker) else "SPY"

    def market_symbol(self, ticker: str) -> str:
        return MARKET_SYMBOLS.get(ticker, ticker)

    def demo_tickers(self) -> list[dict[str, str]]:
        return copy.deepcopy(DEMO_TICKERS)

    def demo_prices(self, ticker: str, start: date, end: date) -> list[tuple[str, float]]:
        self.demo_price_calls += 1
        if ticker not in {entry["ticker"] for entry in DEMO_TICKERS}:
            return []
        days = [start + timedelta(days=offset) for offset in range((end - start).days + 1)]
        return [(day.isoformat(), 100.0 + day.toordinal() % 50) for day in days if day.weekday() < 5]

    def demo_history(self, today: date) -> list[dict[str, Any]]:
        entries = []
        for index, (ticker, days_ago, rating) in enumerate(
            (("NWR.DEMO", 70, "BUY"), ("HLX.DEMO", 40, "HOLD"), ("NWR.DEMO", 10, None))
        ):
            day = today - timedelta(days=days_ago)
            entries.append({
                "ticker": ticker,
                "trade_date": day.isoformat(),
                "created_at": f"{day.isoformat()}T14:3{index}:00Z",
                "rating": rating,
                "sections": {"market_report": f"## Market\n\nSample {index}.", "final_decision": "## Decision\n\nSample."},
                "stats": {"llm_calls": 20 + index, "tool_calls": 9, "tokens_in": 90000, "tokens_out": 12000,
                          "est_cost_usd": 0.0, "elapsed_s": 95.0},
            })
        return entries


@pytest.fixture(autouse=True)
def _community_edition(monkeypatch: pytest.MonkeyPatch) -> None:
    """The server is tested as the free core, whether or not a commercial package is installed.

    Plugin tests name the packages to try themselves.
    """
    monkeypatch.setattr(plugins, "PLUGIN_MODULES", ())


@pytest.fixture
def fake_engine() -> FakeEnginePort:
    return FakeEnginePort()


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def make_app(data_dir: Path, fake_engine: FakeEnginePort) -> Callable[..., FastAPI]:
    """Build an app on the test's data directory; keyword arguments override ``Config`` fields.

    The install has accepted the notices unless ``acknowledged=False``, so
    tests can start real analyses without saying so each time.
    """

    def factory(acknowledged: bool = True, **overrides: Any) -> FastAPI:
        app = create_app(Config(**{"data_dir": data_dir, "demo_speed": 0.0, **overrides}), engine=fake_engine)
        if acknowledged:
            app.state.ctx.acknowledgement.accept(NOTICES_VERSION, True)
        return app

    return factory


@pytest.fixture
def app(make_app: Callable[..., FastAPI]) -> FastAPI:
    return make_app()


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    """An open (loopback, no password) server with its lifespan running."""
    with TestClient(app, base_url=BASE_URL) as test_client:
        yield test_client


@pytest.fixture
def keyed_client(client: TestClient) -> TestClient:
    """The open server with an OpenAI key saved, so live runs are accepted."""
    assert client.put("/api/settings/keys/openai", json={"value": "sk-test-0123456789abcdef"}).status_code == 200
    return client


@pytest.fixture
def wait_until() -> Callable[..., None]:
    def wait(condition: Callable[[], bool], what: str = "the condition", timeout: float = WAIT_SECONDS) -> None:
        deadline = time.monotonic() + timeout
        while not condition():
            if time.monotonic() > deadline:
                raise AssertionError(f"timed out waiting for {what}")
            time.sleep(0.005)

    return wait


@pytest.fixture
def wait_for_run(wait_until: Callable[..., None]) -> Callable[..., dict[str, Any]]:
    """Poll a run until it reaches one of ``statuses`` (any terminal status by default)."""

    def wait(test_client: TestClient, run_id: str, *statuses: str) -> dict[str, Any]:
        wanted = statuses or TERMINAL_STATUSES
        found: dict[str, Any] = {}

        def reached() -> bool:
            found.update(test_client.get(f"/api/runs/{run_id}").json())
            return found.get("status") in wanted

        wait_until(reached, f"run {run_id} to become {' or '.join(wanted)}")
        return found

    return wait


def parse_sse(text: str) -> list[dict[str, Any]]:
    """The events of an SSE body, checking that each frame's id and event lines match its data."""
    events: list[dict[str, Any]] = []
    for frame in text.split("\n\n"):
        lines = [line for line in frame.split("\n") if line and not line.startswith(":")]
        if not lines:
            continue
        fields = dict(line.split(": ", 1) for line in lines)
        event = json.loads(fields["data"])
        assert fields["id"] == str(event["seq"])
        assert fields["event"] == event["type"]
        events.append(event)
    return events


@pytest.fixture
def read_events() -> Callable[..., list[dict[str, Any]]]:
    """Read a finished run's event stream over HTTP, from ``after``."""

    def read(test_client: TestClient, run_id: str, after: int = 0) -> list[dict[str, Any]]:
        response = test_client.get(f"/api/runs/{run_id}/events", params={"after": after})
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("text/event-stream")
        return parse_sse(response.text)

    return read
