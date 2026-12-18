"""The sample workspace (seed, delete) and daily closes with their cache."""

from __future__ import annotations

import logging
import sys
import threading
import types
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from conftest import FakeEnginePort
from fastapi import FastAPI
from fastapi.testclient import TestClient

from counterthesis.contracts import AGENTS, utc_today
from counterthesis.db import Database
from counterthesis.demo_seed import seed_run_id
from counterthesis.quotes import QuoteNotFound, QuoteService, yfinance_closes

NOW = datetime(2026, 12, 18, 15, 0, tzinfo=UTC)
TODAY = NOW.date()


def _error(response: Any) -> dict[str, Any]:
    return response.json()["error"]


# -- sample workspace ---------------------------------------------------------


def test_seeding_inserts_the_sample_history_once(client: TestClient, fake_engine: FakeEnginePort) -> None:
    first = client.post("/api/demo/seed")
    assert first.status_code == 200 and first.json() == {"seeded": 3, "total_demo_runs": 3}
    assert client.post("/api/demo/seed").json() == {"seeded": 0, "total_demo_runs": 3}
    assert fake_engine.requests == [], "seeding stores finished runs; it never runs an engine"

    listing = client.get("/api/runs", params={"is_demo": "true"}).json()
    assert listing["total"] == 3
    newest, middle, oldest = listing["items"]
    assert [run["id"] for run in (oldest, middle, newest)] == [seed_run_id(index) for index in range(3)]
    assert [(run["ticker"], run["rating"]) for run in (oldest, middle, newest)] == [
        ("NWR.DEMO", "BUY"), ("HLX.DEMO", "HOLD"), ("NWR.DEMO", None),
    ]
    today = utc_today()
    for run, days_ago in ((oldest, 70), (middle, 40), (newest, 10)):
        day = (today - timedelta(days=days_ago)).isoformat()
        assert (run["status"], run["source"], run["is_demo"], run["backdated"]) == ("completed", "demo", True, False)
        assert run["trade_date"] == day and run["created_at"].startswith(f"{day}T14:3")
        assert run["started_at"] == run["created_at"] and run["stats"]["elapsed_s"] == 95.0
        assert run["stats"]["tokens_in"] == 90000 and run["stats"]["est_cost_usd"] == 0.0
        assert run["params"]["demo"] is True and run["params"]["analysts"] == ["market"]


def test_a_seeded_run_reads_like_any_finished_run(
    client: TestClient, read_events: Callable[..., list[dict[str, Any]]]
) -> None:
    client.post("/api/demo/seed")
    run = client.get(f"/api/runs/{seed_run_id(0)}").json()
    assert [section["key"] for section in run["sections"]] == ["market_report", "final_decision"]
    assert run["sections"][0]["content"] == "## Market\n\nSample 0."
    participants = [agent for agent in AGENTS if agent not in ("Sentiment Analyst", "News Analyst", "Fundamentals Analyst")]
    assert [(agent["agent"], agent["status"]) for agent in run["agents"]] == [(a, "completed") for a in participants]
    events = read_events(client, run["id"])
    assert [(event["seq"], event["type"]) for event in events] == [
        (1, "stats"), (2, "decision"), (3, "run.status"), (4, "done"),
    ]
    assert run["last_seq"] == 4 and events[1]["data"] == {"rating": "BUY", "rating_label": "Strong bull"}
    assert "Sample 0." in client.get(f"/api/runs/{run['id']}/export").text


def test_seeding_on_a_later_day_adds_nothing(app: FastAPI, client: TestClient) -> None:
    runs = app.state.ctx.runs
    assert runs.seed_demo(today=date(2026, 12, 1)) == {"seeded": 3, "total_demo_runs": 3}
    assert runs.seed_demo(today=date(2026, 12, 9)) == {"seeded": 0, "total_demo_runs": 3}


