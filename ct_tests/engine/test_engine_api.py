"""The public surface of ``counterthesis.engine`` and the conditions it runs under."""

from __future__ import annotations

import inspect
import json
import os
import socket
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from counterthesis import engine
from counterthesis.contracts import EngineContext, RunRequest
from counterthesis.engine import probe, testing

REPO = Path(__file__).resolve().parents[2]
KEY = "sk-test-argument-0123456789abcdef"
PUBLIC = {
    "get_engine": "(req, ctx)",
    "engine_info": "()",
    "list_providers": "()",
    "builtin_prices": "(today=None)",
    "estimate_run_cost": "(req, prices, history=None)",
    "test_provider": "(provider, model, api_key, backend_url=None, timeout=20.0)",
    "asset_type_of": "(ticker)",
    "analysts_for": "(ticker, requested)",
    "benchmark_for": "(ticker)",
    "demo_tickers": "()",
    "demo_prices": "(ticker, start, end)",
    "demo_history": "(today)",
}


def run_python(code: str) -> subprocess.CompletedProcess:
    """Run ``code`` in a fresh interpreter, as the server would import the package."""
    env = {name: value for name, value in os.environ.items() if not name.startswith("CT_")}
    env["PYTHONPATH"] = str(REPO)
    return subprocess.run([sys.executable, "-c", code], cwd=REPO, env=env, capture_output=True, text=True, timeout=120)


# -- surface -------------------------------------------------------------------


def test_the_package_exports_exactly_the_agreed_functions():
    assert sorted(engine.__all__) == sorted(PUBLIC)
    for name, parameters in PUBLIC.items():
        function = getattr(engine, name)
        assert callable(function)
        shown = ", ".join(
            parameter.name if parameter.default is inspect.Parameter.empty else f"{parameter.name}={parameter.default!r}"
            for parameter in inspect.signature(function).parameters.values()
        )
        assert f"({shown})" == parameters, name


def test_sample_requests_get_the_sample_engine_and_the_rest_the_live_one(ctx):
    from counterthesis.engine.demo import DemoEngine
    from counterthesis.engine.live import LiveEngine

    def chosen(**fields):
        return engine.get_engine(RunRequest(trade_date="2026-12-17", **fields), ctx)

    assert isinstance(chosen(ticker="NWR.DEMO"), DemoEngine)
    assert isinstance(chosen(ticker="orb.demo"), DemoEngine)
    assert isinstance(chosen(ticker="NVDA", demo=True), DemoEngine)
    assert isinstance(chosen(ticker="NVDA"), LiveEngine)
    assert chosen(ticker="NWR.DEMO").name == "Sample replay"
    assert chosen(ticker="NVDA").name == "TradingAgents"


def test_importing_the_package_loads_none_of_the_model_stack():
    code = """
import json, sys, time
from datetime import date
started = time.perf_counter()
from counterthesis import engine
from counterthesis.contracts import EngineContext, RunRequest
imported = time.perf_counter() - started
request = RunRequest(ticker="NWR.DEMO", trade_date="2026-12-17")
events = []
result = engine.get_engine(request, EngineContext(data_dir="unused", demo_speed=0)).run(
    request, lambda kind, data: events.append(kind), lambda: False)
engine.demo_tickers(); engine.demo_prices("NWR.DEMO", date(2026, 1, 1), date(2026, 12, 18))
history = engine.demo_history(date(2026, 12, 18))
engine.estimate_run_cost(request, {}); engine.builtin_prices()
heavy = ("langchain", "langgraph", "tradingagents", "pandas", "numpy", "yfinance", "openai", "anthropic", "cli")
loaded = sorted(name for name in sys.modules if name.split(".")[0].startswith(heavy))
print(json.dumps({"loaded": loaded, "imported": imported, "rating": result.rating,
                  "sections": len(result.sections), "history": len(history), "events": len(events)}))
"""
    finished = run_python(code)
    assert finished.returncode == 0, finished.stderr
    report = json.loads(finished.stdout.strip().splitlines()[-1])
    assert report["loaded"] == []
    assert report["imported"] < 2.0
    assert (report["sections"], report["history"]) == (12, 24)
    assert report["rating"] in ("BUY", "OVERWEIGHT", "HOLD") and report["events"] > 100


