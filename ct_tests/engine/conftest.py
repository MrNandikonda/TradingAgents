"""Fixtures for the engine tests."""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

import pytest

from counterthesis.contracts import EngineContext, RunRequest

QUICK_MODEL = "quick-m"
DEEP_MODEL = "deep-m"
PRICES = {("openai", QUICK_MODEL): (1.0, 2.0), ("openai", DEEP_MODEL): (10.0, 20.0)}


class Recorder:
    """Collects the events an engine emits."""

    def __init__(self) -> None:
        self.events: List[Tuple[str, Dict[str, Any]]] = []

    def __call__(self, event_type: str, data: Dict[str, Any]) -> None:
        self.events.append((event_type, data))

    def of(self, event_type: str) -> List[Dict[str, Any]]:
        return [data for kind, data in self.events if kind == event_type]

    @property
    def types(self) -> List[str]:
        return [kind for kind, _ in self.events]

    def statuses(self, agent: str) -> List[str]:
        return [data["status"] for data in self.of("agent.status") if data["agent"] == agent]

    def messages(self, kind: str) -> List[Dict[str, Any]]:
        return [data for data in self.of("message") if data["kind"] == kind]


class FakeClock:
    """A clock that only moves when something sleeps on it."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps = 0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps += 1
        self.now += seconds


@pytest.fixture
def events() -> Recorder:
    return Recorder()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def ctx(tmp_path) -> EngineContext:
    return EngineContext(data_dir=str(tmp_path), prices=dict(PRICES), demo_speed=0.0)


@pytest.fixture
def live_request() -> RunRequest:
    """A live run the scripted model can serve."""
    return RunRequest(
        ticker="NVDA",
        trade_date="2026-12-17",
        analysts=("market", "social", "news", "fundamentals"),
        depth=1,
        provider="openai",
        quick_model=QUICK_MODEL,
        deep_model=DEEP_MODEL,
    )
