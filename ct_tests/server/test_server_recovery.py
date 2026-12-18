"""Runs a previous process left unfinished, and what a shutdown does to active runs."""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from counterthesis.contracts import RunRequest, RunResult
from counterthesis.db import Database
from counterthesis.errors import ApiError
from counterthesis.run_store import RunStore
from counterthesis.runs import INTERRUPTED_CODE

from conftest import BASE_URL, MARKET_REPORT, FakeEnginePort

REQUEST = RunRequest(
    ticker="NVDA", trade_date="2026-12-01", analysts=("market", "news"), depth=1,
    provider="openai", quick_model="gpt-quick", deep_model="gpt-deep",
)


def _leave_behind(data_dir: Path) -> None:
    """Write what a killed server leaves: one waiting run, one half-done run, one finished run."""
    data_dir.mkdir(parents=True)
    database = Database(data_dir / "counterthesis.db")
    database.initialize()
    store = RunStore(database)
    for run_id in ("run_waiting", "run_halfway", "run_finished"):
        store.insert_queued(
            run_id, REQUEST, source="manual", backdated=False, batch_id=None, schedule_id=None,
            created_at="2026-12-01T10:00:00Z",
        )
    for run_id in ("run_halfway", "run_finished"):
        assert store.mark_running(run_id)
        store.append_event(run_id, "agent.status", {"agent": "Market Analyst", "team": "Analyst Team", "status": "in_progress"})
        store.append_event(run_id, "section", {"key": "market_report", "content": MARKET_REPORT})
        store.append_event(run_id, "decision", {"rating": "BUY"})
    assert store.finish("run_finished", "completed")
    database.close()