def test_sample_mode_works_when_the_model_stack_cannot_be_imported():
    code = """
import importlib.abc, json, sys
from datetime import date

class Blocked(importlib.abc.MetaPathFinder):
    names = ("langchain", "langgraph", "tradingagents", "pandas", "numpy", "yfinance", "openai", "anthropic", "cli")
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0].startswith(self.names):
            raise ImportError(name + " is not installed in this test")

sys.meta_path.insert(0, Blocked())
from counterthesis import engine
from counterthesis.contracts import EngineContext, EngineError, RunRequest

context = EngineContext(data_dir="unused", demo_speed=0)
request = RunRequest(ticker="HLX.DEMO", trade_date="2026-12-17")
result = engine.get_engine(request, context).run(request, lambda kind, data: None, lambda: False)
live = RunRequest(ticker="NVDA", trade_date="2026-12-17", provider="openai", quick_model="a", deep_model="b")
try:
    engine.get_engine(live, context).run(live, lambda kind, data: None, lambda: False)
    live_outcome = "ran"
except EngineError as error:
    live_outcome = error.code
print(json.dumps({
    "rating": result.rating, "sections": len(result.sections), "info": engine.engine_info(),
    "providers": engine.list_providers(), "asset": engine.asset_type_of("BTC-USD"),
    "analysts": engine.analysts_for("NVDA", ("news", "market")), "benchmark": engine.benchmark_for("NVDA"),
    "sample_benchmark": engine.benchmark_for("HLX.DEMO"), "tickers": len(engine.demo_tickers()),
    "history": len(engine.demo_history(date(2026, 12, 18))), "prices": len(engine.builtin_prices()),
    "check": engine.test_provider("openai", "some-model", "sk-not-used-0000000000")["ok"],
    "live": live_outcome,
}))
"""
    finished = run_python(code)
    assert finished.returncode == 0, finished.stderr
    report = json.loads(finished.stdout.strip().splitlines()[-1])
    assert report["sections"] == 12 and report["rating"] in ("SELL", "UNDERWEIGHT", "HOLD")
    assert report["info"] == {"name": "TradingAgents", "version": None, "license": "Apache-2.0"}
    assert report["providers"] == [] and report["asset"] == "stock"
    assert report["analysts"] == ["market", "news"]
    assert (report["benchmark"], report["sample_benchmark"]) == ("SPY", "MKT.DEMO")
    assert (report["tickers"], report["history"]) == (3, 24) and report["prices"] > 10
    assert report["check"] is False
    assert report["live"] == "engine_failure"


# -- the provider check ----------------------------------------------------------


def test_the_check_succeeds_against_a_working_endpoint(fake_provider):
    outcome = engine.test_provider("openai_compatible", "local-model", KEY, fake_provider.url, 5.0)

    assert outcome == {"ok": True, "latency_ms": outcome["latency_ms"], "error": None}
    assert isinstance(outcome["latency_ms"], int) and outcome["latency_ms"] >= 0
    assert fake_provider.keys == [KEY]
    assert fake_provider.requests[0]["model"] == "local-model"
    assert fake_provider.requests[0]["environment_keys"] == []


@pytest.mark.parametrize(
    ("status", "fragment"),
    [
        (401, "rejected the API key (HTTP 401)"),
        (403, "rejected the API key (HTTP 403)"),
        (404, 'does not offer the model "local-model" to this key (HTTP 404)'),
        (429, "is rate limiting this key or its quota is used up (HTTP 429)"),
        (500, "could not be reached or did not answer in time (HTTP 500)"),
        (400, "The test call to OpenAI-compatible endpoint"),
    ],
)
def test_the_check_explains_a_failure_without_repeating_the_key(fake_provider, status, fragment):
    fake_provider.status = status
    outcome = engine.test_provider("openai_compatible", "local-model", KEY, fake_provider.url, 5.0)

    assert outcome["ok"] is False and isinstance(outcome["latency_ms"], int)
    assert fragment in outcome["error"]
    # The endpoint repeats the key in its error text; the check must not.
    assert KEY not in json.dumps(outcome)
    assert len(fake_provider.requests) == 1, "one call, no retries"


