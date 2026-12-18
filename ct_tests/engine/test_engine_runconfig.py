"""The engine configuration, credentials and environment of one live run."""

from __future__ import annotations

import os
import threading
from dataclasses import replace
from pathlib import Path

import pytest

from counterthesis.contracts import MAX_DEPTH, EngineContext, EngineError, RunRequest
from counterthesis.engine import runconfig
from counterthesis.engine.envscope import env_overlay

NAME = "CT_ENGINE_TEST_VARIABLE"


def request(**changes) -> RunRequest:
    base = RunRequest(ticker="NVDA", trade_date="2026-12-17", provider="openai",
                      quick_model="quick-m", deep_model="deep-m")
    return replace(base, **changes)


def provider(provider_id: str) -> dict:
    return runconfig.validate_request(request(provider=provider_id, backend_url="http://localhost:8000/v1"))


# -- limits ------------------------------------------------------------------


def test_the_step_limit_leaves_room_for_the_deepest_run():
    main_graph = 5 * MAX_DEPTH + 4                      # five steps per debate round, plus four
    analyst_graph = 2 * runconfig.MAX_TOOL_ROUNDS + 2   # two per tool round, a first turn and a wrap-up
    assert (main_graph, analyst_graph) == (29, 42)
    assert max(main_graph, analyst_graph) < runconfig.RECURSION_LIMIT


# -- validation --------------------------------------------------------------


def test_a_good_request_returns_its_provider_entry():
    entry = runconfig.validate_request(request())
    assert entry["id"] == "openai" and entry["key_env"] == "OPENAI_API_KEY"


@pytest.mark.parametrize(
    ("changes", "fragment"),
    [
        ({"provider": "chatgpt"}, 'The model provider "chatgpt" is not available'),
        ({"provider": "bedrock"}, "is not available"),
        ({"provider": "nope"}, "is not available"),
        ({"quick_model": ""}, "Choose both a quick model and a deep model"),
        ({"deep_model": "   "}, "Choose both a quick model and a deep model"),
        ({"depth": 0}, "Depth must be between 1 and 5."),
        ({"depth": 6}, "Depth must be between 1 and 5."),
        ({"provider": "openai_compatible"}, "needs the address of your endpoint"),
        ({"provider": "azure"}, "needs the address of your endpoint"),
        ({"provider": "azure", "backend_url": "https://x.openai.azure.com"}, "OPENAI_API_VERSION"),
        ({"options": {"openai_reasoning_effort": "extreme"}}, "Reasoning effort must be one of: low, medium, high."),
        ({"provider": "google", "options": {"google_thinking_level": "low"}}, "Thinking must be one of"),
        ({"trade_date": "17/12/2026"}, "The analysis date must be a date in the form YYYY-MM-DD."),
        ({"trade_date": "2026-12-32"}, "YYYY-MM-DD"),
        ({"trade_date": "2026-12-7"}, "YYYY-MM-DD"),
        ({"trade_date": "20261217"}, "YYYY-MM-DD"),
        ({"trade_date": "2026-W51-4"}, "YYYY-MM-DD"),
        ({"trade_date": ""}, "YYYY-MM-DD"),
        ({"trade_date": None}, "YYYY-MM-DD"),
    ],
)
def test_requests_the_engine_cannot_run_are_refused_with_a_reason(changes, fragment):
    with pytest.raises(EngineError) as caught:
        runconfig.validate_request(request(**changes))
    assert caught.value.code == "invalid_request"
    assert fragment in caught.value.message


def test_the_analysis_date_is_read_strictly():
    from datetime import date

    assert runconfig.trade_day(request(trade_date="2024-02-29")) == date(2024, 2, 29)


def test_a_live_request_is_refused_when_the_engine_cannot_be_loaded(monkeypatch):
    monkeypatch.setattr(runconfig, "list_providers", lambda: [])
    with pytest.raises(EngineError) as caught:
        runconfig.validate_request(request())
    assert caught.value.code == "engine_failure"
    assert "could not be loaded on this server" in caught.value.message
    assert "Sample analyses still work" in caught.value.message


def test_azure_runs_once_its_endpoint_and_version_are_known(monkeypatch):
    monkeypatch.setenv("OPENAI_API_VERSION", "2025-03-01-preview")
    assert runconfig.validate_request(request(provider="azure", backend_url="https://x.openai.azure.com"))["id"] == "azure"
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://x.openai.azure.com")
    assert runconfig.validate_request(request(provider="azure"))["id"] == "azure"


