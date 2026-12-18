"""The run event stream: replay from a cursor, live delivery, keep-alive and how it ends."""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import AsyncIterator, Callable
from typing import Any

import pytest
from conftest import FakeEnginePort, parse_sse
from fastapi import FastAPI
from fastapi.testclient import TestClient

from counterthesis.api import events as events_module
from counterthesis.api.events import (
    KEEPALIVE_COMMENT,
    parse_after,
    parse_last_event_id,
    stream_run_events,
)
from counterthesis.contracts import RunRequest, RunResult, ValidationError

STEP_SECONDS = 5.0


@pytest.fixture
def finished_run(client: TestClient, wait_for_run: Callable[..., dict[str, Any]]) -> dict[str, Any]:
    run_id = client.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()["id"]
    return wait_for_run(client, run_id)


@pytest.fixture
def held_run(client: TestClient, fake_engine: FakeEnginePort, wait_until: Callable[..., None]) -> str:
    """A run whose engine waits at its checkpoint, eight events in."""
    fake_engine.gate.clear()
    run_id = client.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()["id"]
    wait_until(lambda: fake_engine.waiting == 1, "the engine to reach its checkpoint")
    return run_id


async def _next(stream: AsyncIterator[str]) -> str:
    return await asyncio.wait_for(stream.__anext__(), STEP_SECONDS)


async def _take(stream: AsyncIterator[str], count: int) -> list[dict[str, Any]]:
    return parse_sse("".join([await _next(stream) for _ in range(count)]))


async def _ended(stream: AsyncIterator[str]) -> bool:
    try:
        await _next(stream)
    except StopAsyncIteration:
        return True
    return False


# -- replay over HTTP ---------------------------------------------------------


def test_a_finished_run_replays_from_the_start(client: TestClient, finished_run: dict[str, Any]) -> None:
    response = client.get(f"/api/runs/{finished_run['id']}/events")
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/event-stream; charset=utf-8"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-accel-buffering"] == "no"
    first_frame = response.text.split("\n\n")[0].split("\n")
    assert first_frame[0] == "id: 1" and first_frame[1] == "event: run.status"
    assert json.loads(first_frame[2][len("data: "):]) == {
        "seq": 1, "ts": finished_run["created_at"], "type": "run.status", "data": {"status": "queued", "error": None},
    }
    events = parse_sse(response.text)
    assert [event["seq"] for event in events] == list(range(1, finished_run["last_seq"] + 1))
    assert events[-1]["type"] == "done"


@pytest.mark.parametrize("after", [1, 7, 12])
def test_replay_starts_after_the_cursor(
    client: TestClient, finished_run: dict[str, Any], read_events: Callable[..., list[dict[str, Any]]], after: int
) -> None:
    events = read_events(client, finished_run["id"], after=after)
    assert [event["seq"] for event in events] == list(range(after + 1, finished_run["last_seq"] + 1))


def test_a_reconnecting_browser_resumes_from_last_event_id(client: TestClient, finished_run: dict[str, Any]) -> None:
    path = f"/api/runs/{finished_run['id']}/events"
    resumed = parse_sse(client.get(path, headers={"Last-Event-ID": "9"}).text)
    assert resumed[0]["seq"] == 10
    # The later of the two cursors wins, whichever way round they are.
    assert parse_sse(client.get(path, params={"after": 3}, headers={"Last-Event-ID": "11"}).text)[0]["seq"] == 12
    assert parse_sse(client.get(path, params={"after": 11}, headers={"Last-Event-ID": "3"}).text)[0]["seq"] == 12
    assert parse_sse(client.get(path, headers={"Last-Event-ID": "not-a-number"}).text)[0]["seq"] == 1


def test_nothing_left_to_send_is_204(client: TestClient, finished_run: dict[str, Any]) -> None:
    path = f"/api/runs/{finished_run['id']}/events"
    for after in (finished_run["last_seq"], finished_run["last_seq"] + 50):
        response = client.get(path, params={"after": after})
        assert response.status_code == 204 and response.content == b""
    assert client.get(path, headers={"Last-Event-ID": str(finished_run["last_seq"])}).status_code == 204
    assert client.get(path, params={"after": finished_run["last_seq"] - 1}).status_code == 200


