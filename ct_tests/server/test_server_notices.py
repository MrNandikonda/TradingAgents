"""The notices: first-run acknowledgement, refused symbols, rating wording, and what a run says about itself."""

from __future__ import annotations

import json
import logging
import sys
import threading
import types
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from conftest import BASE_URL, FakeEnginePort
from fastapi import FastAPI
from fastapi.testclient import TestClient

from counterthesis import __version__, acknowledgement, engine_port
from counterthesis.api import meta as meta_module
from counterthesis.contracts import RATINGS, RunRequest, ValidationError
from counterthesis.engine_port import EnginePort
from counterthesis.errors import ApiError
from counterthesis.notices import (
    ACKNOWLEDGEMENT_POINTS,
    DATA_SOURCES,
    DISCLAIMER_FOOTER,
    DISCLAIMER_SHORT,
    NO_TELEMETRY,
    NOT_AFFILIATED,
    NOTICES_VERSION,
    ai_marker,
    report_disclaimer,
)
from counterthesis.quotes import QuoteService
from counterthesis.run_notices import data_sources_for, readable_time, run_models, run_notices
from counterthesis.runs import ENGINE_FAILURE_CODE, UNEXPECTED_MESSAGE
from counterthesis.settings_store import DEFAULT_DATA_VENDORS
from counterthesis.symbols import (
    BLOCKED_MESSAGE,
    DEFAULT_BLOCKED_SUFFIXES,
    SymbolRules,
    blocked_suffixes_of,
)

PASSWORD = "correct horse battery"
OPENAI_KEY = "sk-test-0123456789abcdef"
ACCEPT = {"version": NOTICES_VERSION, "accepted": True}
SOURCE_NAME = {source["id"]: source["name"] for source in DATA_SOURCES}


def _error(response: Any) -> dict[str, Any]:
    return response.json()["error"]


@pytest.fixture
def fresh_client(make_app: Callable[..., FastAPI]) -> Iterator[TestClient]:
    """A new install: nobody has accepted the notices yet."""
    with TestClient(make_app(acknowledged=False), base_url=BASE_URL) as test_client:
        yield test_client


# -- the first-run acknowledgement ---------------------------------------------


def test_meta_carries_the_notices_word_for_word(fresh_client: TestClient) -> None:
    notices = fresh_client.get("/api/meta").json()["notices"]
    assert notices == {
        "version": NOTICES_VERSION,
        "footer": DISCLAIMER_FOOTER,
        "disclaimer": DISCLAIMER_SHORT,
        "not_affiliated": NOT_AFFILIATED,
        "no_telemetry": NO_TELEMETRY,
        "acknowledgement": {"required": True, "acknowledged_at": None, "points": list(ACKNOWLEDGEMENT_POINTS)},
    }
    assert len(notices["acknowledgement"]["points"]) >= 3


def test_meta_lists_the_outside_services(fresh_client: TestClient) -> None:
    sources = fresh_client.get("/api/meta").json()["data_sources"]
    assert sources == [dict(source) for source in DATA_SOURCES]
    assert {"id", "name", "used_for", "when", "key", "terms_note"} <= set(sources[0])
    assert {"yahoo", "sec_edgar", "fred", "reddit", "stocktwits"} <= {source["id"] for source in sources}


def test_a_new_install_runs_samples_only_until_the_notices_are_accepted(
    fresh_client: TestClient, wait_for_run: Callable[..., dict[str, Any]]
) -> None:
    fresh_client.put("/api/settings/keys/openai", json={"value": OPENAI_KEY})
    refused = fresh_client.post("/api/runs", json={"ticker": "NVDA"})
    assert refused.status_code == 409
    assert _error(refused) == {
        "code": "acknowledgement_required",
        "message": "Read and accept the notices before the first real analysis. "
                   "Sample tickers (ending in .DEMO) work without it.",
    }
    assert fresh_client.get("/api/runs").json()["total"] == 0, "a refused analysis leaves nothing behind"

    sample = fresh_client.post("/api/runs", json={"ticker": "NWR.DEMO"})
    assert sample.status_code == 201
    assert wait_for_run(fresh_client, sample.json()["id"])["status"] == "completed"

    accepted = fresh_client.post("/api/acknowledgement", json=ACCEPT)
    assert accepted.status_code == 200
    state = accepted.json()
    assert state["required"] is False and state["points"] == list(ACKNOWLEDGEMENT_POINTS)
    assert state["acknowledged_at"].endswith("Z") and len(state["acknowledged_at"]) == 20
    assert fresh_client.get("/api/meta").json()["notices"]["acknowledgement"] == state

    started = fresh_client.post("/api/runs", json={"ticker": "NVDA"})
    assert started.status_code == 201
    assert wait_for_run(fresh_client, started.json()["id"])["status"] == "completed"