def test_options_of_another_provider_and_empty_options_are_ignored():
    runconfig.validate_request(request(options={"anthropic_effort": "extreme", "max_cost_usd": 2}))
    runconfig.validate_request(request(options={"openai_reasoning_effort": ""}))
    runconfig.validate_request(request(options={"openai_reasoning_effort": "high"}))


# -- configuration -----------------------------------------------------------


def test_the_config_carries_the_runs_choices(tmp_path):
    ctx = EngineContext(data_dir=str(tmp_path), data_vendors={"news_data": "alpha_vantage", "core_stock_apis": ""})
    req = request(depth=3, output_language="German", backend_url="http://localhost:9/v1",
                  options={"openai_reasoning_effort": "high", "anthropic_effort": "low"})
    config = runconfig.build_config(req, ctx)

    assert config["llm_provider"] == "openai"
    assert (config["quick_think_llm"], config["deep_think_llm"]) == ("quick-m", "deep-m")
    assert config["backend_url"] == "http://localhost:9/v1"
    assert config["max_debate_rounds"] == config["max_risk_discuss_rounds"] == 3
    assert config["max_tool_rounds"] == runconfig.MAX_TOOL_ROUNDS
    assert config["max_recur_limit"] == runconfig.RECURSION_LIMIT
    assert config["output_language"] == "German"
    assert config["openai_reasoning_effort"] == "high"
    assert config.get("anthropic_effort") != "low"
    assert config["checkpoint_enabled"] is False
    assert config["holding_period_days"] == 5
    assert config["tool_vendors"] == {}
    for tier_override in ("quick_think_provider", "deep_think_provider",
                          "quick_think_backend_url", "deep_think_backend_url"):
        assert config[tier_override] is None


def test_everything_the_engine_writes_stays_under_the_data_directory(tmp_path):
    ctx = EngineContext(data_dir=str(tmp_path))
    config = runconfig.build_config(request(), ctx)
    root = tmp_path / "engine"

    assert runconfig.engine_dir(ctx) == root
    assert Path(config["results_dir"]) == root / "results"
    assert Path(config["data_cache_dir"]) == root / "cache"
    assert Path(config["memory_log_path"]) == root / "memory" / "trading_memory.md"
    assert runconfig.memory_log_path(ctx) == root / "memory" / "trading_memory.md"


def test_the_memory_log_has_no_path_when_memory_is_off(tmp_path):
    config = runconfig.build_config(request(), EngineContext(data_dir=str(tmp_path), memory_enabled=False))
    assert config["memory_log_path"] is None


def test_vendor_choices_are_merged_over_the_engines_defaults(tmp_path):
    from tradingagents.default_config import DEFAULT_CONFIG

    ctx = EngineContext(data_dir=str(tmp_path), data_vendors={"news_data": "alpha_vantage", "core_stock_apis": ""})
    vendors = runconfig.build_config(request(), ctx)["data_vendors"]

    assert vendors["news_data"] == "alpha_vantage"
    assert vendors["core_stock_apis"] == DEFAULT_CONFIG["data_vendors"]["core_stock_apis"]
    assert set(vendors) >= set(DEFAULT_CONFIG["data_vendors"])


def test_building_a_config_leaves_the_engines_defaults_alone(tmp_path):
    from tradingagents.default_config import DEFAULT_CONFIG

    before = repr(DEFAULT_CONFIG)
    config = runconfig.build_config(request(depth=4), EngineContext(data_dir=str(tmp_path), data_vendors={"news_data": "x"}))
    config["data_vendors"]["news_data"] = "changed"
    assert repr(DEFAULT_CONFIG) == before


def test_blank_language_and_endpoint_fall_back(tmp_path):
    config = runconfig.build_config(request(output_language="", backend_url=""), EngineContext(data_dir=str(tmp_path)))
    assert config["output_language"] == "English"
    assert config["backend_url"] is None


# -- credentials -------------------------------------------------------------


