"""Fixtures for the engine tests."""

from __future__ import annotations

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Iterator, List, Optional, Tuple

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


class PriceFeed:
    """Stands in for the engine's data router where a live run checks prices before it starts.

    Every symbol is priced unless ``answers`` says otherwise: the text the
    router would return or the exception it would raise, or a list of those
    for successive requests (the last one repeats).
    """

    PRICED = "# Stock data for the symbol\n# Total records: 1\n\nDate,Close\n2026-12-16,100.00\n"

    def __init__(self) -> None:
        self.answers: Dict[str, Any] = {}
        self.asked: List[str] = []

    def __call__(self, method: str, symbol: str, start: str, end: str) -> str:
        assert method == "get_stock_data"
        self.asked.append(symbol)
        answer = self.answers.get(symbol, self.PRICED)
        if isinstance(answer, list):
            answer = answer.pop(0) if len(answer) > 1 else answer[0]
        if isinstance(answer, BaseException):
            raise answer
        return answer


@pytest.fixture
def price_feed(monkeypatch) -> PriceFeed:
    from tradingagents.dataflows import router

    feed = PriceFeed()
    monkeypatch.setattr(router, "route_to_vendor", feed)
    return feed


class FakeProvider:
    """A local stand-in for an OpenAI-compatible endpoint.

    Answers every request, on the chat-completions or the responses API, with
    ``reply`` (or with an error of ``status``), reports 50 tokens in and 10
    out, and records what each request carried.
    """

    def __init__(self) -> None:
        self.status = 200
        self.reply = "ok"
        self.delay_s = 0.0
        self.requests: List[Dict[str, Any]] = []
        self.url = ""
        self._lock = threading.Lock()

    def record(self, entry: Dict[str, Any]) -> None:
        with self._lock:
            self.requests.append(entry)

    @property
    def keys(self) -> List[Optional[str]]:
        """The credential each request presented."""
        return [(entry["authorization"] or "").replace("Bearer ", "") or None for entry in self.requests]


@pytest.fixture
def fake_provider() -> Iterator[FakeProvider]:
    provider = FakeProvider()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:
            return

        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            authorization = self.headers.get("Authorization")
            provider.record({
                "path": self.path,
                "authorization": authorization,
                "model": body.get("model"),
                # What a model client would find in the process environment mid-request.
                "environment_keys": sorted(name for name in os.environ if name.endswith("_API_KEY")),
            })
            if provider.delay_s:
                time.sleep(provider.delay_s)
            payload: Dict[str, Any]
            if provider.status == 200 and self.path.endswith("/responses"):
                payload = {
                    "id": "resp_test", "object": "response", "created_at": 0, "status": "completed",
                    "model": body.get("model"), "parallel_tool_calls": True, "tool_choice": "auto", "tools": [],
                    "output": [{
                        "type": "message", "id": "msg_test", "status": "completed", "role": "assistant",
                        "content": [{"type": "output_text", "text": provider.reply, "annotations": []}],
                    }],
                    "usage": {"input_tokens": 50, "output_tokens": 10, "total_tokens": 60,
                              "input_tokens_details": {"cached_tokens": 0},
                              "output_tokens_details": {"reasoning_tokens": 0}},
                }
            elif provider.status == 200:
                payload = {
                    "id": "chatcmpl-test", "object": "chat.completion", "created": 0, "model": body.get("model"),
                    "choices": [{"index": 0, "finish_reason": "stop",
                                 "message": {"role": "assistant", "content": provider.reply}}],
                    "usage": {"prompt_tokens": 50, "completion_tokens": 10, "total_tokens": 60},
                }
            else:
                # Real providers sometimes repeat the key they were sent.
                payload = {"error": {"message": f"Request with {authorization} failed for {body.get('model')}",
                                     "type": "test_error", "code": "test"}}
            data = json.dumps(payload).encode()
            self.send_response(provider.status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
    thread.start()
    provider.url = f"http://127.0.0.1:{server.server_port}/v1"
    try:
        yield provider
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