def test_the_sample_flag_on_a_real_ticker_still_needs_the_notices(fresh_client: TestClient) -> None:
    refused = fresh_client.post("/api/runs", json={"ticker": "NVDA", "demo": True})
    assert (refused.status_code, _error(refused)["code"]) == (409, "acknowledgement_required")
    fresh_client.post("/api/acknowledgement", json=ACCEPT)
    replayed = fresh_client.post("/api/runs", json={"ticker": "NVDA", "demo": True})
    assert replayed.status_code == 201 and replayed.json()["is_demo"] is True


def test_what_is_wrong_with_the_request_comes_before_the_notices(fresh_client: TestClient) -> None:
    for body, field in (
        ({"ticker": "not a ticker!"}, "ticker"),
        ({"ticker": "GC=F"}, "ticker"),
        ({"ticker": "NVDA", "trade_date": "2999-01-01"}, "trade_date"),
        ({"ticker": "NVDA", "provider": "skynet"}, "provider"),
    ):
        response = fresh_client.post("/api/runs", json=body)
        assert (response.status_code, _error(response)["code"], _error(response)["field"]) == (
            400, "validation_error", field,
        )


def test_the_notices_come_before_the_missing_key(fresh_client: TestClient) -> None:
    unread = fresh_client.post("/api/runs", json={"ticker": "NVDA"})
    assert (unread.status_code, _error(unread)["code"]) == (409, "acknowledgement_required")
    fresh_client.post("/api/acknowledgement", json=ACCEPT)
    keyless = fresh_client.post("/api/runs", json={"ticker": "NVDA"})
    assert (keyless.status_code, _error(keyless)["code"], _error(keyless)["field"]) == (
        400, "missing_api_key", "provider",
    )


def test_everything_but_a_real_analysis_works_without_the_notices(fresh_client: TestClient) -> None:
    assert fresh_client.post("/api/demo/seed").json()["seeded"] == 3
    assert fresh_client.get("/api/runs").json()["total"] == 3
    assert fresh_client.get("/api/settings").status_code == 200
    assert fresh_client.put("/api/settings", json={"defaults": {"depth": "deep"}}).status_code == 200
    assert fresh_client.put("/api/settings/keys/openai", json={"value": OPENAI_KEY}).status_code == 200
    assert fresh_client.get("/api/license").status_code == 200
    assert fresh_client.get("/api/quotes/NWR.DEMO").status_code == 200
    estimate = fresh_client.post("/api/runs/estimate", json={"ticker": "NVDA"})
    assert estimate.status_code == 200 and estimate.json()["priced"] is True
    assert fresh_client.delete("/api/demo").json() == {"deleted": 3}


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"version": NOTICES_VERSION, "accepted": False}, "accepted"),
        ({"version": NOTICES_VERSION}, "accepted"),
        ({"version": NOTICES_VERSION, "accepted": "true"}, "accepted"),
        ({"version": NOTICES_VERSION, "accepted": 1}, "accepted"),
        ({"version": "2020-01-01", "accepted": True}, "version"),
        ({"accepted": True}, "version"),
        ({"version": 20261218, "accepted": True}, "version"),
        ({}, "accepted"),
    ],
)
def test_only_a_plain_yes_to_the_current_notices_counts(
    fresh_client: TestClient, body: dict[str, Any], field: str
) -> None:
    response = fresh_client.post("/api/acknowledgement", json=body)
    assert response.status_code == 400
    assert (_error(response)["code"], _error(response)["field"]) == ("validation_error", field)
    assert fresh_client.get("/api/meta").json()["notices"]["acknowledgement"]["required"] is True


def test_the_acknowledgement_body_must_be_a_json_object(fresh_client: TestClient) -> None:
    for content in ("[]", "true", "", "{"):
        response = fresh_client.post(
            "/api/acknowledgement", content=content, headers={"Content-Type": "application/json"}
        )
        assert (response.status_code, _error(response)["code"]) == (400, "validation_error")
    assert fresh_client.get("/api/acknowledgement").status_code == 405


def test_accepting_twice_keeps_the_first_time_and_it_survives_a_restart(
    fresh_client: TestClient, make_app: Callable[..., FastAPI], monkeypatch: pytest.MonkeyPatch
) -> None:
    moments = iter(["2026-12-18T09:00:00Z", "2026-12-19T10:00:00Z"])
    monkeypatch.setattr(acknowledgement, "iso_now", lambda: next(moments))
    first = fresh_client.post("/api/acknowledgement", json=ACCEPT).json()
    again = fresh_client.post("/api/acknowledgement", json=ACCEPT).json()
    assert first == again == {
        "required": False, "acknowledged_at": "2026-12-18T09:00:00Z", "points": list(ACKNOWLEDGEMENT_POINTS),
    }
    restarted_app = make_app(acknowledged=False)
    with TestClient(restarted_app, base_url=BASE_URL) as restarted:
        assert restarted.get("/api/meta").json()["notices"]["acknowledgement"] == first
        stored = restarted_app.state.ctx.db.scalar("SELECT value FROM settings WHERE key = 'acknowledgement'")
    assert json.loads(stored) == {"version": NOTICES_VERSION, "acknowledged_at": "2026-12-18T09:00:00Z"}