def test_the_check_reports_an_endpoint_that_is_down_or_slow(fake_provider):
    with socket.socket() as placeholder:
        placeholder.bind(("127.0.0.1", 0))
        closed_port = placeholder.getsockname()[1]
    refused = engine.test_provider("openai_compatible", "local-model", KEY, f"http://127.0.0.1:{closed_port}/v1", 5.0)
    assert refused["ok"] is False and "could not be reached or did not answer in time" in refused["error"]

    fake_provider.delay_s = 1.5
    slow = engine.test_provider("openai_compatible", "local-model", KEY, fake_provider.url, 0.3)
    assert slow["ok"] is False and "could not be reached or did not answer in time" in slow["error"]
    assert slow["latency_ms"] < 1400


def test_the_check_stops_waiting_for_a_call_that_never_returns(monkeypatch):
    release = threading.Event()

    class Stuck:
        def invoke(self, prompt):
            release.wait(30)

    monkeypatch.setattr(probe, "_client", lambda *args: Stuck())
    monkeypatch.setattr(probe, "_MIN_WAIT_S", 0.05)
    monkeypatch.setattr(probe, "_GRACE_S", 0.05)
    try:
        outcome = engine.test_provider("anthropic", "some-model", KEY, None, 0.05)
    finally:
        release.set()
    assert outcome["ok"] is False
    assert outcome["error"] == "Anthropic did not answer within 1 seconds. Check the connection and the endpoint address."


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (("openai", "gpt-x", None), "No API key is saved for OpenAI. Add one in Settings, then run again."),
        (("openai", "gpt-x", ""), "No API key is saved for OpenAI. Add one in Settings, then run again."),
        (("openai", "", KEY), "Enter the name of the model to test."),
        (("openai", None, KEY), "Enter the name of the model to test."),
        (("nope", "m", KEY), 'The model provider "nope" is not available. Choose a provider from the list in the run form.'),
        (("chatgpt", "m", KEY), 'The model provider "chatgpt" is not available. Choose a provider from the list in the run form.'),
        ((None, "m", KEY), 'The model provider "" is not available. Choose a provider from the list in the run form.'),
        (("openai_compatible", "m", None), "OpenAI-compatible endpoint (vLLM, LM Studio, llama.cpp) needs the address of your "
                                           "endpoint (for example http://localhost:8000/v1). Enter it as the endpoint URL and run again."),
    ],
)
def test_the_check_refuses_what_cannot_be_tested_and_never_raises(arguments, message):
    outcome = engine.test_provider(*arguments)
    assert (outcome["ok"], outcome["error"]) == (False, message)
    assert set(outcome) == {"ok", "latency_ms", "error"} and 0 <= outcome["latency_ms"] < 2000


@pytest.mark.parametrize("failure", [RuntimeError(f"boom with {KEY}"), SystemExit(3), KeyboardInterrupt()])
def test_whatever_the_client_raises_is_reported_not_raised(monkeypatch, failure):
    def broken(*args):
        raise failure

    monkeypatch.setattr(probe, "_client", broken)
    for timeout in (5.0, None, "soon", float("nan"), -1):
        outcome = engine.test_provider("openai", "gpt-x", KEY, None, timeout)
        assert outcome["ok"] is False and outcome["error"].startswith("The test call to OpenAI failed (")
        assert KEY not in outcome["error"]


