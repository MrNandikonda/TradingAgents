"""Runs over HTTP: lifecycle, mirroring, failure mapping, cancel, queueing, listing, editing."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from conftest import FINAL_DECISION, MARKET_REPORT, FakeEnginePort
from fastapi import FastAPI
from fastapi.testclient import TestClient

from counterthesis import runs as runs_module
from counterthesis.contracts import (
    AGENTS,
    EngineError,
    RunCancelled,
    RunRequest,
    RunResult,
    utc_today,
)

DEFAULT_ANALYSTS = ["market", "news", "fundamentals"]
# The sentiment analyst is opt-in, so a run on the built-in defaults has no such agent.
DEFAULT_AGENTS = [agent for agent in AGENTS if agent != "Sentiment Analyst"]


def _error(response: Any) -> dict[str, Any]:
    return response.json()["error"]


def _types(events: list[dict[str, Any]]) -> list[str]:
    return [event["type"] for event in events]


# -- lifecycle ----------------------------------------------------------------


def test_a_run_goes_from_queued_to_completed_with_everything_mirrored(
    keyed_client: TestClient,
    fake_engine: FakeEnginePort,
    wait_until: Callable[..., None],
    wait_for_run: Callable[..., dict[str, Any]],
    read_events: Callable[..., list[dict[str, Any]]],
) -> None:
    fake_engine.gate.clear()
    response = keyed_client.post("/api/runs", json={"ticker": "nvda", "depth": "standard"})
    assert response.status_code == 201
    created = response.json()
    run_id = created["id"]
    assert run_id.startswith("run_")
    assert created["ticker"] == "NVDA" and created["trade_date"] == utc_today().isoformat()
    assert created["status"] in ("queued", "running")
    assert (created["source"], created["is_demo"], created["backdated"]) == ("manual", False, False)
    assert created["rating"] is None and created["error"] is None and created["error_code"] is None
    assert created["params"]["analysts"] == DEFAULT_ANALYSTS
    assert created["params"]["depth"] == 3
    assert (created["params"]["provider"], created["params"]["quick_model"], created["params"]["deep_model"]) == (
        "openai", "gpt-quick", "gpt-deep",
    )
    assert created["note"] == "" and created["pinned"] is False
    assert created["batch_id"] is None and created["schedule_id"] is None
    assert [agent["agent"] for agent in created["agents"]] == DEFAULT_AGENTS

    wait_until(lambda: fake_engine.waiting == 1, "the engine to reach its checkpoint")
    midway = keyed_client.get(f"/api/runs/{run_id}").json()
    assert midway["status"] == "running" and midway["started_at"] and midway["finished_at"] is None
    assert midway["last_seq"] == 8
    assert midway["sections"] == [{
        "key": "market_report", "title": "Market & Technicals", "agent": "Market Analyst",
        "content": MARKET_REPORT, "updated_at": midway["sections"][0]["updated_at"],
    }]
    statuses = {agent["agent"]: agent["status"] for agent in midway["agents"]}
    assert statuses["Market Analyst"] == "completed"
    assert set(statuses.values()) == {"completed", "pending"}
    assert midway["agents"][0] == {"agent": "Market Analyst", "team": "Analyst Team", "status": "completed"}

    fake_engine.gate.set()
    done = wait_for_run(keyed_client, run_id)
    assert done["status"] == "completed" and done["rating"] == "BUY" and done["finished_at"]
    assert done["stats"] == {
        "llm_calls": 3, "tool_calls": 1, "tokens_in": 1200, "tokens_out": 340,
        "est_cost_usd": 0.0123, "elapsed_s": done["stats"]["elapsed_s"],
    }
    assert [section["key"] for section in done["sections"]] == ["market_report", "final_decision"]
    assert done["sections"][1]["content"] == FINAL_DECISION
    assert all(agent["status"] == "completed" for agent in done["agents"])

    events = read_events(keyed_client, run_id)
    assert [event["seq"] for event in events] == list(range(1, len(events) + 1))
    assert done["last_seq"] == len(events)
    assert _types(events)[:8] == [
        "run.status", "run.status", "agent.status", "message", "tool.call", "section", "section", "agent.status",
    ]
    assert events[0]["data"] == {"status": "queued", "error": None}
    assert events[1]["data"] == {"status": "running", "error": None}
    assert events[4]["data"] == {"name": "get_stock_data", "args": {"ticker": "NVDA"}}
    assert events[5]["data"] == {
        "key": "market_report", "title": "Market & Technicals", "agent": "Market Analyst",
        "content": "## Market\n\nFirst look.",
    }
    assert _types(events)[-2:] == ["run.status", "done"]
    assert events[-2]["data"] == {"status": "completed", "error": None}
    assert events[-1]["data"] == {"status": "completed"}
    decision = events[_types(events).index("decision")]
    assert decision["data"] == {"rating": "BUY", "rating_label": "Strong bull"}
    assert all(event["ts"].endswith("Z") for event in events)


def test_a_completed_run_may_have_no_rating(
    keyed_client: TestClient,
    fake_engine: FakeEnginePort,
    wait_for_run: Callable[..., dict[str, Any]],
    read_events: Callable[..., list[dict[str, Any]]],
) -> None:
    fake_engine.rating = None
    run_id = keyed_client.post("/api/runs", json={"ticker": "NVDA"}).json()["id"]
    done = wait_for_run(keyed_client, run_id)
    assert done["status"] == "completed" and done["rating"] is None and done["error"] is None
    decisions = [event["data"] for event in read_events(keyed_client, run_id) if event["type"] == "decision"]
    assert decisions == [{"rating": None, "rating_label": "No verdict"}]
    assert keyed_client.get("/api/runs", params={"rating": "none"}).json()["total"] == 1


def test_only_the_chosen_analysts_take_part(
    keyed_client: TestClient, wait_for_run: Callable[..., dict[str, Any]]
) -> None:
    created = keyed_client.post("/api/runs", json={"ticker": "NVDA", "analysts": ["news", "market"]}).json()
    assert created["params"]["analysts"] == ["market", "news"]
    agents = [agent["agent"] for agent in created["agents"]]
    assert "Sentiment Analyst" not in agents and "Fundamentals Analyst" not in agents
    assert agents[:3] == ["Market Analyst", "News Analyst", "Bull Researcher"]
    assert len(wait_for_run(keyed_client, created["id"])["agents"]) == len(AGENTS) - 2


def test_an_empty_analyst_list_means_the_saved_defaults(client: TestClient) -> None:
    client.put("/api/settings", json={"defaults": {"analysts": ["news", "market"]}})
    created = client.post("/api/runs", json={"ticker": "NWR.DEMO", "analysts": []}).json()
    assert created["params"]["analysts"] == ["market", "news"]


def test_crypto_pairs_drop_the_fundamentals_analyst(keyed_client: TestClient) -> None:
    created = keyed_client.post("/api/runs", json={"ticker": "btc-usd"}).json()
    assert created["ticker"] == "BTC-USD"
    assert created["params"]["analysts"] == ["market", "news"]
    assert "Fundamentals Analyst" not in [agent["agent"] for agent in created["agents"]]


def test_what_the_engine_only_returns_is_stored_as_events_too(
    keyed_client: TestClient,
    fake_engine: FakeEnginePort,
    wait_for_run: Callable[..., dict[str, Any]],
    read_events: Callable[..., list[dict[str, Any]]],
) -> None:
    def quiet_engine(port: FakeEnginePort, req: RunRequest, emit: Any, should_cancel: Any) -> RunResult:
        emit("section", {"key": "trader_plan", "content": "Draft plan."})
        emit("unknown.event", {"anything": 1})
        emit("section", {"key": "not_a_section", "content": "dropped"})
        emit("agent.status", {"agent": "Nobody", "status": "completed"})
        emit("message", {"kind": "agent", "agent": "Trader", "content": "x" * 5000})
        return RunResult(
            rating="sell",
            sections={"trader_plan": "Final plan.", "final_decision": "Sell.", "bogus": "ignored"},
            stats={"llm_calls": 2, "tokens_in": 10, "tokens_out": 5, "est_cost_usd": None},
        )

    fake_engine.script = quiet_engine
    run_id = keyed_client.post("/api/runs", json={"ticker": "NVDA"}).json()["id"]
    done = wait_for_run(keyed_client, run_id)
    assert done["status"] == "completed" and done["rating"] is None
    assert {section["key"]: section["content"] for section in done["sections"]} == {
        "trader_plan": "Final plan.", "final_decision": "Sell.",
    }
    assert done["stats"]["llm_calls"] == 2 and done["stats"]["est_cost_usd"] is None
    events = read_events(keyed_client, run_id)
    assert "unknown.event" not in _types(events)
    assert [e["data"]["content"] for e in events if e["type"] == "section"] == ["Draft plan.", "Final plan.", "Sell."]
    assert [len(e["data"]["content"]) for e in events if e["type"] == "message"] == [2000]
    assert [e["data"] for e in events if e["type"] == "decision"] == [{"rating": None, "rating_label": "No verdict"}]
    completed = {e["data"]["agent"] for e in events if e["type"] == "agent.status" and e["data"]["status"] == "completed"}
    assert completed == set(DEFAULT_AGENTS)
    assert _types(events)[-1] == "done"


def test_trade_dates_well_in_the_past_are_marked_backdated(keyed_client: TestClient) -> None:
    today = utc_today()
    yesterday = keyed_client.post("/api/runs", json={"ticker": "NVDA", "trade_date": (today - timedelta(days=1)).isoformat()})
    last_month = keyed_client.post("/api/runs", json={"ticker": "NVDA", "trade_date": (today - timedelta(days=30)).isoformat()})
    assert yesterday.json()["backdated"] is False
    assert last_month.json()["backdated"] is True


# -- what the engine is given -------------------------------------------------


def test_the_engine_gets_keys_prices_and_settings(
    keyed_client: TestClient, fake_engine: FakeEnginePort, wait_for_run: Callable[..., dict[str, Any]], data_dir: Any
) -> None:
    keyed_client.put("/api/settings", json={
        "budget": {"max_cost_per_run_usd": 1.5},
        "runtime": {"memory_log": False, "sec_user_agent": "Jane Doe jane@example.com"},
        "data_vendors": {"news_data": "alpha_vantage,yfinance"},
        "prices": [{"provider": "openai", "model": "gpt-mini", "input_per_mtok": 0.5, "output_per_mtok": 1.5}],
    })
    run = keyed_client.post("/api/runs", json={
        "ticker": "NVDA", "quick_model": "gpt-mini", "output_language": "Japanese",
        "options": {"openai_reasoning_effort": "high"},
    }).json()
    wait_for_run(keyed_client, run["id"])
    request, context = fake_engine.requests[-1], fake_engine.contexts[-1]
    assert (request.ticker, request.provider, request.quick_model, request.deep_model) == (
        "NVDA", "openai", "gpt-mini", "gpt-deep",
    )
    assert request.output_language == "Japanese" and request.demo is False
    assert request.options == {"openai_reasoning_effort": "high", "max_cost_usd": 1.5}
    assert run["params"]["options"] == request.options
    assert context.api_keys == {"openai": "sk-test-0123456789abcdef"}
    assert context.data_dir == str(data_dir / "engine") and (data_dir / "engine").is_dir()
    assert context.data_vendors["news_data"] == "alpha_vantage,yfinance"
    assert context.prices[("openai", "gpt-mini")] == (0.5, 1.5)
    assert context.prices[("openai", "gpt-deep")] == (10.0, 30.0)
    assert context.memory_enabled is False and context.sec_user_agent == "Jane Doe jane@example.com"
    assert context.demo_speed == 0.0


def test_a_lower_cap_sent_with_the_run_wins_over_the_budget(
    keyed_client: TestClient, fake_engine: FakeEnginePort, wait_for_run: Callable[..., dict[str, Any]]
) -> None:
    keyed_client.put("/api/settings", json={"budget": {"max_cost_per_run_usd": 2}})
    lower = keyed_client.post("/api/runs", json={"ticker": "NVDA", "options": {"max_cost_usd": 0.5}}).json()
    higher = keyed_client.post("/api/runs", json={"ticker": "NVDA", "options": {"max_cost_usd": 9}}).json()
    assert lower["params"]["options"] == {"max_cost_usd": 0.5}
    assert higher["params"]["options"] == {"max_cost_usd": 2.0}
    for run in (lower, higher):
        wait_for_run(keyed_client, run["id"])


def test_sample_runs_need_no_key_and_get_none(
    client: TestClient, fake_engine: FakeEnginePort, wait_for_run: Callable[..., dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-env-should-not-reach-a-sample-run")
    created = client.post("/api/runs", json={"ticker": "nwr.demo"})
    assert created.status_code == 201
    assert created.json()["is_demo"] is True and created.json()["params"]["demo"] is True
    assert wait_for_run(client, created.json()["id"])["status"] == "completed"
    assert fake_engine.requests[-1].demo is True
    assert fake_engine.contexts[-1].api_keys == {}


def test_a_key_from_the_environment_is_enough(
    client: TestClient, fake_engine: FakeEnginePort, wait_for_run: Callable[..., dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-from-the-environment")
    created = client.post("/api/runs", json={"ticker": "NVDA", "provider": "anthropic"})
    assert created.status_code == 201
    assert created.json()["params"]["quick_model"] == "claude-quick"
    wait_for_run(client, created.json()["id"])
    assert fake_engine.contexts[-1].api_keys == {"anthropic": "sk-ant-from-the-environment"}


# -- input validation ---------------------------------------------------------


def test_a_provider_without_a_key_is_rejected_with_missing_api_key(client: TestClient) -> None:
    response = client.post("/api/runs", json={"ticker": "NVDA"})
    assert response.status_code == 400
    error = _error(response)
    assert (error["code"], error["field"]) == ("missing_api_key", "provider")
    assert "OpenAI" in error["message"] and "NWR.DEMO" in error["message"]
    assert client.get("/api/runs").json()["total"] == 0


def test_a_provider_that_needs_no_key_is_accepted(client: TestClient) -> None:
    response = client.post("/api/runs", json={"ticker": "NVDA", "provider": "ollama", "quick_model": "llama-custom"})
    assert response.status_code == 201
    assert response.json()["params"]["quick_model"] == "llama-custom"


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({}, "ticker"),
        ({"ticker": ""}, "ticker"),
        ({"ticker": "not a ticker!"}, "ticker"),
        ({"ticker": 42}, "ticker"),
        ({"ticker": "FOO.DEMO"}, "ticker"),
        ({"ticker": "NWR.DEMO", "trade_date": "17/12/2026"}, "trade_date"),
        ({"ticker": "NWR.DEMO", "trade_date": "2999-01-01"}, "trade_date"),
        ({"ticker": "NWR.DEMO", "analysts": ["market", "astrology"]}, "analysts"),
        ({"ticker": "NWR.DEMO", "analysts": "market"}, "analysts"),
        ({"ticker": "NWR.DEMO", "depth": "bottomless"}, "depth"),
        ({"ticker": "NWR.DEMO", "depth": 99}, "depth"),
        ({"ticker": "NWR.DEMO", "demo": "yes"}, "demo"),
        ({"ticker": "NWR.DEMO", "output_language": "x" * 100}, "output_language"),
        ({"ticker": "NVDA", "provider": "skynet"}, "provider"),
        ({"ticker": "NVDA", "quick_model": "claude-quick"}, "quick_model"),
        ({"ticker": "NVDA", "deep_model": "has space"}, "deep_model"),
        ({"ticker": "NVDA", "options": {"anthropic_effort": "high"}}, "options"),
        ({"ticker": "NVDA", "options": {"openai_reasoning_effort": "extreme"}}, "options"),
        ({"ticker": "NVDA", "options": {"max_cost_usd": -1}}, "options"),
        ({"ticker": "NVDA", "options": "fast"}, "options"),
        ({"ticker": "NVDA", "backend_url": "ftp://example.com"}, "backend_url"),
        ({"ticker": "NVDA", "provider": "azure", "quick_model": "gpt", "deep_model": "gpt"}, "backend_url"),
    ],
)
def test_bad_input_names_the_field(keyed_client: TestClient, body: dict[str, Any], field: str) -> None:
    response = keyed_client.post("/api/runs", json=body)
    assert response.status_code == 400, response.text
    error = _error(response)
    assert error["code"] == "validation_error" and error["field"] == field and error["message"]
    assert keyed_client.get("/api/runs").json()["total"] == 0


# -- failures -----------------------------------------------------------------


def test_an_engine_error_becomes_a_failed_run_with_its_code_and_message(
    keyed_client: TestClient,
    fake_engine: FakeEnginePort,
    wait_for_run: Callable[..., dict[str, Any]],
    read_events: Callable[..., list[dict[str, Any]]],
) -> None:
    fake_engine.error = EngineError("provider_auth", "OpenAI rejected the API key. Check it in Settings.")
    run_id = keyed_client.post("/api/runs", json={"ticker": "NVDA"}).json()["id"]
    failed = wait_for_run(keyed_client, run_id)
    assert failed["status"] == "failed" and failed["rating"] is None and failed["finished_at"]
    assert failed["error_code"] == "provider_auth"
    assert failed["error"] == "OpenAI rejected the API key. Check it in Settings."
    assert [section["key"] for section in failed["sections"]] == ["market_report"]
    events = read_events(keyed_client, run_id)
    assert events[-2]["data"] == {"status": "failed", "error": failed["error"]}
    assert events[-1] == {**events[-1], "type": "done", "data": {"status": "failed"}}


def test_an_unexpected_exception_is_logged_but_never_shown(
    keyed_client: TestClient,
    fake_engine: FakeEnginePort,
    wait_for_run: Callable[..., dict[str, Any]],
    read_events: Callable[..., list[dict[str, Any]]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake_engine.error = RuntimeError("database password is hunter2")
    with caplog.at_level(logging.ERROR, logger="counterthesis.runs"):
        run_id = keyed_client.post("/api/runs", json={"ticker": "NVDA"}).json()["id"]
        failed = wait_for_run(keyed_client, run_id)
    assert failed["status"] == "failed" and failed["error_code"] == "engine_failure"
    assert "hunter2" not in keyed_client.get(f"/api/runs/{run_id}").text
    assert "server log" in failed["error"]
    assert all("hunter2" not in str(event) for event in read_events(keyed_client, run_id))
    assert "hunter2" in caplog.text and "Traceback" in caplog.text


def test_a_failed_run_keeps_no_rating(
    keyed_client: TestClient, fake_engine: FakeEnginePort, wait_for_run: Callable[..., dict[str, Any]]
) -> None:
    def decide_then_crash(port: FakeEnginePort, req: RunRequest, emit: Any, should_cancel: Any) -> RunResult:
        emit("decision", {"rating": "BUY"})
        raise EngineError("budget_exceeded", "The run stopped at its cost limit.")

    fake_engine.script = decide_then_crash
    run_id = keyed_client.post("/api/runs", json={"ticker": "NVDA"}).json()["id"]
    failed = wait_for_run(keyed_client, run_id)
    assert (failed["status"], failed["error_code"], failed["rating"]) == ("failed", "budget_exceeded", None)


def test_an_engine_that_cannot_be_built_fails_the_run(
    keyed_client: TestClient, fake_engine: FakeEnginePort, wait_for_run: Callable[..., dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(req: RunRequest, ctx: Any) -> Any:
        raise EngineError("missing_api_key", "No API key is configured for OpenAI.")

    monkeypatch.setattr(fake_engine, "get_engine", broken)
    run_id = keyed_client.post("/api/runs", json={"ticker": "NVDA"}).json()["id"]
    failed = wait_for_run(keyed_client, run_id)
    assert (failed["status"], failed["error_code"]) == ("failed", "missing_api_key")


# -- cancel -------------------------------------------------------------------


def test_cancelling_a_running_run(
    keyed_client: TestClient,
    fake_engine: FakeEnginePort,
    wait_until: Callable[..., None],
    wait_for_run: Callable[..., dict[str, Any]],
    read_events: Callable[..., list[dict[str, Any]]],
) -> None:
    fake_engine.gate.clear()
    run_id = keyed_client.post("/api/runs", json={"ticker": "NVDA"}).json()["id"]
    wait_until(lambda: fake_engine.waiting == 1, "the engine to reach its checkpoint")
    response = keyed_client.post(f"/api/runs/{run_id}/cancel")
    assert response.status_code == 202
    assert response.json()["id"] == run_id and response.json()["status"] in ("running", "cancelled")
    cancelled = wait_for_run(keyed_client, run_id)
    assert cancelled["status"] == "cancelled" and cancelled["rating"] is None and cancelled["error"] is None
    events = read_events(keyed_client, run_id)
    assert _types(events)[-2:] == ["run.status", "done"]
    assert events[-1]["data"] == {"status": "cancelled"}
    notices = [e["data"] for e in events if e["type"] == "message" and e["data"]["kind"] == "system"]
    assert len(notices) == 1 and "Cancellation requested" in notices[0]["content"]

    again = keyed_client.post(f"/api/runs/{run_id}/cancel")
    assert again.status_code == 409
    assert _error(again)["code"] == "conflict"


def test_cancelling_a_waiting_run_is_immediate(
    make_app: Callable[..., FastAPI], fake_engine: FakeEnginePort, wait_until: Callable[..., None],
    wait_for_run: Callable[..., dict[str, Any]],
) -> None:
    fake_engine.gate.clear()
    with TestClient(make_app(max_concurrent_runs=1), base_url="http://localhost") as client:
        first = client.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()["id"]
        second = client.post("/api/runs", json={"ticker": "HLX.DEMO"}).json()["id"]
        wait_until(lambda: fake_engine.waiting == 1, "the first run to start")
        assert client.get(f"/api/runs/{second}").json()["status"] == "queued"
        response = client.post(f"/api/runs/{second}/cancel")
        assert response.status_code == 202 and response.json()["status"] == "cancelled"
        assert response.json()["started_at"] is None
        fake_engine.gate.set()
        assert wait_for_run(client, first)["status"] == "completed"
        assert len(fake_engine.requests) == 1


def test_cancel_and_other_actions_on_an_unknown_run_are_404(client: TestClient) -> None:
    for method, path in (
        ("POST", "/api/runs/run_missing/cancel"), ("GET", "/api/runs/run_missing"),
        ("DELETE", "/api/runs/run_missing"), ("GET", "/api/runs/run_missing/export"),
        ("GET", "/api/runs/run_missing/events"),
    ):
        response = client.request(method, path)
        assert response.status_code == 404, path
        assert _error(response)["code"] == "not_found"
    assert client.patch("/api/runs/run_missing", json={"pinned": True}).status_code == 404


# -- queueing -----------------------------------------------------------------


def test_runs_beyond_the_concurrency_limit_wait_their_turn(
    client: TestClient, fake_engine: FakeEnginePort, wait_until: Callable[..., None],
    wait_for_run: Callable[..., dict[str, Any]],
) -> None:
    fake_engine.gate.clear()
    ids = [client.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()["id"] for _ in range(3)]
    wait_until(lambda: fake_engine.waiting == 2, "two runs to be working")
    statuses = [client.get(f"/api/runs/{run_id}").json()["status"] for run_id in ids]
    assert statuses == ["running", "running", "queued"]

    settings = client.put("/api/settings", json={"runtime": {"max_concurrent_runs": 3}})
    assert settings.status_code == 200
    wait_until(lambda: fake_engine.waiting == 3, "the third run to start after the limit was raised")
    fake_engine.gate.set()
    assert [wait_for_run(client, run_id)["status"] for run_id in ids] == ["completed"] * 3


def test_a_full_queue_answers_429(
    make_app: Callable[..., FastAPI], fake_engine: FakeEnginePort, wait_until: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runs_module, "MAX_QUEUED_RUNS", 2)
    fake_engine.gate.clear()
    with TestClient(make_app(max_concurrent_runs=1), base_url="http://localhost") as client:
        assert client.post("/api/runs", json={"ticker": "NWR.DEMO"}).status_code == 201
        wait_until(lambda: fake_engine.waiting == 1, "the first run to start")
        assert client.post("/api/runs", json={"ticker": "NWR.DEMO"}).status_code == 201
        assert client.post("/api/runs", json={"ticker": "NWR.DEMO"}).status_code == 201
        full = client.post("/api/runs", json={"ticker": "NWR.DEMO"})
        assert full.status_code == 429
        assert _error(full)["code"] == "rate_limited"
        assert client.get("/api/runs").json()["total"] == 3
        fake_engine.gate.set()


# -- listeners ----------------------------------------------------------------


def test_listeners_hear_the_lifecycle_and_cannot_break_it(
    app: FastAPI, client: TestClient, fake_engine: FakeEnginePort, wait_for_run: Callable[..., dict[str, Any]],
    wait_until: Callable[..., None],
) -> None:
    heard: list[tuple[str, str, str]] = []

    def broken(event: str, run: dict[str, Any]) -> None:
        raise RuntimeError("a listener bug")

    app.state.ctx.runs.add_listener(broken)
    app.state.ctx.runs.add_listener(lambda event, run: heard.append((event, run["id"], run["status"])))
    ok = client.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()["id"]
    wait_for_run(client, ok)
    fake_engine.error = EngineError("data_unavailable", "No data.")
    bad = client.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()["id"]
    wait_for_run(client, bad)
    fake_engine.error = None
    fake_engine.gate.clear()
    stopped = client.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()["id"]
    wait_until(lambda: fake_engine.waiting == 1, "the engine to reach its checkpoint")
    client.post(f"/api/runs/{stopped}/cancel")
    wait_for_run(client, stopped)
    client.delete(f"/api/runs/{ok}")
    wait_until(lambda: len(heard) == 10, "every lifecycle event")
    assert heard == [
        ("run.created", ok, "queued"), ("run.started", ok, "running"), ("run.completed", ok, "completed"),
        ("run.created", bad, "queued"), ("run.started", bad, "running"), ("run.failed", bad, "failed"),
        ("run.created", stopped, "queued"), ("run.started", stopped, "running"),
        ("run.cancelled", stopped, "cancelled"), ("run.deleted", ok, "completed"),
    ]


# -- listing ------------------------------------------------------------------


@pytest.fixture
def history(client: TestClient, app: FastAPI, wait_for_run: Callable[..., dict[str, Any]]) -> dict[str, str]:
    """Three seeded sample runs plus one pinned, one annotated and one batch run."""
    assert client.post("/api/demo/seed").json()["seeded"] == 3
    pinned = client.post("/api/runs", json={"ticker": "HLX.DEMO"}).json()["id"]
    noted = client.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()["id"]
    batch = app.state.ctx.runs.create_run({"ticker": "NWR.DEMO"}, source="batch", batch_id="batch_abc")["id"]
    for run_id in (pinned, noted, batch):
        wait_for_run(client, run_id)
    client.patch(f"/api/runs/{pinned}", json={"pinned": True})
    client.patch(f"/api/runs/{noted}", json={"note": "Watch the 50% margin guidance_next quarter"})
    return {"pinned": pinned, "noted": noted, "batch": batch}


def test_list_orders_pinned_first_then_newest(client: TestClient, history: dict[str, str]) -> None:
    listing = client.get("/api/runs").json()
    assert listing["total"] == 6 and len(listing["items"]) == 6
    ids = [item["id"] for item in listing["items"]]
    assert ids[:3] == [history["pinned"], history["batch"], history["noted"]]
    seeded_dates = [item["created_at"] for item in listing["items"][3:]]
    assert seeded_dates == sorted(seeded_dates, reverse=True)
    assert "agents" not in listing["items"][0] and "sections" not in listing["items"][0]
    assert {"id", "ticker", "trade_date", "status", "source", "is_demo", "backdated", "rating", "rating_label",
            "error_code", "error", "params", "stats", "note", "pinned", "batch_id", "schedule_id", "created_at",
            "started_at", "finished_at"} == set(listing["items"][0])


@pytest.mark.parametrize(
    ("query", "total"),
    [
        ({"ticker": "hlx.demo"}, 2),
        ({"ticker": "NVDA"}, 0),
        ({"status": "completed"}, 6),
        ({"status": "failed"}, 0),
        ({"rating": "buy"}, 4),
        ({"rating": "HOLD"}, 1),
        ({"rating": "none"}, 1),
        ({"is_demo": "1"}, 6),
        ({"is_demo": "0"}, 0),
        ({"q": "hlx"}, 2),
        ({"q": "margin guidance"}, 1),
        ({"q": "50%"}, 1),
        ({"q": "guidance_next"}, 1),
        ({"q": "guidanceXnext"}, 0),
        ({"batch_id": "batch_abc"}, 1),
        ({"batch_id": "batch_none"}, 0),
        ({"ticker": "NWR.DEMO", "rating": "BUY", "q": "margin"}, 1),
        ({"ticker": "", "status": "", "q": ""}, 6),
    ],
)
def test_list_filters(client: TestClient, history: dict[str, str], query: dict[str, str], total: int) -> None:
    listing = client.get("/api/runs", params=query).json()
    assert listing["total"] == total and len(listing["items"]) == total


def test_list_pagination(client: TestClient, history: dict[str, str]) -> None:
    everything = [item["id"] for item in client.get("/api/runs").json()["items"]]
    pages = [client.get("/api/runs", params={"limit": 4, "offset": offset}).json() for offset in (0, 4, 8)]
    assert [page["total"] for page in pages] == [6, 6, 6]
    assert [len(page["items"]) for page in pages] == [4, 2, 0]
    assert [item["id"] for page in pages for item in page["items"]] == everything


@pytest.mark.parametrize(
    ("query", "field"),
    [
        ({"limit": "0"}, "limit"), ({"limit": "201"}, "limit"), ({"limit": "many"}, "limit"),
        ({"offset": "-1"}, "offset"), ({"status": "paused"}, "status"), ({"rating": "STRONG BUY"}, "rating"),
        ({"is_demo": "perhaps"}, "is_demo"), ({"ticker": "no spaces allowed"}, "ticker"),
    ],
)
def test_list_rejects_bad_filters(client: TestClient, query: dict[str, str], field: str) -> None:
    response = client.get("/api/runs", params=query)
    assert response.status_code == 400
    assert _error(response)["code"] == "validation_error" and _error(response)["field"] == field


# -- editing and deleting -----------------------------------------------------


def test_patch_changes_note_and_pin(client: TestClient, wait_for_run: Callable[..., dict[str, Any]]) -> None:
    run_id = client.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()["id"]
    wait_for_run(client, run_id)
    noted = client.patch(f"/api/runs/{run_id}", json={"note": "Re-check after earnings."})
    assert noted.status_code == 200
    assert noted.json()["note"] == "Re-check after earnings." and noted.json()["pinned"] is False
    assert "agents" in noted.json() and "sections" in noted.json()
    pinned = client.patch(f"/api/runs/{run_id}", json={"pinned": True, "note": None}).json()
    assert pinned["pinned"] is True and pinned["note"] == "Re-check after earnings."
    cleared = client.patch(f"/api/runs/{run_id}", json={"note": "", "pinned": False}).json()
    assert cleared["note"] == "" and cleared["pinned"] is False


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"status": "completed"}, "status"), ({"rating": "BUY", "note": "x"}, "rating"),
        ({"note": 5}, "note"), ({"note": "x" * 5001}, "note"), ({"pinned": "yes"}, "pinned"), ({}, None),
        ({"note": None}, None),
    ],
)
def test_patch_rejects_anything_else(
    client: TestClient, wait_for_run: Callable[..., dict[str, Any]], body: dict[str, Any], field: Any
) -> None:
    run_id = client.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()["id"]
    before = wait_for_run(client, run_id)
    response = client.patch(f"/api/runs/{run_id}", json=body)
    assert response.status_code == 400
    assert _error(response).get("field") == field
    after = client.get(f"/api/runs/{run_id}").json()
    assert (after["status"], after["rating"], after["note"], after["pinned"]) == (
        before["status"], before["rating"], before["note"], before["pinned"],
    )


def test_delete_removes_the_run_and_everything_stored_for_it(
    client: TestClient, app: FastAPI, wait_for_run: Callable[..., dict[str, Any]]
) -> None:
    run_id = client.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()["id"]
    wait_for_run(client, run_id)
    response = client.delete(f"/api/runs/{run_id}")
    assert response.status_code == 204 and response.content == b""
    assert client.get(f"/api/runs/{run_id}").status_code == 404
    assert client.delete(f"/api/runs/{run_id}").status_code == 404
    database = app.state.ctx.db
    for table in ("runs", "run_events", "run_sections", "run_agents"):
        assert database.scalar(f"SELECT COUNT(*) FROM {table}") == 0, table


def test_deleting_an_active_run_cancels_it_first(
    client: TestClient, app: FastAPI, fake_engine: FakeEnginePort, wait_until: Callable[..., None]
) -> None:
    stopped: list[bool] = []

    def tracked(port: FakeEnginePort, req: RunRequest, emit: Any, should_cancel: Any) -> RunResult:
        try:
            port.checkpoint(should_cancel)
        except RunCancelled:
            stopped.append(True)
            emit("message", {"kind": "agent", "agent": "Trader", "content": "a late event"})
            raise
        return RunResult(rating="BUY", sections={}, stats={})

    fake_engine.script = tracked
    fake_engine.gate.clear()
    run_id = client.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()["id"]
    wait_until(lambda: fake_engine.waiting == 1, "the engine to reach its checkpoint")
    assert client.delete(f"/api/runs/{run_id}").status_code == 204
    wait_until(lambda: stopped == [True] and fake_engine.waiting == 0, "the engine to stop")
    assert client.get(f"/api/runs/{run_id}").status_code == 404
    database = app.state.ctx.db
    assert database.scalar("SELECT COUNT(*) FROM runs") == 0
    assert database.scalar("SELECT COUNT(*) FROM run_events") == 0
    # The freed slot is usable again.
    fake_engine.gate.set()
    fake_engine.script = lambda port, req, emit, should_cancel: RunResult(rating="HOLD", sections={}, stats={})
    assert client.post("/api/runs", json={"ticker": "NWR.DEMO"}).status_code == 201


# -- estimate -----------------------------------------------------------------


def test_estimate_prices_a_run_without_needing_a_key(client: TestClient, fake_engine: FakeEnginePort) -> None:
    response = client.post("/api/runs/estimate", json={"ticker": "NVDA", "depth": "deep"})
    assert response.status_code == 200
    assert response.json() == {
        "est_cost_usd_low": 0.2, "est_cost_usd_high": 0.9, "basis": "typical token usage", "priced": True,
    }
    request, prices, history = fake_engine.estimates[-1]
    assert request.depth == 5 and request.demo is False
    assert prices[("openai", "gpt-quick")] == (1.0, 2.0)
    assert history == []
    assert client.get("/api/runs").json()["total"] == 0


def test_estimate_reports_unpriced_models_and_free_samples(client: TestClient) -> None:
    unpriced = client.post("/api/runs/estimate", json={"ticker": "NVDA", "provider": "anthropic"}).json()
    assert unpriced == {"est_cost_usd_low": None, "est_cost_usd_high": None, "basis": None, "priced": False}
    sample = client.post("/api/runs/estimate", json={"ticker": "NWR.DEMO"}).json()
    assert sample == {"est_cost_usd_low": 0.0, "est_cost_usd_high": 0.0, "basis": None, "priced": True}


def test_estimate_uses_the_history_of_runs_on_the_same_models(
    keyed_client: TestClient, fake_engine: FakeEnginePort, wait_for_run: Callable[..., dict[str, Any]]
) -> None:
    for body in ({"ticker": "NVDA"}, {"ticker": "AMD", "analysts": ["market"]}, {"ticker": "MSFT", "quick_model": "gpt-mini"}):
        wait_for_run(keyed_client, keyed_client.post("/api/runs", json=body).json()["id"])
    wait_for_run(keyed_client, keyed_client.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()["id"])
    estimate = keyed_client.post("/api/runs/estimate", json={"ticker": "NVDA"}).json()
    assert estimate["basis"] == "your last 2 runs with this model pair"
    history = fake_engine.estimates[-1][2]
    assert [(run["ticker"], run["analysts"]) for run in history] == [("AMD", ["market"]), ("NVDA", DEFAULT_ANALYSTS)]
    assert all(
        (run["provider"], run["quick_model"], run["deep_model"], run["depth"]) == ("openai", "gpt-quick", "gpt-deep", 1)
        and run["est_cost_usd"] == 0.0123 and run["tokens_in"] == 1200
        for run in history
    )


def test_estimate_validates_like_a_run(client: TestClient) -> None:
    response = client.post("/api/runs/estimate", json={"ticker": "NVDA", "depth": "bottomless"})
    assert response.status_code == 400 and _error(response)["field"] == "depth"