@pytest.mark.parametrize("after", ["-1", "abc", "1.5", "１２"])
def test_a_bad_cursor_is_rejected(client: TestClient, finished_run: dict[str, Any], after: str) -> None:
    response = client.get(f"/api/runs/{finished_run['id']}/events", params={"after": after})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_error" and response.json()["error"]["field"] == "after"


def test_cursor_parsing() -> None:
    assert (parse_after(None), parse_after(""), parse_after("0"), parse_after("42")) == (0, 0, 0, 42)
    with pytest.raises(ValidationError):
        parse_after("+3")
    assert [parse_last_event_id(value) for value in (None, "", " 17 ", "x", "-4")] == [0, 0, 17, 0, 0]


def test_a_long_log_is_delivered_in_full(
    client: TestClient, fake_engine: FakeEnginePort, wait_for_run: Callable[..., dict[str, Any]],
    read_events: Callable[..., list[dict[str, Any]]],
) -> None:
    def chatty(port: FakeEnginePort, req: RunRequest, emit: Any, should_cancel: Any) -> RunResult:
        for number in range(450):
            emit("message", {"kind": "agent", "agent": "Trader", "content": f"note {number}"})
        return RunResult(rating="HOLD", sections={}, stats={})

    fake_engine.script = chatty
    run_id = client.post("/api/runs", json={"ticker": "NWR.DEMO"}).json()["id"]
    last_seq = wait_for_run(client, run_id)["last_seq"]
    assert last_seq > 2 * events_module.SSE_BATCH
    events = read_events(client, run_id)
    assert [event["seq"] for event in events] == list(range(1, last_seq + 1))
    assert [e["data"]["content"] for e in events if e["type"] == "message"] == [f"note {n}" for n in range(450)]


# -- live delivery ------------------------------------------------------------


def test_a_stream_follows_a_running_run_to_its_end(
    app: FastAPI, client: TestClient, fake_engine: FakeEnginePort, held_run: str
) -> None:
    runs = app.state.ctx.runs

    async def follow() -> None:
        stream = stream_run_events(runs, held_run, 0)
        replayed = await _take(stream, 8)
        assert [event["seq"] for event in replayed] == list(range(1, 9))
        assert replayed[-1]["type"] == "agent.status"

        waiting = asyncio.ensure_future(stream.__anext__())
        done, _ = await asyncio.wait({waiting}, timeout=0.1)
        assert not done, "nothing new has happened, so nothing may be delivered"
        assert runs.hub.subscriber_count(held_run) == 1

        fake_engine.gate.set()
        live = parse_sse(await asyncio.wait_for(waiting, STEP_SECONDS))
        assert live[0]["seq"] == 9 and live[0]["data"]["agent"] == "Portfolio Manager"
        rest: list[dict[str, Any]] = []
        async for frame in stream:
            rest.extend(parse_sse(frame))
        assert [event["seq"] for event in rest] == list(range(10, rest[-1]["seq"] + 1))
        assert [event["type"] for event in rest[-2:]] == ["run.status", "done"]
        assert rest[-1]["data"] == {"status": "completed"}
        assert rest[-1]["seq"] == runs.get(held_run)["last_seq"]
        assert runs.hub.subscriber_count() == 0

    asyncio.run(follow())


def test_a_stream_opened_over_http_while_the_run_works_gets_the_rest_live(
    app: FastAPI, client: TestClient, fake_engine: FakeEnginePort, held_run: str, wait_until: Callable[..., None]
) -> None:
    hub = app.state.ctx.runs.hub

    def release_once_someone_listens() -> None:
        wait_until(lambda: hub.subscriber_count(held_run) == 1, "the stream to subscribe")
        fake_engine.gate.set()

    releaser = threading.Thread(target=release_once_someone_listens)
    releaser.start()
    response = client.get(f"/api/runs/{held_run}/events", params={"after": 4})
    releaser.join(STEP_SECONDS)
    events = parse_sse(response.text)
    assert events[0]["seq"] == 5 and events[-1]["type"] == "done"
    assert [event["seq"] for event in events] == list(range(5, events[-1]["seq"] + 1))
    assert hub.subscriber_count() == 0