def test_a_broken_sample_entry_is_skipped(
    client: TestClient, fake_engine: FakeEnginePort, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    history = fake_engine.demo_history(utc_today())
    history[1]["ticker"] = "GONE.DEMO"
    monkeypatch.setattr(fake_engine, "demo_history", lambda today: history)
    with caplog.at_level(logging.WARNING, logger="counterthesis.demo_seed"):
        assert client.post("/api/demo/seed").json() == {"seeded": 2, "total_demo_runs": 2}
    assert "Skipped sample run 1" in caplog.text


def test_deleting_the_sample_workspace_is_idempotent_and_leaves_real_runs(
    app: FastAPI, keyed_client: TestClient, fake_engine: FakeEnginePort, wait_for_run: Callable[..., dict[str, Any]],
    wait_until: Callable[..., None],
) -> None:
    client = keyed_client
    client.post("/api/demo/seed")
    real = client.post("/api/runs", json={"ticker": "NVDA"}).json()["id"]
    sample = client.post("/api/runs", json={"ticker": "HLX.DEMO"}).json()["id"]
    for run_id in (real, sample):
        wait_for_run(client, run_id)
    fake_engine.gate.clear()
    working = client.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()["id"]
    wait_until(lambda: fake_engine.waiting == 1, "the sample run to be working")
    assert client.post("/api/demo/seed").json() == {"seeded": 0, "total_demo_runs": 5}

    assert client.get("/api/quotes/NWR.DEMO").status_code == 200
    database = app.state.ctx.db
    database.execute("INSERT INTO price_cache (ticker, date, close) VALUES ('NVDA', '2026-12-01', 180.5)")
    assert database.scalar("SELECT COUNT(*) FROM price_cache WHERE ticker = 'NWR.DEMO'") > 100

    deleted = client.request("DELETE", "/api/demo")
    assert deleted.status_code == 200 and deleted.json() == {"deleted": 5}
    assert client.request("DELETE", "/api/demo").json() == {"deleted": 0}
    wait_until(lambda: fake_engine.waiting == 0, "the working sample run to stop")
    assert client.get(f"/api/runs/{working}").status_code == 404
    assert [run["id"] for run in client.get("/api/runs").json()["items"]] == [real]
    assert database.scalar("SELECT COUNT(*) FROM price_cache WHERE ticker LIKE '%.DEMO'") == 0
    assert database.scalar("SELECT COUNT(*) FROM price_cache_meta") == 0
    assert database.scalar("SELECT COUNT(*) FROM price_cache WHERE ticker = 'NVDA'") == 1
    # The workspace can be brought back.
    assert client.post("/api/demo/seed").json() == {"seeded": 3, "total_demo_runs": 3}


# -- quotes: the service ------------------------------------------------------


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


class Vendor:
    """A price source that records what it was asked and can fail or come back empty."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, date, date]] = []
        self.error: Exception | None = None
        self.empty = False
        self.base = 100.0

    def __call__(self, ticker: str, start: date, end: date) -> list[tuple[Any, Any]]:
        self.calls.append((ticker, start, end))
        if self.error is not None:
            raise self.error
        if self.empty:
            return []
        days = [start + timedelta(days=offset) for offset in range((end - start).days + 1)]
        return [(day.isoformat(), self.base + day.day) for day in days if day.weekday() < 5]


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    db = Database(tmp_path / "quotes.db")
    db.initialize()
    yield db
    db.close()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def vendor() -> Vendor:
    return Vendor()


@pytest.fixture
def quotes(database: Database, fake_engine: FakeEnginePort, vendor: Vendor, clock: Clock) -> QuoteService:
    return QuoteService(database, fake_engine, vendor, clock=clock)


def test_closes_come_back_in_range_oldest_first(quotes: QuoteService, vendor: Vendor) -> None:
    closes = quotes.get_closes("nvda", date(2026, 12, 7), "2026-12-11")
    assert closes == [
        ("2026-12-07", 107.0), ("2026-12-08", 108.0), ("2026-12-09", 109.0), ("2026-12-10", 110.0), ("2026-12-11", 111.0),
    ]
    # One long fetch ending today, so later requests are served from the cache.
    assert vendor.calls == [("NVDA", TODAY - timedelta(days=400), TODAY)]
    assert quotes.get_closes("NVDA", "2026-12-12", "2026-12-13") == []  # a weekend: known ticker, no session
    assert quotes.get_closes("NVDA", "2026-12-17", "2027-06-01")[-1] == ("2026-12-18", 118.0)  # the future is clipped
    assert quotes.get_closes("NVDA", "2026-12-10", "2026-12-01") == []
    assert len(vendor.calls) == 1


def test_a_range_reaching_today_is_refreshed_after_half_an_hour(quotes: QuoteService, vendor: Vendor, clock: Clock) -> None:
    quotes.get_closes("NVDA", "2026-12-01", "2026-12-18")
    clock.advance(minutes=29)
    quotes.get_closes("NVDA", "2026-12-01", "2026-12-18")
    assert len(vendor.calls) == 1
    clock.advance(minutes=2)
    vendor.base = 200.0
    refreshed = quotes.get_closes("NVDA", "2026-12-01", "2026-12-18")
    assert len(vendor.calls) == 2
    assert refreshed[0] == ("2026-12-01", 201.0), "a refresh replaces the whole series"


def test_a_past_range_is_refreshed_once_a_day(quotes: QuoteService, vendor: Vendor, clock: Clock) -> None:
    quotes.get_closes("NVDA", "2026-11-02", "2026-11-06")
    clock.advance(hours=23)
    quotes.get_closes("NVDA", "2026-11-02", "2026-11-06")
    assert len(vendor.calls) == 1
    clock.advance(hours=2)
    quotes.get_closes("NVDA", "2026-11-02", "2026-11-06")
    assert len(vendor.calls) == 2
    assert vendor.calls[1][2] == date(2026, 12, 19)


def test_asking_for_older_history_widens_the_cached_span(quotes: QuoteService, vendor: Vendor) -> None:
    quotes.get_closes("NVDA", "2026-12-01", "2026-12-18")
    old = quotes.get_closes("NVDA", "2024-01-02", "2024-01-05")
    assert [day for day, _ in old] == ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]
    assert vendor.calls[1] == ("NVDA", date(2023, 12, 3), TODAY)
    quotes.get_closes("NVDA", "2024-06-03", "2024-06-07")
    assert len(vendor.calls) == 2


def test_a_vendor_failure_is_not_remembered(quotes: QuoteService, vendor: Vendor, caplog: pytest.LogCaptureFixture) -> None:
    vendor.error = ConnectionError("https://vendor.example/v8?crumb=secret-crumb refused")
    with (
        caplog.at_level(logging.WARNING, logger="counterthesis.quotes"),
        pytest.raises(QuoteNotFound) as failure,
    ):
        quotes.get_closes("NVDA", "2026-12-01", "2026-12-18")
    assert (failure.value.status, failure.value.code) == (404, "not_found")
    assert failure.value.message == "No price data is available for NVDA."
    assert "ConnectionError" in caplog.text and "secret-crumb" not in caplog.text
    vendor.error = None
    assert quotes.get_closes("NVDA", "2026-12-17", "2026-12-18") == [("2026-12-17", 117.0), ("2026-12-18", 118.0)]
    assert len(vendor.calls) == 2


def test_a_stale_cache_is_served_when_the_vendor_is_down(quotes: QuoteService, vendor: Vendor, clock: Clock) -> None:
    before = quotes.get_closes("NVDA", "2026-12-01", "2026-12-18")
    clock.advance(hours=3)
    vendor.error = TimeoutError("timed out")
    assert quotes.get_closes("NVDA", "2026-12-01", "2026-12-18") == before
    vendor.error, vendor.empty = None, True
    assert quotes.get_closes("NVDA", "2026-12-01", "2026-12-18") == before
    assert len(vendor.calls) == 3


def test_an_unknown_ticker_is_remembered_for_a_while(quotes: QuoteService, vendor: Vendor, clock: Clock) -> None:
    vendor.empty = True
    for _ in range(3):
        with pytest.raises(QuoteNotFound):
            quotes.get_closes("ZZZZ", "2026-12-01", "2026-12-18")
    assert len(vendor.calls) == 1
    clock.advance(minutes=16)
    vendor.empty = False
    assert quotes.get_closes("ZZZZ", "2026-12-18", "2026-12-18") == [("2026-12-18", 118.0)]
    assert len(vendor.calls) == 2


def test_unusable_closes_are_dropped(database: Database, fake_engine: FakeEnginePort, clock: Clock) -> None:
    def messy(ticker: str, start: date, end: date) -> list[tuple[Any, Any]]:
        return [
            ("2026-12-03", 103), (date(2026, 12, 1), "101.5"), ("2026-12-02 00:00:00-05:00", 102.0),
            ("2026-12-04", float("nan")), ("2026-12-07", 0.0), ("2026-12-08", -4.0), ("2026-12-09", float("inf")),
            ("2026-12-03", 103.25),
        ]

    service = QuoteService(database, fake_engine, messy, clock=clock)
    assert service.get_closes("NVDA", "2026-11-01", "2026-12-18") == [
        ("2026-12-01", 101.5), ("2026-12-02", 102.0), ("2026-12-03", 103.25),
    ]


def test_sample_tickers_use_the_engine_series_and_no_vendor(
    quotes: QuoteService, vendor: Vendor, fake_engine: FakeEnginePort, database: Database
) -> None:
    closes = quotes.get_closes("nwr.demo", "2026-12-14", "2026-12-18")
    assert [day for day, _ in closes] == ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18"]
    quotes.get_closes("NWR.DEMO", "2026-12-01", "2026-12-18")
    assert vendor.calls == [] and fake_engine.demo_price_calls == 1
    assert (quotes.source_of("NWR.DEMO"), quotes.source_of("NVDA")) == ("demo", "yfinance")
    with pytest.raises(QuoteNotFound):
        quotes.get_closes("FOO.DEMO", "2026-12-01", "2026-12-18")

    quotes.get_closes("NVDA", "2026-12-17", "2026-12-18")
    removed = quotes.clear_demo()
    assert removed > 200 and quotes.clear_demo() == 0
    assert database.scalar("SELECT COUNT(*) FROM price_cache WHERE ticker = 'NVDA'") > 200
    assert [row["ticker"] for row in database.query("SELECT ticker FROM price_cache_meta")] == ["NVDA"]


def test_simultaneous_requests_for_one_ticker_fetch_once(quotes: QuoteService, vendor: Vendor) -> None:
    barrier = threading.Barrier(6)
    results: list[int] = []

    def ask() -> None:
        barrier.wait(5)
        results.append(len(quotes.get_closes("NVDA", "2026-12-01", "2026-12-18")))

    threads = [threading.Thread(target=ask) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert results == [14] * 6
    assert len(vendor.calls) == 1


def test_the_yahoo_adapter_asks_for_adjusted_daily_closes(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: dict[str, Any] = {}

    class Closes:
        def __init__(self, values: dict[datetime, float | None]) -> None:
            self._values = values

        def dropna(self) -> Closes:
            return Closes({stamp: close for stamp, close in self._values.items() if close is not None})

        def items(self) -> Any:
            return self._values.items()

    class History:
        empty = False

        def __contains__(self, column: str) -> bool:
            return column == "Close"

        def __getitem__(self, column: str) -> Closes:
            return Closes({datetime(2026, 12, 1): 101.0, datetime(2026, 12, 2): None, datetime(2026, 12, 3): 103.5})

    class Empty:
        empty = True

    class Ticker:
        def __init__(self, symbol: str) -> None:
            asked["symbol"] = symbol

        def history(self, **kwargs: Any) -> Any:
            asked.update(kwargs)
            return Empty() if asked["symbol"] == "NONE" else History()

    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=Ticker))
    assert yfinance_closes("NVDA", date(2026, 12, 1), date(2026, 12, 3)) == [("2026-12-01", 101.0), ("2026-12-03", 103.5)]
    assert asked == {
        "symbol": "NVDA", "start": "2026-12-01", "end": "2026-12-04", "interval": "1d", "auto_adjust": True,
        "actions": False, "timeout": 10,
    }
    assert yfinance_closes("NONE", date(2026, 12, 1), date(2026, 12, 3)) == []


# -- quotes: the route --------------------------------------------------------


def test_sample_quotes_default_to_the_last_180_days(client: TestClient) -> None:
    response = client.get("/api/quotes/nwr.demo")
    assert response.status_code == 200
    body = response.json()
    assert (body["ticker"], body["source"]) == ("NWR.DEMO", "demo")
    today = utc_today()
    days = [point["date"] for point in body["points"]]
    assert days == sorted(days) and len(days) > 120
    assert days[0] >= (today - timedelta(days=180)).isoformat() and days[-1] <= today.isoformat()
    assert set(body["points"][0]) == {"date", "close"} and isinstance(body["points"][0]["close"], float)


def test_real_quotes_come_from_the_price_source(app: FastAPI, client: TestClient, fake_engine: FakeEnginePort) -> None:
    vendor = Vendor()
    ctx = app.state.ctx
    ctx.quotes = QuoteService(ctx.db, fake_engine, vendor)
    response = client.get("/api/quotes/nvda", params={"start": "2026-12-07", "end": "2026-12-09"})
    assert response.status_code == 200
    assert response.json() == {
        "ticker": "NVDA", "source": "yfinance",
        "points": [{"date": "2026-12-07", "close": 107.0}, {"date": "2026-12-08", "close": 108.0},
                   {"date": "2026-12-09", "close": 109.0}],
    }
    assert client.get("/api/quotes/NVDA", params={"start": "2026-12-08", "end": "2026-12-08"}).json()["points"] == [
        {"date": "2026-12-08", "close": 108.0}
    ]
    assert len(vendor.calls) == 1

    vendor.empty = True
    missing = client.get("/api/quotes/ZZZZ")
    assert missing.status_code == 404
    assert _error(missing) == {"code": "not_found", "message": "No price data is available for ZZZZ."}
    assert client.get("/api/quotes/FOO.DEMO").status_code == 404


@pytest.mark.parametrize(
    ("ticker", "query", "field"),
    [
        ("NVDA", {"start": "yesterday"}, "start"),
        ("NVDA", {"end": "2026-13-45"}, "end"),
        ("NVDA", {"start": "2026-12-10", "end": "2026-12-01"}, "start"),
        ("NVDA", {"start": "2010-01-01", "end": "2026-12-01"}, "start"),
        ("NV DA", {}, "ticker"),
        ("NVDA;DROP", {}, "ticker"),
    ],
)
def test_bad_quote_requests_name_the_field(client: TestClient, ticker: str, query: dict[str, str], field: str) -> None:
    response = client.get(f"/api/quotes/{ticker}", params=query)
    assert response.status_code == 400
    assert (_error(response)["code"], _error(response)["field"]) == ("validation_error", field)