def test_the_acknowledgement_is_not_a_setting(fresh_client: TestClient) -> None:
    fresh_client.post("/api/acknowledgement", json=ACCEPT)
    assert "acknowledgement" not in fresh_client.get("/api/settings").json()
    forged = fresh_client.put("/api/settings", json={"acknowledgement": {"version": "x", "acknowledged_at": None}})
    assert (forged.status_code, _error(forged)["field"]) == (400, "acknowledgement")
    assert fresh_client.get("/api/meta").json()["notices"]["acknowledgement"]["required"] is False


def test_changed_notices_are_put_to_the_user_again(
    fresh_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fresh_client.put("/api/settings/keys/openai", json={"value": OPENAI_KEY})
    old = fresh_client.post("/api/acknowledgement", json=ACCEPT).json()
    assert fresh_client.post("/api/runs", json={"ticker": "NVDA"}).status_code == 201

    monkeypatch.setattr(acknowledgement, "NOTICES_VERSION", "2027-03-01")
    monkeypatch.setattr(meta_module, "NOTICES_VERSION", "2027-03-01")
    notices = fresh_client.get("/api/meta").json()["notices"]
    assert notices["version"] == "2027-03-01"
    assert (notices["acknowledgement"]["required"], notices["acknowledgement"]["acknowledged_at"]) == (True, None)
    assert fresh_client.post("/api/runs", json={"ticker": "NVDA"}).status_code == 409
    stale = fresh_client.post("/api/acknowledgement", json=ACCEPT)
    assert (stale.status_code, _error(stale)["field"]) == (400, "version")
    assert "changed" in _error(stale)["message"]

    renewed = fresh_client.post("/api/acknowledgement", json={"version": "2027-03-01", "accepted": True}).json()
    assert renewed["required"] is False and renewed["acknowledged_at"] >= old["acknowledged_at"]
    assert fresh_client.post("/api/runs", json={"ticker": "NVDA"}).status_code == 201


def test_a_visitor_cannot_accept_or_see_when_the_owner_did(make_app: Callable[..., FastAPI]) -> None:
    with TestClient(make_app(acknowledged=False, password=PASSWORD), base_url=BASE_URL) as visitor:
        before = visitor.get("/api/meta").json()["notices"]["acknowledgement"]
        assert before == {"required": True, "points": list(ACKNOWLEDGEMENT_POINTS)}
        refused = visitor.post("/api/acknowledgement", json=ACCEPT)
        assert (refused.status_code, _error(refused)["code"]) == (401, "auth_required")

        assert visitor.post("/api/auth/login", json={"password": PASSWORD}).status_code == 204
        accepted = visitor.post("/api/acknowledgement", json=ACCEPT).json()
        assert accepted["required"] is False
        assert visitor.get("/api/meta").json()["notices"]["acknowledgement"] == accepted

        assert visitor.post("/api/auth/logout").status_code == 204
        after = visitor.get("/api/meta").json()["notices"]["acknowledgement"]
        assert after == {"required": False, "points": list(ACKNOWLEDGEMENT_POINTS)}


def test_no_other_way_to_start_an_analysis_skips_the_notices(make_app: Callable[..., FastAPI]) -> None:
    app = make_app(acknowledged=False)
    ctx = app.state.ctx
    ctx.token_verifier = lambda token: token == "ct_good"
    with TestClient(app, base_url=BASE_URL) as client:
        client.put("/api/settings/keys/openai", json={"value": OPENAI_KEY})
        by_token = client.post("/api/runs", json={"ticker": "NVDA"}, headers={"Authorization": "Bearer ct_good"})
        assert (by_token.status_code, _error(by_token)["code"]) == (409, "acknowledgement_required")
        # What the commercial package calls for batches and schedules.
        for source in ("schedule", "batch", "api"):
            with pytest.raises(ApiError) as caught:
                ctx.runs.create_run({"ticker": "NVDA"}, source=source)
            assert (caught.value.status, caught.value.code) == (409, "acknowledgement_required")
        with pytest.raises(ApiError) as caught:
            ctx.acknowledgement.require()
        assert caught.value.status == 409
        assert ctx.acknowledgement.required is True

        ctx.acknowledgement.accept(NOTICES_VERSION, True)
        ctx.acknowledgement.require()
        assert ctx.acknowledgement.required is False
        assert ctx.runs.create_run({"ticker": "NVDA"}, source="schedule")["source"] == "schedule"


def test_accepting_is_logged_once_without_personal_data(
    fresh_client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="counterthesis.acknowledgement"):
        fresh_client.post("/api/acknowledgement", json=ACCEPT)
        fresh_client.post("/api/acknowledgement", json=ACCEPT)
    assert [record.getMessage() for record in caplog.records] == [
        f"The notices (version {NOTICES_VERSION}) were accepted"
    ]


# -- symbols this build refuses --------------------------------------------------


@pytest.mark.parametrize("ticker", ["GC=F", "gc=f", "  cl=f ", "ES=F", "XAUUSD", "gold"])
def test_futures_are_refused_wherever_a_ticker_is_taken(
    keyed_client: TestClient, fake_engine: FakeEnginePort, ticker: str
) -> None:
    expected = {"code": "validation_error", "field": "ticker", "message": BLOCKED_MESSAGE}
    run = keyed_client.post("/api/runs", json={"ticker": ticker})
    estimate = keyed_client.post("/api/runs/estimate", json={"ticker": ticker})
    for response in (run, estimate):
        assert response.status_code == 400
        assert _error(response) == expected
    assert BLOCKED_MESSAGE == "Futures and other commodity-interest symbols are not supported."
    assert keyed_client.get("/api/runs").json()["total"] == 0
    assert fake_engine.requests == [] and fake_engine.estimates == []


def test_no_prices_are_fetched_for_a_refused_symbol(app: FastAPI, client: TestClient) -> None:
    asked: list[str] = []
    ctx = app.state.ctx
    ctx.quotes = QuoteService(ctx.db, ctx.engine, lambda ticker, start, end: asked.append(ticker) or [])
    for path in ("/api/quotes/GC=F", "/api/quotes/xauusd", "/api/quotes/CL%3DF"):
        response = client.get(path)
        assert response.status_code == 400
        assert _error(response) == {"code": "validation_error", "field": "ticker", "message": BLOCKED_MESSAGE}
    assert asked == []


def test_symbols_that_only_look_similar_are_accepted(keyed_client: TestClient) -> None:
    # Ford, a share class, a currency pair (not on the default list) and a symbol the engine does not rewrite.
    for ticker in ("F", "BF.B", "EURUSD", "NVDA", "BTC-USD", "7203.T"):
        response = keyed_client.post("/api/runs/estimate", json={"ticker": ticker})
        assert response.status_code == 200, (ticker, response.text)


def test_history_can_still_be_searched_for_any_symbol(client: TestClient) -> None:
    assert client.get("/api/runs", params={"ticker": "GC=F"}).json() == {"items": [], "total": 0}


def test_meta_tells_the_client_which_symbols_are_refused(client: TestClient) -> None:
    assert client.get("/api/meta").json()["symbols"] == {"blocked_suffixes": ["=F"]}
    assert DEFAULT_BLOCKED_SUFFIXES == ("=F",)


@pytest.mark.parametrize(
    ("vendor", "expected", "warns"),
    [
        ({}, ("=F",), False),
        ({"symbols": {}}, ("=F",), False),
        ({"symbols": {"blocked_suffixes": None}}, ("=F",), False),
        ({"symbols": {"blocked_suffixes": ["=F"]}}, ("=F",), False),
        ({"symbols": {"blocked_suffixes": [" =f ", "=X", "=F", ".l"]}}, ("=F", "=X", ".L"), False),
        ({"symbols": {"blocked_suffixes": []}}, (), False),
        ({"symbols": {"blocked_suffixes": "=F"}}, ("=F",), True),
        ({"symbols": {"blocked_suffixes": ["=F", 7]}}, ("=F",), True),
        ({"symbols": {"blocked_suffixes": ["=F", " "]}}, ("=F",), True),
        ({"symbols": {"blocked_suffixes": {"=F": True}}}, ("=F",), True),
        ({"symbols": ["=F"]}, ("=F",), False),
    ],
)
def test_the_block_list_comes_from_the_seller_configuration(
    vendor: dict[str, Any], expected: tuple[str, ...], warns: bool, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING, logger="counterthesis.symbols"):
        assert blocked_suffixes_of(vendor) == expected
    assert bool(caplog.records) is warns


def test_symbol_rules_look_at_the_symbol_the_engine_would_fetch(fake_engine: FakeEnginePort) -> None:
    rules = SymbolRules(("=F", "=X"), fake_engine)  # type: ignore[arg-type]
    assert rules.blocked_suffixes == ("=F", "=X")
    assert rules.clean(" nvda ") == "NVDA"
    for refused in ("GC=F", "XAUUSD", "EURUSD", "eurusd=x"):
        with pytest.raises(ValidationError) as caught:
            rules.clean(refused)
        assert (caught.value.field, caught.value.message) == ("ticker", BLOCKED_MESSAGE)
    for malformed in (None, "", "   ", "two words"):
        with pytest.raises(ValidationError) as caught:
            rules.clean(malformed)
        assert caught.value.field == "ticker" and caught.value.message != BLOCKED_MESSAGE
    for not_text in (7, ["NVDA"], {"ticker": "NVDA"}, True):
        with pytest.raises(ValidationError) as caught:
            rules.clean(not_text)
        assert (caught.value.field, caught.value.message) == ("ticker", "ticker must be text.")


def test_an_empty_block_list_refuses_nothing_and_samples_are_never_refused(fake_engine: FakeEnginePort) -> None:
    assert SymbolRules((), fake_engine).clean("gc=f") == "GC=F"  # type: ignore[arg-type]
    assert SymbolRules((".DEMO", "=F"), fake_engine).clean("nwr.demo") == "NWR.DEMO"  # type: ignore[arg-type]


def test_the_real_port_reads_the_engines_own_symbol_table() -> None:
    port = EnginePort()
    assert port.market_symbol("XAUUSD") == "GC=F"
    assert port.market_symbol("WTI") == "CL=F"
    assert port.market_symbol("NVDA") == "NVDA"
    assert port.market_symbol("7203.T") == "7203.T"
    rules = SymbolRules(DEFAULT_BLOCKED_SUFFIXES, port)
    with pytest.raises(ValidationError):
        rules.clean("xauusd")
    assert rules.clean("nvda") == "NVDA"


def test_without_the_engines_symbol_table_symbols_are_checked_as_typed(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(engine_port, "SYMBOL_MODULE", "counterthesis.ct_symbols_that_are_not_there")
    port = EnginePort()
    with caplog.at_level(logging.ERROR, logger="counterthesis.engine_port"):
        assert port.market_symbol("XAUUSD") == "XAUUSD"
        assert port.market_symbol("GC=F") == "GC=F"
    assert len(caplog.records) == 1, "the missing table is reported once"
    rules = SymbolRules(DEFAULT_BLOCKED_SUFFIXES, port)
    assert rules.clean("XAUUSD") == "XAUUSD"
    with pytest.raises(ValidationError):
        rules.clean("GC=F")


def test_the_symbol_table_is_loaded_once(monkeypatch: pytest.MonkeyPatch) -> None:
    table = types.ModuleType("ct_fake_symbol_table")
    calls: list[str] = []
    table.normalize_symbol = lambda ticker: calls.append(ticker) or f"{ticker}=F"  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "ct_fake_symbol_table", table)
    monkeypatch.setattr(engine_port, "SYMBOL_MODULE", "ct_fake_symbol_table")
    port = EnginePort()
    assert [port.market_symbol("AAA"), port.market_symbol("BBB")] == ["AAA=F", "BBB=F"]
    monkeypatch.setattr(engine_port, "SYMBOL_MODULE", "counterthesis.ct_symbols_that_are_not_there")
    assert port.market_symbol("CCC") == "CCC=F" and calls == ["AAA", "BBB", "CCC"]


# -- how ratings are worded ------------------------------------------------------


def test_meta_explains_the_scale_in_the_vocabulary_in_force(client: TestClient) -> None:
    display = client.get("/api/meta").json()["display"]
    assert display == {
        "rating_vocabulary": "verdict",
        "scale_name": "Debate verdict",
        "rating_labels": {
            "BUY": {"short": "Strong bull", "long": "Bull case prevails"},
            "OVERWEIGHT": {"short": "Lean bull", "long": "Bull case leads"},
            "HOLD": {"short": "Even", "long": "Evenly balanced"},
            "UNDERWEIGHT": {"short": "Lean bear", "long": "Bear case leads"},
            "SELL": {"short": "Strong bear", "long": "Bear case prevails"},
            "none": {"short": "No verdict", "long": "No verdict: read the memo"},
        },
    }
    assert list(display["rating_labels"]) == [*RATINGS, "none"]

    saved = client.put("/api/settings", json={"display": {"rating_vocabulary": "analyst"}})
    assert saved.status_code == 200 and saved.json()["display"] == {"rating_vocabulary": "analyst"}
    display = client.get("/api/meta").json()["display"]
    assert (display["rating_vocabulary"], display["scale_name"]) == ("analyst", "Model rating")
    assert [display["rating_labels"][code]["short"] for code in (*RATINGS, "none")] == [
        "Buy", "Overweight", "Hold", "Underweight", "Sell", "No rating",
    ]


def test_every_payload_with_a_rating_words_it_the_same_way(
    app: FastAPI,
    keyed_client: TestClient,
    fake_engine: FakeEnginePort,
    wait_until: Callable[..., None],
    wait_for_run: Callable[..., dict[str, Any]],
    read_events: Callable[..., list[dict[str, Any]]],
) -> None:
    heard: list[tuple[str, Any, Any]] = []
    app.state.ctx.runs.add_listener(lambda event, run: heard.append((event, run["rating"], run["rating_label"])))
    fake_engine.gate.clear()
    created = keyed_client.post("/api/runs", json={"ticker": "NVDA"}).json()
    assert (created["rating"], created["rating_label"]) == (None, "No verdict")
    fake_engine.gate.set()
    done = wait_for_run(keyed_client, created["id"])
    wait_until(lambda: heard[-1][0] == "run.completed", "the listeners to hear the end")

    def decision() -> dict[str, Any]:
        return next(event["data"] for event in read_events(keyed_client, done["id"]) if event["type"] == "decision")

    def listed() -> dict[str, Any]:
        return keyed_client.get("/api/runs").json()["items"][0]

    assert (done["rating"], done["rating_label"]) == ("BUY", "Strong bull")
    assert (listed()["rating"], listed()["rating_label"]) == ("BUY", "Strong bull")
    assert decision() == {"rating": "BUY", "rating_label": "Strong bull"}
    assert heard[0] == ("run.created", None, "No verdict") and heard[-1] == ("run.completed", "BUY", "Strong bull")

    keyed_client.put("/api/settings", json={"display": {"rating_vocabulary": "analyst"}})
    reread = keyed_client.get(f"/api/runs/{done['id']}").json()
    assert (reread["rating"], reread["rating_label"]) == ("BUY", "Buy"), "the code never changes, its wording does"
    assert (listed()["rating"], listed()["rating_label"]) == ("BUY", "Buy")
    assert decision() == {"rating": "BUY", "rating_label": "Buy"}

    # The wording is never stored: the database keeps what the engine said.
    stored = app.state.ctx.db.query(
        "SELECT data FROM run_events WHERE run_id = ? AND type = 'decision'", (done["id"],)
    )
    assert [json.loads(row["data"]) for row in stored] == [{"rating": "BUY"}]


def test_a_run_without_a_rating_is_worded_as_no_verdict(
    keyed_client: TestClient, fake_engine: FakeEnginePort, wait_for_run: Callable[..., dict[str, Any]]
) -> None:
    fake_engine.rating = None
    done = wait_for_run(keyed_client, keyed_client.post("/api/runs", json={"ticker": "NVDA"}).json()["id"])
    assert (done["status"], done["rating"], done["rating_label"]) == ("completed", None, "No verdict")
    keyed_client.put("/api/settings", json={"display": {"rating_vocabulary": "analyst"}})
    assert keyed_client.get(f"/api/runs/{done['id']}").json()["rating_label"] == "No rating"


def test_the_vocabulary_survives_a_restart_and_a_damaged_value_reads_as_the_default(
    client: TestClient, app: FastAPI, make_app: Callable[..., FastAPI]
) -> None:
    client.put("/api/settings", json={"display": {"rating_vocabulary": "analyst"}})
    with TestClient(make_app(), base_url=BASE_URL) as restarted:
        assert restarted.get("/api/settings").json()["display"] == {"rating_vocabulary": "analyst"}
        assert restarted.put("/api/settings", json={"display": {}}).json()["display"] == {"rating_vocabulary": "analyst"}
    app.state.ctx.db.execute("UPDATE settings SET value = ? WHERE key = 'display'", ('{"rating_vocabulary": "tarot"}',))
    assert app.state.ctx.settings.rating_vocabulary() == "verdict"
    assert client.get("/api/meta").json()["display"]["rating_vocabulary"] == "verdict"


# -- the sentiment analyst is opt-in ---------------------------------------------


def test_the_sentiment_analyst_joins_only_when_asked(keyed_client: TestClient) -> None:
    by_default = keyed_client.post("/api/runs", json={"ticker": "NVDA"}).json()
    assert by_default["params"]["analysts"] == ["market", "news", "fundamentals"]
    assert "Sentiment Analyst" not in [agent["agent"] for agent in by_default["agents"]]
    assert not {"reddit", "stocktwits"} & set(by_default["params"]["data_sources"])

    asked = keyed_client.post("/api/runs", json={"ticker": "NVDA", "analysts": ["social", "market"]}).json()
    assert asked["params"]["analysts"] == ["market", "social"]
    assert {"reddit", "stocktwits"} <= set(asked["params"]["data_sources"])

    keyed_client.put("/api/settings", json={"defaults": {"analysts": ["market", "social", "news", "fundamentals"]}})
    saved_default = keyed_client.post("/api/runs", json={"ticker": "NVDA"}).json()
    assert saved_default["params"]["analysts"] == ["market", "social", "news", "fundamentals"]
    assert "Sentiment Analyst" in [agent["agent"] for agent in saved_default["agents"]]


# -- what a run says about itself ------------------------------------------------


def _request(*analysts: str, demo: bool = False) -> RunRequest:
    return RunRequest(
        ticker="NWR.DEMO" if demo else "NVDA", trade_date="2026-12-17", analysts=tuple(analysts), depth=1,
        provider="openai", quick_model="gpt-quick", deep_model="gpt-deep", demo=demo,
    )


@pytest.mark.parametrize(
    ("analysts", "vendors", "keys", "expected"),
    [
        (("market",), {}, (), ["yahoo"]),
        (("news",), {}, (), ["yahoo", "polymarket"]),
        (("news",), {}, ("fred",), ["yahoo", "polymarket", "fred"]),
        (("fundamentals",), {}, (), ["yahoo", "sec_edgar"]),
        (("social",), {}, (), ["yahoo", "reddit", "stocktwits"]),
        (("market", "social", "news", "fundamentals"), {}, ("fred", "alpha_vantage"),
         ["yahoo", "sec_edgar", "polymarket", "fred", "reddit", "stocktwits"]),
        (("market",), {"core_stock_apis": "alpha_vantage,yfinance"}, (), ["yahoo"]),
        (("market",), {"core_stock_apis": "alpha_vantage,yfinance"}, ("alpha_vantage",), ["yahoo", "alpha_vantage"]),
        (("market",), {"technical_indicators": " alpha_vantage "}, ("alpha_vantage",), ["yahoo", "alpha_vantage"]),
        (("market",), {"news_data": "alpha_vantage"}, ("alpha_vantage",), ["yahoo"]),
        (("fundamentals",), {"fundamental_data": "yfinance"}, (), ["yahoo"]),
        (("news",), {"prediction_markets": "", "macro_data": "somewhere_else"}, ("fred",), ["yahoo"]),
        ((), {}, ("fred",), ["yahoo"]),
    ],
)
def test_the_data_sources_of_a_run_follow_its_analysts_vendors_and_keys(
    analysts: tuple[str, ...], vendors: dict[str, str], keys: tuple[str, ...], expected: list[str]
) -> None:
    chains = {**DEFAULT_DATA_VENDORS, **vendors}
    found = data_sources_for(_request(*analysts), chains, keys)
    assert found == expected
    order = [source["id"] for source in DATA_SOURCES]
    assert found == sorted(found, key=order.index), "listed in the order of notices.DATA_SOURCES"


def test_a_sample_run_reads_no_outside_source() -> None:
    assert data_sources_for(_request("market", "social", "news", "fundamentals", demo=True), DEFAULT_DATA_VENDORS, ("fred",)) == []


def test_a_finished_run_carries_the_ai_marker_and_the_report_disclaimer(
    keyed_client: TestClient, fake_engine: FakeEnginePort, wait_for_run: Callable[..., dict[str, Any]]
) -> None:
    keyed_client.put("/api/settings/keys/fred", json={"value": "fred-key-0123456789abcdef"})
    fake_engine.gate.clear()
    created = keyed_client.post("/api/runs", json={"ticker": "NVDA"}).json()
    sources = ["yahoo", "sec_edgar", "polymarket", "fred"]
    assert created["params"]["data_sources"] == sources

    # Unfinished: marked as AI output already, dated by when it started (or was asked for).
    assert created["ai"] == ai_marker(version=__version__, models=["gpt-quick", "gpt-deep"])
    assert "generated_at" not in created["ai"]
    assert readable_time(created["started_at"] or created["created_at"]) in created["disclaimer"]

    fake_engine.gate.set()
    done = wait_for_run(keyed_client, created["id"])
    assert done["ai"] == {
        "ai_generated": True,
        "generator": {"name": "Counterthesis", "version": __version__, "engine": "TradingAgents 0.7.1"},
        "models": ["gpt-quick", "gpt-deep"],
        "generated_at": done["finished_at"],
    }
    assert done["disclaimer"] == report_disclaimer(
        generated_at=readable_time(done["finished_at"]),
        models=["gpt-quick", "gpt-deep"],
        data_sources=[SOURCE_NAME[source] for source in sources],
    )
    for name in ("gpt-quick", "gpt-deep", SOURCE_NAME["yahoo"], SOURCE_NAME["fred"], readable_time(done["finished_at"])):
        assert name in done["disclaimer"]

    # Only the detail form carries them, and they are not stored with the run.
    listed = keyed_client.get("/api/runs").json()["items"][0]
    assert "ai" not in listed and "disclaimer" not in listed
    assert "fred-key" not in json.dumps(done)


def test_what_a_run_read_is_fixed_when_it_is_created(
    keyed_client: TestClient, wait_for_run: Callable[..., dict[str, Any]]
) -> None:
    done = wait_for_run(keyed_client, keyed_client.post("/api/runs", json={"ticker": "NVDA"}).json()["id"])
    keyed_client.put("/api/settings", json={"data_vendors": {"fundamental_data": "yfinance"}})
    keyed_client.put("/api/settings/keys/fred", json={"value": "fred-key-0123456789abcdef"})
    later = keyed_client.get(f"/api/runs/{done['id']}").json()
    assert later["params"]["data_sources"] == done["params"]["data_sources"] == ["yahoo", "sec_edgar", "polymarket"]
    assert later["disclaimer"] == done["disclaimer"]
    newer = keyed_client.post("/api/runs", json={"ticker": "NVDA"}).json()
    assert newer["params"]["data_sources"] == ["yahoo", "polymarket", "fred"]


def test_a_sample_run_is_marked_as_ai_output_that_no_model_wrote(
    client: TestClient, wait_for_run: Callable[..., dict[str, Any]]
) -> None:
    done = wait_for_run(client, client.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()["id"])
    assert done["params"]["data_sources"] == []
    assert done["ai"] == ai_marker(version=__version__, generated_at=done["finished_at"])
    assert "models" not in done["ai"]
    assert done["disclaimer"] == report_disclaimer(
        generated_at=readable_time(done["finished_at"]), data_sources=["simulated sample data"]
    )
    assert "gpt-quick" not in done["disclaimer"] and "Yahoo" not in done["disclaimer"]

    client.post("/api/demo/seed")
    seeded = client.get("/api/runs", params={"limit": 1, "offset": 1}).json()["items"][0]
    detail = client.get(f"/api/runs/{seeded['id']}").json()
    assert detail["params"]["data_sources"] == [] and "models" not in detail["ai"]
    assert "simulated sample data" in detail["disclaimer"]


def test_run_notices_name_the_seller_and_list_a_shared_model_once() -> None:
    run = {
        "is_demo": False, "created_at": "2026-12-18T05:00:00Z", "started_at": "2026-12-18T05:00:02Z",
        "finished_at": "2026-12-18T05:07:41Z",
        "params": {"quick_model": "one-model", "deep_model": "one-model", "data_sources": ["yahoo", "retired_source"]},
    }
    assert run_models(run) == ["one-model"]
    notices = run_notices(run, "Acme Research")
    assert notices["ai"]["models"] == ["one-model"] and notices["ai"]["generated_at"] == "2026-12-18T05:07:41Z"
    assert notices["disclaimer"] == report_disclaimer(
        generated_at="2026-12-18 05:07 UTC", models=["one-model"], data_sources=[SOURCE_NAME["yahoo"]],
        vendor_name="Acme Research",
    )
    assert "Acme Research" in notices["disclaimer"]

    running = {**run, "finished_at": None}
    assert "2026-12-18 05:00 UTC" in run_notices(running, None)["disclaimer"]
    assert "generated_at" not in run_notices(running, None)["ai"]
    queued = {**running, "started_at": None, "created_at": "2026-12-17T23:59:59Z"}
    assert "2026-12-17 23:59 UTC" in run_notices(queued, None)["disclaimer"]
    assert run_models({"is_demo": True, "params": {"quick_model": "a", "deep_model": "b"}}) == []
    assert run_models({"is_demo": False, "params": {}}) == []


# -- a worker that cannot start ---------------------------------------------------


def test_a_run_whose_worker_cannot_start_fails_instead_of_waiting_forever(
    app: FastAPI,
    keyed_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    wait_for_run: Callable[..., dict[str, Any]],
    read_events: Callable[..., list[dict[str, Any]]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    real_start = threading.Thread.start
    refuse = True

    def start(thread: threading.Thread) -> None:
        if refuse and thread.name.startswith("ct-run_"):
            raise RuntimeError("can't start new thread")
        real_start(thread)

    monkeypatch.setattr(threading.Thread, "start", start)
    with caplog.at_level(logging.ERROR, logger="counterthesis.runs"):
        created = keyed_client.post("/api/runs", json={"ticker": "NVDA"})
    assert created.status_code == 201
    failed = keyed_client.get(f"/api/runs/{created.json()['id']}").json()
    assert (failed["status"], failed["error_code"], failed["error"]) == ("failed", ENGINE_FAILURE_CODE, UNEXPECTED_MESSAGE)
    assert [event["type"] for event in read_events(keyed_client, failed["id"])][-2:] == ["run.status", "done"]
    assert any("could not start a worker thread" in record.getMessage() for record in caplog.records)
    assert app.state.ctx.runs.queued_count() == 0

    refuse = False
    retried = keyed_client.post("/api/runs", json={"ticker": "NVDA"}).json()
    assert wait_for_run(keyed_client, retried["id"])["status"] == "completed"
