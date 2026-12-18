"""Settings: defaults, budget, runtime, data-vendor chains, prices, API keys and the provider test."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import BASE_URL, FakeEnginePort
from fastapi import FastAPI
from fastapi.testclient import TestClient

SECRET = "sk-test-0123456789abcdef"


def _error(response: Any) -> dict[str, Any]:
    return response.json()["error"]


def _key(settings: dict[str, Any], name: str) -> dict[str, Any]:
    return next(key for key in settings["keys"] if key["name"] == name)


# -- reading ------------------------------------------------------------------


def test_fresh_settings_match_the_documented_shape(client: TestClient) -> None:
    response = client.get("/api/settings")
    assert response.status_code == 200
    settings = response.json()
    assert list(settings) == ["defaults", "budget", "runtime", "data_vendors", "display", "keys", "prices"]
    assert settings["defaults"] == {
        "provider": "openai", "quick_model": "gpt-quick", "deep_model": "gpt-deep", "depth": 1,
        "analysts": ["market", "news", "fundamentals"], "output_language": "English",
        "backend_url": None, "options": {},
    }
    assert settings["display"] == {"rating_vocabulary": "verdict"}
    assert settings["budget"] == {"max_cost_per_run_usd": None}
    assert settings["runtime"] == {"max_concurrent_runs": 2, "memory_log": True, "sec_user_agent": None}
    assert settings["data_vendors"] == {
        "core_stock_apis": "yfinance", "technical_indicators": "yfinance", "fundamental_data": "sec_edgar,yfinance",
        "news_data": "yfinance", "macro_data": "fred", "prediction_markets": "polymarket",
    }
    assert settings["keys"] == [
        {"name": "openai", "env": "OPENAI_API_KEY", "configured": False, "source": None, "hint": None},
        {"name": "anthropic", "env": "ANTHROPIC_API_KEY", "configured": False, "source": None, "hint": None},
        {"name": "azure", "env": "AZURE_OPENAI_API_KEY", "configured": False, "source": None, "hint": None},
        {"name": "alpha_vantage", "env": "ALPHA_VANTAGE_API_KEY", "configured": False, "source": None, "hint": None},
        {"name": "fred", "env": "FRED_API_KEY", "configured": False, "source": None, "hint": None},
    ]
    assert settings["prices"] == [
        {"provider": "openai", "model": "gpt-quick", "input_per_mtok": 1.0, "output_per_mtok": 2.0,
         "source_url": "https://example.com/pricing", "verified_on": "2026-12-01", "source": "builtin"},
        {"provider": "openai", "model": "gpt-deep", "input_per_mtok": 10.0, "output_per_mtok": 30.0,
         "source_url": "https://example.com/pricing", "verified_on": "2026-12-01", "source": "builtin"},
    ]


def test_the_first_configured_provider_becomes_the_default(
    make_app: Callable[..., FastAPI], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-environment-key-0001")
    with TestClient(make_app(max_concurrent_runs=5), base_url=BASE_URL) as client:
        settings = client.get("/api/settings").json()
        assert (settings["defaults"]["provider"], settings["defaults"]["quick_model"], settings["defaults"]["deep_model"]) == (
            "anthropic", "claude-quick", "claude-deep",
        )
        assert settings["runtime"]["max_concurrent_runs"] == 5
        assert _key(settings, "anthropic") == {
            "name": "anthropic", "env": "ANTHROPIC_API_KEY", "configured": True, "source": "env", "hint": "…0001",
        }


# -- updating -----------------------------------------------------------------


def test_a_partial_update_round_trips_and_survives_a_restart(
    client: TestClient, make_app: Callable[..., FastAPI]
) -> None:
    response = client.put("/api/settings", json={
        "defaults": {"depth": "deep", "analysts": ["fundamentals", "market"], "output_language": " 日本語 ",
                     "quick_model": "gpt-mini", "options": {"openai_reasoning_effort": "low"}},
        "budget": {"max_cost_per_run_usd": 2},
        "runtime": {"max_concurrent_runs": 4, "memory_log": False, "sec_user_agent": "  Jane Doe   jane@example.com "},
        "data_vendors": {"news_data": " Alpha_Vantage , yfinance ", "core_stock_apis": ["alpha_vantage"]},
    })
    assert response.status_code == 200
    saved = response.json()
    assert saved["defaults"] == {
        "provider": "openai", "quick_model": "gpt-mini", "deep_model": "gpt-deep", "depth": 5,
        "analysts": ["market", "fundamentals"], "output_language": "日本語", "backend_url": None,
        "options": {"openai_reasoning_effort": "low"},
    }
    assert saved["budget"] == {"max_cost_per_run_usd": 2.0}
    assert saved["runtime"] == {"max_concurrent_runs": 4, "memory_log": False, "sec_user_agent": "Jane Doe jane@example.com"}
    assert saved["data_vendors"]["news_data"] == "alpha_vantage,yfinance"
    assert saved["data_vendors"]["core_stock_apis"] == "alpha_vantage"
    assert saved["data_vendors"]["fundamental_data"] == "sec_edgar,yfinance"
    assert client.get("/api/settings").json() == saved

    # One field at a time leaves the rest of its group alone.
    client.put("/api/settings", json={"runtime": {"memory_log": True}, "budget": {"max_cost_per_run_usd": None}})
    with TestClient(make_app(), base_url=BASE_URL) as restarted:
        after = restarted.get("/api/settings").json()
    assert after["runtime"] == {"max_concurrent_runs": 4, "memory_log": True, "sec_user_agent": "Jane Doe jane@example.com"}
    assert after["budget"] == {"max_cost_per_run_usd": None}
    assert after["defaults"] == saved["defaults"]


def test_switching_provider_resets_what_belonged_to_the_old_one(client: TestClient) -> None:
    client.put("/api/settings", json={"defaults": {
        "quick_model": "gpt-mini", "backend_url": "https://proxy.example.com/v1", "options": {"openai_reasoning_effort": "high"},
    }})
    switched = client.put("/api/settings", json={"defaults": {"provider": "anthropic"}}).json()["defaults"]
    assert switched["provider"] == "anthropic"
    assert (switched["quick_model"], switched["deep_model"]) == ("claude-quick", "claude-deep")
    assert switched["backend_url"] is None and switched["options"] == {}

    local = client.put("/api/settings", json={"defaults": {"provider": "ollama", "deep_model": "my-own:70b"}}).json()["defaults"]
    assert (local["quick_model"], local["deep_model"]) == ("qwen3:latest", "my-own:70b")
    endpoint = client.put("/api/settings", json={"defaults": {
        "provider": "azure", "quick_model": "deploy-a", "deep_model": "deploy-b", "backend_url": "https://x.openai.azure.com",
    }}).json()["defaults"]
    assert (endpoint["quick_model"], endpoint["backend_url"]) == ("deploy-a", "https://x.openai.azure.com")
    # A provider with no model list starts with empty models rather than someone else's.
    assert client.put("/api/settings", json={"defaults": {"provider": "openai"}}).json()["defaults"]["quick_model"] == "gpt-quick"
    assert client.put("/api/settings", json={"defaults": {"provider": "azure"}}).json()["defaults"]["quick_model"] == ""


@pytest.mark.parametrize(
    ("patch", "field"),
    [
        ({"defaults": {"provider": "skynet"}}, "defaults.provider"),
        ({"defaults": {"quick_model": "claude-quick"}}, "defaults.quick_model"),
        ({"defaults": {"deep_model": "not listed"}}, "defaults.deep_model"),
        ({"defaults": {"depth": 0}}, "defaults.depth"),
        ({"defaults": {"depth": "bottomless"}}, "defaults.depth"),
        ({"defaults": {"analysts": ["market", "astrology"]}}, "defaults.analysts"),
        ({"defaults": {"analysts": "market"}}, "defaults.analysts"),
        ({"defaults": {"analysts": []}}, "defaults.analysts"),
        ({"defaults": {"output_language": ""}}, "defaults.output_language"),
        ({"defaults": {"output_language": 7}}, "defaults.output_language"),
        ({"defaults": {"backend_url": "localhost:11434"}}, "defaults.backend_url"),
        ({"defaults": {"backend_url": "https://user:secret@example.com/v1"}}, "defaults.backend_url"),
        ({"defaults": {"options": {"anthropic_effort": "high"}}}, "defaults.options"),
        ({"defaults": {"options": {"openai_reasoning_effort": "extreme"}}}, "defaults.options"),
        ({"defaults": {"colour": "blue"}}, "defaults.colour"),
        ({"defaults": "openai"}, "defaults"),
        ({"budget": {"max_cost_per_run_usd": 0}}, "budget.max_cost_per_run_usd"),
        ({"budget": {"max_cost_per_run_usd": -5}}, "budget.max_cost_per_run_usd"),
        ({"budget": {"max_cost_per_run_usd": "2"}}, "budget.max_cost_per_run_usd"),
        ({"budget": {"max_cost_per_run_usd": True}}, "budget.max_cost_per_run_usd"),
        ({"budget": {"monthly": 5}}, "budget.monthly"),
        ({"runtime": {"max_concurrent_runs": 0}}, "runtime.max_concurrent_runs"),
        ({"runtime": {"max_concurrent_runs": 17}}, "runtime.max_concurrent_runs"),
        ({"runtime": {"max_concurrent_runs": 2.5}}, "runtime.max_concurrent_runs"),
        ({"runtime": {"max_concurrent_runs": True}}, "runtime.max_concurrent_runs"),
        ({"runtime": {"memory_log": "on"}}, "runtime.memory_log"),
        ({"runtime": {"sec_user_agent": "Jane\x00Doe jane@example.com"}}, "runtime.sec_user_agent"),
        ({"runtime": {"sec_user_agent": "J\u00e4ne Doe jane@example.com"}}, "runtime.sec_user_agent"),
        ({"runtime": {"sec_user_agent": "x" * 201}}, "runtime.sec_user_agent"),
        ({"runtime": {"sec_user_agent": 5}}, "runtime.sec_user_agent"),
        ({"prices": {"provider": "openai"}}, "prices"),
        ({"prices": ["openai"]}, "prices[0]"),
        ({"prices": [{"provider": "skynet", "model": "m", "input_per_mtok": 1, "output_per_mtok": 1}]}, "prices[0].provider"),
        ({"prices": [{"provider": "openai", "model": "", "input_per_mtok": 1, "output_per_mtok": 1}]}, "prices[0].model"),
        ({"prices": [{"provider": "openai", "model": "m", "input_per_mtok": -1, "output_per_mtok": 1}]}, "prices[0].input_per_mtok"),
        ({"prices": [{"provider": "openai", "model": "m", "input_per_mtok": 1}]}, "prices[0].output_per_mtok"),
        ({"prices": [{"provider": "openai", "model": "m", "input_per_mtok": 1, "output_per_mtok": 1},
                     {"provider": "openai", "model": "m", "input_per_mtok": 2, "output_per_mtok": 2}]}, "prices[1]"),
        ({"display": {"rating_vocabulary": "astrology"}}, "display.rating_vocabulary"),
        ({"display": {"rating_vocabulary": "Verdict"}}, "display.rating_vocabulary"),
        ({"display": {"rating_vocabulary": None}}, "display.rating_vocabulary"),
        ({"display": {"rating_vocabulary": ["verdict"]}}, "display.rating_vocabulary"),
        ({"display": {"theme": "dark"}}, "display.theme"),
        ({"display": "analyst"}, "display"),
        ({"keys": [{"name": "openai", "value": "sk-nope"}]}, "keys"),
        ({"acknowledgement": {"version": "2026-12-18", "acknowledged_at": "2026-12-18T00:00:00Z"}}, "acknowledgement"),
        ({"theme": {"dark": True}}, "theme"),
    ],
)
def test_invalid_settings_name_the_field_and_change_nothing(
    client: TestClient, patch: dict[str, Any], field: str
) -> None:
    before = client.get("/api/settings").json()
    response = client.put("/api/settings", json={"budget": {"max_cost_per_run_usd": 9}, **patch})
    assert response.status_code == 400, response.text
    assert (_error(response)["code"], _error(response)["field"]) == ("validation_error", field)
    assert _error(response)["message"]
    # Nothing is saved when any part is invalid, including the valid budget sent alongside.
    assert client.get("/api/settings").json() == before


def test_the_sec_contact_string_is_always_one_header_safe_line(client: TestClient) -> None:
    saved = client.put("/api/settings", json={"runtime": {"sec_user_agent": "Jane Doe\r\nX-Injected: 1\tjane@example.com"}})
    assert saved.json()["runtime"]["sec_user_agent"] == "Jane Doe X-Injected: 1 jane@example.com"
    assert client.put("/api/settings", json={"runtime": {"sec_user_agent": "   "}}).json()["runtime"]["sec_user_agent"] is None


# -- data-vendor chains -------------------------------------------------------


@pytest.mark.parametrize(
    ("category", "chain", "saved"),
    [
        ("fundamental_data", "yfinance,sec_edgar,alpha_vantage", "yfinance,sec_edgar,alpha_vantage"),
        ("fundamental_data", "SEC_EDGAR", "sec_edgar"),
        ("technical_indicators", ["alpha_vantage", "yfinance"], "alpha_vantage,yfinance"),
        ("macro_data", "fred", "fred"),
        ("prediction_markets", " polymarket ,", "polymarket"),
    ],
)
def test_valid_vendor_chains_are_normalised(client: TestClient, category: str, chain: Any, saved: str) -> None:
    response = client.put("/api/settings", json={"data_vendors": {category: chain}})
    assert response.status_code == 200
    assert response.json()["data_vendors"][category] == saved


@pytest.mark.parametrize(
    ("category", "chain"),
    [
        ("core_stock_apis", "sec_edgar"),  # a real vendor that cannot serve prices
        ("core_stock_apis", "bloomberg"),
        ("news_data", "yfinance,yfinance"),
        ("news_data", ""),
        ("news_data", " , "),
        ("news_data", []),
        ("news_data", None),
        ("news_data", 3),
        ("macro_data", "yfinance"),
        ("prediction_markets", "kalshi,polymarket"),
    ],
)
def test_invalid_vendor_chains_are_rejected(client: TestClient, category: str, chain: Any) -> None:
    response = client.put("/api/settings", json={"data_vendors": {category: chain}})
    assert response.status_code == 400
    assert _error(response)["field"] == f"data_vendors.{category}"
    assert client.get("/api/settings").json()["data_vendors"][category] != chain


def test_an_unknown_vendor_category_is_rejected(client: TestClient) -> None:
    response = client.put("/api/settings", json={"data_vendors": {"options_flow": "yfinance"}})
    assert response.status_code == 400 and _error(response)["field"] == "data_vendors.options_flow"


# -- prices -------------------------------------------------------------------


def test_custom_prices_override_and_extend_the_built_in_list(client: TestClient, app: FastAPI) -> None:
    listed = client.get("/api/settings").json()["prices"]
    # The whole list can be sent back with edits: built-in rows are skipped, custom rows saved.
    response = client.put("/api/settings", json={"prices": [
        *listed,
        {"provider": "openai", "model": "gpt-deep", "input_per_mtok": 8, "output_per_mtok": 24, "source": "custom"},
        {"provider": "ollama", "model": " my-own:70b ", "input_per_mtok": 0, "output_per_mtok": 0},
    ]})
    assert response.status_code == 200
    prices = response.json()["prices"]
    assert [(p["provider"], p["model"], p["input_per_mtok"], p["output_per_mtok"], p["source"]) for p in prices] == [
        ("openai", "gpt-quick", 1.0, 2.0, "builtin"),
        ("openai", "gpt-deep", 8.0, 24.0, "custom"),
        ("ollama", "my-own:70b", 0.0, 0.0, "custom"),
    ]
    assert app.state.ctx.settings.price_table() == {
        ("openai", "gpt-quick"): (1.0, 2.0), ("openai", "gpt-deep"): (8.0, 24.0), ("ollama", "my-own:70b"): (0.0, 0.0),
    }
    # An empty list removes every custom price.
    cleared = client.put("/api/settings", json={"prices": []}).json()["prices"]
    assert [(p["model"], p["source"]) for p in cleared] == [("gpt-quick", "builtin"), ("gpt-deep", "builtin")]


# -- API keys -----------------------------------------------------------------


def test_a_stored_key_is_masked_everywhere_and_encrypted_on_disk(
    client: TestClient, data_dir: Path, fake_engine: FakeEnginePort, wait_for_run: Callable[..., dict[str, Any]]
) -> None:
    saved = client.put("/api/settings/keys/openai", json={"value": f"  {SECRET}\n"})
    assert saved.status_code == 200
    assert saved.json() == {
        "name": "openai", "env": "OPENAI_API_KEY", "configured": True, "source": "stored", "hint": "…cdef",
    }
    run_id = client.post("/api/runs", json={"ticker": "NVDA"}).json()["id"]
    wait_for_run(client, run_id)
    assert fake_engine.contexts[-1].api_keys == {"openai": SECRET}

    for path in ("/api/settings", "/api/meta", "/api/runs", f"/api/runs/{run_id}", f"/api/runs/{run_id}/events",
                 f"/api/runs/{run_id}/export?format=json", f"/api/runs/{run_id}/export?format=md", "/api/license"):
        assert SECRET not in client.get(path).text, path
    assert SECRET not in saved.text
    assert _key(client.get("/api/settings").json(), "openai")["hint"] == "…cdef"

    for file in data_dir.rglob("*"):
        if file.is_file():
            assert SECRET.encode() not in file.read_bytes(), file.name
    connection = sqlite3.connect(data_dir / "counterthesis.db")
    name, ciphertext, hint = connection.execute("SELECT name, ciphertext, hint FROM secrets").fetchone()
    connection.close()
    assert (name, hint) == ("provider:openai", "cdef") and SECRET.encode() not in bytes(ciphertext)


def test_a_stored_key_wins_over_the_environment_and_deleting_it_falls_back(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-env-key-000000009999")
    assert _key(client.get("/api/settings").json(), "openai") == {
        "name": "openai", "env": "OPENAI_API_KEY", "configured": True, "source": "env", "hint": "…9999",
    }
    client.put("/api/settings/keys/openai", json={"value": SECRET})
    assert _key(client.get("/api/settings").json(), "openai")["source"] == "stored"
    deleted = client.delete("/api/settings/keys/openai")
    assert deleted.status_code == 204 and deleted.content == b""
    assert _key(client.get("/api/settings").json(), "openai")["source"] == "env"
    assert client.delete("/api/settings/keys/openai").status_code == 204  # nothing stored: still fine
    monkeypatch.delenv("OPENAI_API_KEY")
    assert _key(client.get("/api/settings").json(), "openai") == {
        "name": "openai", "env": "OPENAI_API_KEY", "configured": False, "source": None, "hint": None,
    }


def test_data_vendor_keys_are_stored_and_handed_to_the_engine(
    client: TestClient, fake_engine: FakeEnginePort, wait_for_run: Callable[..., dict[str, Any]]
) -> None:
    assert client.put("/api/settings/keys/fred", json={"value": "fred-key-abcdefgh1234"}).json() == {
        "name": "fred", "env": "FRED_API_KEY", "configured": True, "source": "stored", "hint": "…1234",
    }
    client.put("/api/settings/keys/openai", json={"value": SECRET})
    wait_for_run(client, client.post("/api/runs", json={"ticker": "NVDA"}).json()["id"])
    assert fake_engine.contexts[-1].api_keys == {"openai": SECRET, "fred": "fred-key-abcdefgh1234"}


def test_short_keys_show_no_characters_at_all(client: TestClient) -> None:
    assert client.put("/api/settings/keys/openai", json={"value": "short-key"}).json()["hint"] == "…"


@pytest.mark.parametrize("body", [{}, {"value": ""}, {"value": "   "}, {"value": 12345}, {"value": None},
                                  {"value": "two words"}, {"value": "line\nbreak"}, {"value": "x" * 4097}])
def test_a_bad_key_value_is_rejected(client: TestClient, body: dict[str, Any]) -> None:
    response = client.put("/api/settings/keys/openai", json=body)
    assert response.status_code == 400
    assert (_error(response)["code"], _error(response)["field"]) == ("validation_error", "value")
    assert _key(client.get("/api/settings").json(), "openai")["configured"] is False


def test_unknown_key_names_are_404(client: TestClient) -> None:
    # ollama takes no key, so it has no key slot either.
    for name in ("skynet", "ollama", "provider:openai"):
        response = client.put(f"/api/settings/keys/{name}", json={"value": SECRET})
        assert response.status_code == 404 and _error(response)["code"] == "not_found"
        assert client.delete(f"/api/settings/keys/{name}").status_code == 404


# -- provider test ------------------------------------------------------------


def test_provider_test_reports_success(keyed_client: TestClient, fake_engine: FakeEnginePort) -> None:
    response = keyed_client.post("/api/settings/test-provider", json={"provider": "openai", "model": "gpt-mini"})
    assert response.status_code == 200 and response.json() == {"ok": True, "latency_ms": 12}
    assert fake_engine.provider_tests == [
        {"provider": "openai", "model": "gpt-mini", "api_key": SECRET, "backend_url": None}
    ]
    # Without a model the saved quick model is tried.
    keyed_client.post("/api/settings/test-provider", json={"provider": "openai"})
    assert fake_engine.provider_tests[-1]["model"] == "gpt-quick"


def test_provider_test_failure_never_echoes_the_key(keyed_client: TestClient, fake_engine: FakeEnginePort) -> None:
    fake_engine.provider_test_result = {
        "ok": False, "latency_ms": None, "error": f"401 Incorrect API key provided: {SECRET}. Check your key.",
    }
    response = keyed_client.post("/api/settings/test-provider", json={"provider": "openai"})
    assert response.status_code == 200
    assert response.json() == {"ok": False, "error": "401 Incorrect API key provided: [redacted]. Check your key."}
    fake_engine.provider_test_result = {"ok": False, "error": None}
    assert keyed_client.post("/api/settings/test-provider", json={"provider": "openai"}).json() == {
        "ok": False, "error": "The provider did not answer.",
    }


def test_provider_test_without_a_key_does_not_call_out(client: TestClient, fake_engine: FakeEnginePort) -> None:
    response = client.post("/api/settings/test-provider", json={"provider": "anthropic"})
    assert response.status_code == 200
    assert response.json() == {"ok": False, "error": "No API key is saved for Anthropic. Add the key, then test again."}
    assert fake_engine.provider_tests == []


def test_provider_test_for_a_local_provider_uses_its_endpoint(client: TestClient, fake_engine: FakeEnginePort) -> None:
    assert client.post("/api/settings/test-provider", json={"provider": "ollama", "model": "mine:7b"}).json()["ok"] is True
    assert fake_engine.provider_tests[-1] == {
        "provider": "ollama", "model": "mine:7b", "api_key": None, "backend_url": "http://localhost:11434/v1",
    }
    client.post("/api/settings/test-provider", json={"provider": "ollama", "backend_url": "http://gpu-box:11434/v1"})
    assert fake_engine.provider_tests[-1]["backend_url"] == "http://gpu-box:11434/v1"
    assert fake_engine.provider_tests[-1]["model"] == "qwen3:latest"


@pytest.mark.parametrize(
    ("body", "field"),
    [({}, "provider"), ({"provider": "skynet"}, "provider"), ({"provider": "openai", "model": "claude-quick"}, "model"),
     ({"provider": "azure"}, "model"), ({"provider": "ollama", "backend_url": "not a url"}, "backend_url")],
)
def test_provider_test_validates_its_input(client: TestClient, body: dict[str, Any], field: str) -> None:
    response = client.post("/api/settings/test-provider", json=body)
    assert response.status_code == 400 and _error(response)["field"] == field