def test_the_provider_key_comes_from_the_context_only(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-from-the-shell")
    entry = provider("openai")

    with_key = EngineContext(data_dir=str(tmp_path), api_keys={"openai": "sk-stored"})
    assert runconfig.provider_env(entry, with_key) == {"OPENAI_API_KEY": "sk-stored"}

    with pytest.raises(EngineError) as caught:
        runconfig.provider_env(entry, EngineContext(data_dir=str(tmp_path)))
    assert caught.value.code == "missing_api_key"
    assert caught.value.message == "No API key is saved for OpenAI. Add one in Settings, then run again."
    assert "sk-from-the-shell" not in caught.value.message


def test_an_optional_key_that_is_absent_is_unset_not_inherited(tmp_path):
    entry = provider("openai_compatible")
    assert runconfig.provider_env(entry, EngineContext(data_dir=str(tmp_path))) == {"OPENAI_COMPATIBLE_API_KEY": None}
    stored = EngineContext(data_dir=str(tmp_path), api_keys={"openai_compatible": "local-key"})
    assert runconfig.provider_env(entry, stored) == {"OPENAI_COMPATIBLE_API_KEY": "local-key"}


def test_a_provider_without_a_key_variable_needs_no_environment(tmp_path):
    assert runconfig.provider_env(provider("ollama"), EngineContext(data_dir=str(tmp_path))) == {}


def test_data_keys_and_the_sec_contact_are_passed_when_set(tmp_path):
    assert runconfig.data_env(EngineContext(data_dir=str(tmp_path))) == {}
    ctx = EngineContext(
        data_dir=str(tmp_path),
        api_keys={"alpha_vantage": "av-key", "fred": "", "openai": "sk-stored"},
        sec_user_agent="Research Desk desk@example.com",
    )
    assert runconfig.data_env(ctx) == {
        "ALPHA_VANTAGE_API_KEY": "av-key",
        "SEC_EDGAR_USER_AGENT": "Research Desk desk@example.com",
    }


@pytest.mark.parametrize(
    ("options", "cap"),
    [
        ({}, None),
        ({"max_cost_usd": 2}, 2.0),
        ({"max_cost_usd": 0.25}, 0.25),
        ({"max_cost_usd": "1.5"}, 1.5),
        ({"max_cost_usd": 0}, None),
        ({"max_cost_usd": -3}, None),
        ({"max_cost_usd": None}, None),
        ({"max_cost_usd": True}, None),
        ({"max_cost_usd": "a lot"}, None),
        ({"max_cost_usd": [2]}, None),
    ],
)
def test_the_cost_cap_is_a_positive_number_or_absent(options, cap):
    assert runconfig.budget_of(request(options=options)) == cap


# -- environment overlay -----------------------------------------------------


def test_an_overlay_sets_and_restores_a_variable(monkeypatch):
    monkeypatch.setenv(NAME, "original")
    with env_overlay({NAME: "inside"}):
        assert os.environ[NAME] == "inside"
    assert os.environ[NAME] == "original"

    monkeypatch.delenv(NAME)
    with env_overlay({NAME: "inside"}):
        assert os.environ[NAME] == "inside"
    assert NAME not in os.environ


def test_an_overlay_can_unset_a_variable_for_a_while(monkeypatch):
    monkeypatch.setenv(NAME, "original")
    with env_overlay({NAME: None}):
        assert NAME not in os.environ
    assert os.environ[NAME] == "original"


def test_the_original_value_returns_even_when_the_block_raises(monkeypatch):
    monkeypatch.delenv(NAME, raising=False)
    with pytest.raises(RuntimeError):
        with env_overlay({NAME: "inside"}):
            raise RuntimeError("boom")
    assert NAME not in os.environ


def test_overlapping_overlays_restore_in_any_order(monkeypatch):
    monkeypatch.setenv(NAME, "original")
    first = env_overlay({NAME: "first"})
    second = env_overlay({NAME: "second"})

    first.__enter__()
    second.__enter__()
    assert os.environ[NAME] == "second"
    # The run that started first ends first: the later run's value stays.
    first.__exit__(None, None, None)
    assert os.environ[NAME] == "second"
    second.__exit__(None, None, None)
    assert os.environ[NAME] == "original"

    first, second = env_overlay({NAME: "first"}), env_overlay({NAME: "second"})
    first.__enter__()
    second.__enter__()
    second.__exit__(None, None, None)
    assert os.environ[NAME] == "first"
    first.__exit__(None, None, None)
    assert os.environ[NAME] == "original"


def test_an_empty_overlay_changes_nothing():
    before = dict(os.environ)
    with env_overlay({}):
        assert dict(os.environ) == before
    assert dict(os.environ) == before


def test_overlays_from_many_threads_leave_the_environment_as_it_was(monkeypatch):
    monkeypatch.delenv(NAME, raising=False)
    seen = []

    def work(value: str) -> None:
        for _ in range(200):
            with env_overlay({NAME: value}):
                seen.append(os.environ.get(NAME))

    threads = [threading.Thread(target=work, args=(f"value-{n}",)) for n in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert NAME not in os.environ
    assert len(seen) == 1200 and all(value and value.startswith("value-") for value in seen)