@pytest.mark.filterwarnings("ignore:Model .* is not in the known model list")
def test_the_check_uses_the_key_it_is_given_never_the_shells(fake_provider, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-from-the-shell-000000000000")
    monkeypatch.setenv("OPENAI_COMPATIBLE_API_KEY", "shell-compatible-key")

    missing = engine.test_provider("openai", "gpt-x", None, fake_provider.url, 5.0)
    assert missing["ok"] is False and "No API key is saved for OpenAI" in missing["error"]
    assert fake_provider.requests == []

    assert engine.test_provider("openai", "gpt-x", KEY, fake_provider.url, 5.0)["ok"] is True
    # A provider whose key is optional sends a placeholder, not what the shell holds.
    assert engine.test_provider("openai_compatible", "local-model", None, fake_provider.url, 5.0)["ok"] is True
    assert fake_provider.keys[0] == KEY
    assert fake_provider.keys[1] not in (None, KEY, "shell-compatible-key", "sk-from-the-shell-000000000000")
    # The shell's own variables are as they were.
    assert os.environ["OPENAI_API_KEY"] == "sk-from-the-shell-000000000000"
    assert os.environ["OPENAI_COMPATIBLE_API_KEY"] == "shell-compatible-key"


@pytest.mark.filterwarnings("ignore:Model .* is not in the known model list")
@pytest.mark.parametrize("provider", ["anthropic", "google", "xai", "deepseek", "openrouter", "ollama", "mistral", "groq"])
def test_every_main_provider_builds_a_client_and_fails_cleanly_offline(provider):
    with socket.socket() as placeholder:
        placeholder.bind(("127.0.0.1", 0))
        closed_port = placeholder.getsockname()[1]

    outcome = engine.test_provider(provider, "some-model", KEY, f"http://127.0.0.1:{closed_port}/v1", 3.0)

    assert outcome["ok"] is False
    assert "could not be reached or did not answer in time" in outcome["error"], outcome
    assert KEY not in outcome["error"]


# -- the developer switch ---------------------------------------------------------


def test_the_fake_model_switch_serves_checks_and_runs_without_a_key(tmp_path, events, live_request, monkeypatch):
    monkeypatch.setenv("CT_FAKE_LLM", "1")
    assert testing.fake_llm_enabled()

    checked = engine.test_provider("openai", "gpt-x", None)
    assert (checked["ok"], checked["error"]) == (True, None)
    assert engine.test_provider("openai", "", None)["ok"] is False

    ctx = EngineContext(data_dir=str(tmp_path))
    result = engine.get_engine(live_request, ctx).run(live_request, events, lambda: False)
    assert result.rating == "OVERWEIGHT" and len(result.sections) == 12
    assert testing.MARKER in result.sections["market_report"]
    assert events.types[-1] == "stats"


@pytest.mark.parametrize(("value", "enabled"), [("1", True), ("0", False), ("true", False), ("", False)])
def test_only_the_exact_switch_value_turns_the_fake_model_on(monkeypatch, value, enabled):
    monkeypatch.setenv("CT_FAKE_LLM", value)
    assert testing.fake_llm_enabled() is enabled


@pytest.mark.parametrize(("value", "delay"), [("0.25", 0.25), ("2", 2.0), ("-1", 0.0), ("slow", 0.0), ("", 0.0)])
def test_the_fake_model_delay_is_read_from_the_environment(monkeypatch, value, delay):
    monkeypatch.setenv("CT_FAKE_LLM_DELAY", value)
    assert testing.ScriptedHarness().script.call_delay_s == delay


def test_without_the_switch_a_scripted_harness_has_no_delay():
    assert not testing.fake_llm_enabled()
    assert testing.ScriptedHarness().script == testing.Script()


# -- isolation of these tests ------------------------------------------------------


def test_no_test_sees_a_provider_key():
    assert [name for name in os.environ if name.endswith("_API_KEY")] == []
    assert [name for name in os.environ if name.startswith("CT_")] == []


def test_a_proxy_on_this_machine_is_not_a_way_out(monkeypatch):
    accepted = []
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(0.2)
        proxy = f"http://127.0.0.1:{listener.getsockname()[1]}"
        for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
            monkeypatch.setenv(name, proxy)
        for name in ("NO_PROXY", "no_proxy"):
            monkeypatch.delenv(name, raising=False)

        opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        with pytest.raises(urllib.error.URLError) as caught:
            opener.open("http://example.com/", timeout=5)
        try:
            accepted.append(listener.accept())
        except OSError:
            pass

    assert "test tried to reach the network" in str(caught.value)
    assert accepted == []