def test_every_follower_of_a_run_gets_every_event(app: FastAPI, fake_engine: FakeEnginePort, held_run: str) -> None:
    runs = app.state.ctx.runs

    async def read_all(after: int) -> list[int]:
        return [event["seq"] async for frame in stream_run_events(runs, held_run, after) for event in parse_sse(frame)]

    async def follow() -> list[list[int]]:
        readers = [asyncio.ensure_future(read_all(after)) for after in (0, 0, 6)]
        while runs.hub.subscriber_count(held_run) < 3:
            await asyncio.sleep(0.005)
        fake_engine.gate.set()
        return list(await asyncio.wait_for(asyncio.gather(*readers), STEP_SECONDS))

    first, second, late = asyncio.run(follow())
    last_seq = runs.get(held_run)["last_seq"]
    assert first == second == list(range(1, last_seq + 1))
    assert late == list(range(7, last_seq + 1))


def test_a_quiet_stream_sends_keep_alive_comments(
    app: FastAPI, held_run: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert events_module.SSE_KEEPALIVE_SECONDS == 15.0
    monkeypatch.setattr(events_module, "SSE_KEEPALIVE_SECONDS", 0.02)

    async def follow() -> None:
        stream = stream_run_events(app.state.ctx.runs, held_run, 8)
        assert await _next(stream) == KEEPALIVE_COMMENT == ": keep-alive\n\n"
        assert await _next(stream) == KEEPALIVE_COMMENT
        await stream.aclose()

    asyncio.run(follow())
    assert parse_sse(KEEPALIVE_COMMENT) == []


# -- how a stream ends --------------------------------------------------------


def test_a_stream_ends_when_its_run_is_deleted(app: FastAPI, held_run: str) -> None:
    runs = app.state.ctx.runs

    async def follow() -> None:
        stream = stream_run_events(runs, held_run, 0)
        await _take(stream, 8)
        await asyncio.get_running_loop().run_in_executor(None, runs.delete, held_run)
        assert await _ended(stream)
        assert runs.hub.subscriber_count() == 0

    asyncio.run(follow())


def test_a_stream_ends_when_the_run_is_cancelled(app: FastAPI, held_run: str) -> None:
    runs = app.state.ctx.runs

    async def follow() -> list[dict[str, Any]]:
        stream = stream_run_events(runs, held_run, 8)
        await asyncio.get_running_loop().run_in_executor(None, runs.cancel, held_run)
        return [event async for frame in stream for event in parse_sse(frame)]

    events = asyncio.run(follow())
    assert [event["type"] for event in events] == ["message", "run.status", "done"]
    assert events[-1]["data"] == {"status": "cancelled"}


def test_open_streams_end_when_the_server_shuts_down(app: FastAPI, held_run: str) -> None:
    runs = app.state.ctx.runs

    async def follow() -> None:
        stream = stream_run_events(runs, held_run, 8)
        waiting = asyncio.ensure_future(stream.__anext__())
        while runs.hub.subscriber_count(held_run) < 1:
            await asyncio.sleep(0.005)
        runs.hub.close()
        with pytest.raises(StopAsyncIteration):
            await asyncio.wait_for(waiting, STEP_SECONDS)
        assert runs.hub.subscriber_count() == 0

    asyncio.run(follow())


def test_a_client_that_goes_away_is_unsubscribed(app: FastAPI, held_run: str) -> None:
    runs = app.state.ctx.runs

    async def follow() -> None:
        closed = stream_run_events(runs, held_run, 0)
        await _take(closed, 3)
        assert runs.hub.subscriber_count(held_run) == 1
        await closed.aclose()
        assert runs.hub.subscriber_count(held_run) == 0

        cancelled = asyncio.ensure_future(_take(stream_run_events(runs, held_run, 8), 1))
        while runs.hub.subscriber_count(held_run) < 1:
            await asyncio.sleep(0.005)
        cancelled.cancel()
        with pytest.raises(asyncio.CancelledError):
            await cancelled
        assert runs.hub.subscriber_count(held_run) == 0

    asyncio.run(follow())


def test_a_follower_whose_loop_is_gone_does_not_disturb_the_run(
    app: FastAPI, client: TestClient, fake_engine: FakeEnginePort, held_run: str,
    wait_for_run: Callable[..., dict[str, Any]],
) -> None:
    hub = app.state.ctx.runs.hub

    async def subscribe_and_leave() -> None:
        hub.subscribe(held_run)

    asyncio.run(subscribe_and_leave())
    assert hub.subscriber_count(held_run) == 1
    fake_engine.gate.set()
    assert wait_for_run(client, held_run)["status"] == "completed"
    assert hub.subscriber_count(held_run) == 0