def test_runs_left_unfinished_by_a_restart_are_marked_failed(
    data_dir: Path,
    make_app: Callable[..., FastAPI],
    fake_engine: FakeEnginePort,
    read_events: Callable[..., List[Dict[str, Any]]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    _leave_behind(data_dir)
    with caplog.at_level(logging.WARNING, logger="counterthesis.runs"):
        with TestClient(make_app(), base_url=BASE_URL) as client:
            runs = {run_id: client.get(f"/api/runs/{run_id}").json() for run_id in ("run_waiting", "run_halfway", "run_finished")}
            for run_id in ("run_waiting", "run_halfway"):
                run = runs[run_id]
                assert (run["status"], run["error_code"]) == ("failed", INTERRUPTED_CODE)
                assert "server stopped" in run["error"] and run["finished_at"] and run["rating"] is None
                events = read_events(client, run_id)
                assert [event["seq"] for event in events] == list(range(1, len(events) + 1))
                assert events[-2]["data"] == {"status": "failed", "error": run["error"]}
                assert events[-1]["type"] == "done" and events[-1]["data"] == {"status": "failed"}
            # What the half-done run had already written is kept.
            assert [section["content"] for section in runs["run_halfway"]["sections"]] == [MARKET_REPORT]
            assert runs["run_waiting"]["started_at"] is None and runs["run_halfway"]["started_at"]
            assert (runs["run_finished"]["status"], runs["run_finished"]["rating"]) == ("completed", "BUY")
            assert client.get("/api/runs", params={"status": "failed"}).json()["total"] == 2
    assert fake_engine.requests == []
    assert "run_waiting" in caplog.text and "run_halfway" in caplog.text and "run_finished" not in caplog.text


def test_recovery_runs_once(data_dir: Path, make_app: Callable[..., FastAPI]) -> None:
    _leave_behind(data_dir)
    with TestClient(make_app(), base_url=BASE_URL) as client:
        first = client.get("/api/runs/run_halfway").json()
    with TestClient(make_app(), base_url=BASE_URL) as client:
        again = client.get("/api/runs/run_halfway").json()
    assert again["last_seq"] == first["last_seq"] and again["finished_at"] == first["finished_at"]


def test_shutdown_stops_active_runs_and_records_them_as_interrupted(
    make_app: Callable[..., FastAPI], fake_engine: FakeEnginePort, wait_until: Callable[..., None]
) -> None:
    heard: List[str] = []
    fake_engine.gate.clear()
    app = make_app(max_concurrent_runs=1)
    app.state.ctx.runs.add_listener(lambda event, run: heard.append(f"{event} {run['error_code']}"))
    with TestClient(app, base_url=BASE_URL) as client:
        working = client.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()["id"]
        waiting = client.post("/api/runs", json={"ticker": "HLX.DEMO"}).json()["id"]
        wait_until(lambda: fake_engine.waiting == 1, "the first run to be working")
    # Leaving the block ran the shutdown: the engine was asked to stop and did.
    assert fake_engine.waiting == 0
    assert not [thread for thread in threading.enumerate() if thread.name.startswith("ct-run_")]
    assert heard[-2:] == ["run.failed interrupted", "run.failed interrupted"]
    with pytest.raises(ApiError) as refused:
        app.state.ctx.runs.create_run({"ticker": "NWR.DEMO"})
    assert (refused.value.status, refused.value.code) == (503, "unavailable")

    fake_engine.gate.set()
    with TestClient(make_app(), base_url=BASE_URL) as client:
        for run_id in (working, waiting):
            run = client.get(f"/api/runs/{run_id}").json()
            assert (run["status"], run["error_code"]) == ("failed", INTERRUPTED_CODE)
        assert client.get(f"/api/runs/{working}").json()["sections"][0]["content"] == MARKET_REPORT
        assert client.post("/api/runs", json={"ticker": "NWR.DEMO"}).status_code == 201
    assert len(fake_engine.requests) == 2


def test_a_cancel_requested_before_shutdown_still_ends_as_cancelled(
    make_app: Callable[..., FastAPI], fake_engine: FakeEnginePort, wait_until: Callable[..., None]
) -> None:
    release = threading.Event()

    def slow_to_stop(port: FakeEnginePort, req: RunRequest, emit: Any, should_cancel: Any) -> RunResult:
        port.checkpoint(lambda: should_cancel() and release.is_set())
        return RunResult(rating="BUY", sections={}, stats={})

    fake_engine.script = slow_to_stop
    fake_engine.gate.clear()
    with TestClient(make_app(), base_url=BASE_URL) as client:
        run_id = client.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()["id"]
        wait_until(lambda: fake_engine.waiting == 1, "the run to be working")
        assert client.post(f"/api/runs/{run_id}/cancel").json()["status"] == "running"
        release.set()
    with TestClient(make_app(), base_url=BASE_URL) as client:
        run = client.get(f"/api/runs/{run_id}").json()
        assert (run["status"], run["error_code"]) == ("cancelled", None)


def test_an_engine_that_will_not_stop_is_left_behind_and_writes_nothing_more(
    app: FastAPI, client: TestClient, fake_engine: FakeEnginePort, wait_until: Callable[..., None],
    caplog: pytest.LogCaptureFixture,
) -> None:
    release = threading.Event()
    finished = threading.Event()

    def deaf(port: FakeEnginePort, req: RunRequest, emit: Any, should_cancel: Any) -> RunResult:
        emit("section", {"key": "market_report", "content": MARKET_REPORT})
        port.waiting += 1
        release.wait(10)
        emit("section", {"key": "final_decision", "content": "Written after the server gave up."})
        finished.set()
        return RunResult(rating="BUY", sections={"final_decision": "Too late."}, stats={})

    fake_engine.script = deaf
    run_id = client.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()["id"]
    wait_until(lambda: fake_engine.waiting == 1, "the run to be working")
    with caplog.at_level(logging.WARNING, logger="counterthesis.runs"):
        app.state.ctx.runs.shutdown(timeout=0.05)
    assert "did not stop" in caplog.text
    run = app.state.ctx.runs.get(run_id)
    assert (run["status"], run["error_code"]) == ("failed", INTERRUPTED_CODE)
    last_seq = run["last_seq"]

    release.set()
    assert finished.wait(10)
    wait_until(lambda: not [t for t in threading.enumerate() if t.name == f"ct-{run_id}"], "the worker to end")
    after = app.state.ctx.runs.get(run_id)
    assert (after["status"], after["rating"], after["last_seq"]) == ("failed", None, last_seq)
    assert [section["key"] for section in after["sections"]] == ["market_report"]
