"""The provider catalog, instrument rules, the price table and the cost estimate."""

from __future__ import annotations

import builtins
from dataclasses import replace
from datetime import date

import pytest

from counterthesis import engine
from counterthesis.contracts import ANALYSTS, RunRequest
from counterthesis.engine import catalog, pricing

PROVIDER_KEYS = {
    "id", "label", "key_env", "needs_key", "needs_backend_url", "custom_models",
    "default_backend_url", "quick_models", "deep_models", "options",
}
PRICE_KEYS = {"provider", "model", "input_per_mtok", "output_per_mtok", "source_url", "verified_on"}
PAIR = {("openai", "quick-m"): (1.0, 2.0), ("openai", "deep-m"): (10.0, 20.0)}


@pytest.fixture
def broken_engine(monkeypatch):
    """Make every import of the engine (and its terminal UI) fail."""
    real_import = builtins.__import__

    def refuse(name, *args, **kwargs):
        if name.split(".")[0] in ("tradingagents", "cli"):
            raise ImportError(f"{name} is unavailable in this test")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", refuse)
    catalog._providers.cache_clear()
    yield
    catalog._providers.cache_clear()


# -- providers ---------------------------------------------------------------


def test_every_provider_has_the_agreed_shape():
    providers = engine.list_providers()
    assert providers
    for provider in providers:
        assert set(provider) == PROVIDER_KEYS
        assert provider["id"] and provider["label"]
        assert provider["custom_models"] is True
        assert isinstance(provider["needs_key"], bool) and isinstance(provider["needs_backend_url"], bool)
        assert provider["key_env"] is None or provider["key_env"].isupper()
        assert provider["default_backend_url"] is None or provider["default_backend_url"].startswith("http")
        for tier in ("quick_models", "deep_models"):
            for model in provider[tier]:
                assert set(model) == {"id", "label"}
                assert model["id"] and model["id"] != "custom" and model["label"]
        for option in provider["options"]:
            assert set(option) == {"key", "label", "values"}
            assert option["values"]


def test_providers_come_in_the_agreed_order_without_the_unsupported_ones():
    ids = [provider["id"] for provider in engine.list_providers()]
    assert ids[:9] == ["openai", "anthropic", "google", "xai", "deepseek", "openrouter", "ollama", "mistral", "groq"]
    assert len(ids) == len(set(ids))
    assert "chatgpt" not in ids and "bedrock" not in ids
    assert ids[-1] == "openai_compatible"

    from tradingagents.llm_clients.api_key_env import PROVIDER_API_KEY_ENV

    assert set(ids) == set(PROVIDER_API_KEY_ENV) - {"chatgpt", "bedrock"}


def test_provider_details_follow_the_engine():
    providers = {provider["id"]: provider for provider in engine.list_providers()}

    assert providers["openai"]["key_env"] == "OPENAI_API_KEY"
    assert providers["openai"]["needs_key"] is True
    assert providers["openai"]["quick_models"] and providers["openai"]["deep_models"]
    assert [option["key"] for option in providers["openai"]["options"]] == ["openai_reasoning_effort"]
    assert [option["key"] for option in providers["anthropic"]["options"]] == ["anthropic_effort"]
    assert [option["key"] for option in providers["google"]["options"]] == ["google_thinking_level"]
    assert providers["xai"]["options"] == []

    assert providers["ollama"]["key_env"] is None
    assert providers["ollama"]["needs_key"] is False
    assert providers["ollama"]["default_backend_url"] == "http://localhost:11434/v1"

    assert providers["openai_compatible"]["needs_backend_url"] is True
    assert providers["openai_compatible"]["needs_key"] is False
    assert providers["azure"]["needs_backend_url"] is True
    assert providers["openrouter"]["quick_models"] == []


def test_the_caller_gets_its_own_copy_of_the_catalog():
    first = engine.list_providers()
    first[0]["quick_models"].clear()
    first[0]["options"][0]["values"].append("extreme")
    first.pop()

    again = engine.list_providers()
    assert again[0]["quick_models"]
    assert "extreme" not in again[0]["options"][0]["values"]
    assert len(again) == len(first) + 1


def test_supported_providers_and_labels():
    assert catalog.is_supported_provider("anthropic")
    assert not catalog.is_supported_provider("chatgpt")
    assert not catalog.is_supported_provider("bedrock")
    assert not catalog.is_supported_provider("nope")
    assert catalog.provider_label("openai") == "OpenAI"
    assert catalog.provider_label("some_new-provider") == "Some New Provider"
    assert catalog.provider_key_env("anthropic") == "ANTHROPIC_API_KEY"
    with pytest.raises(KeyError):
        catalog.provider_key_env("nope")


def test_engine_info_names_the_engine_and_its_licence():
    import tradingagents

    assert engine.engine_info() == {
        "name": "TradingAgents", "version": tradingagents.__version__, "license": "Apache-2.0",
    }


def test_the_catalog_degrades_when_the_engine_cannot_be_imported(broken_engine):
    assert engine.engine_info() == {"name": "TradingAgents", "version": None, "license": "Apache-2.0"}
    assert engine.list_providers() == []
    assert catalog.is_supported_provider("openai") is False
    assert engine.asset_type_of("BTC-USD") == "stock"
    assert engine.analysts_for("NVDA", ("news", "market")) == ("market", "news")
    assert engine.benchmark_for("NVDA") == "SPY"
    # Sample instruments need nothing from the engine.
    assert engine.benchmark_for("NWR.DEMO") == "MKT.DEMO"
    assert [entry["ticker"] for entry in engine.demo_tickers()] == ["NWR.DEMO", "HLX.DEMO", "ORB.DEMO"]


# -- instruments -------------------------------------------------------------


def test_asset_type_follows_the_engines_detection():
    assert engine.asset_type_of("NVDA") == "stock"
    assert engine.asset_type_of("7203.T") == "stock"
    assert engine.asset_type_of("BTC-USD") == "crypto"
    assert engine.asset_type_of("NWR.DEMO") == "stock"
    assert engine.asset_type_of("nwr.demo") == "stock"


def test_analysts_keep_canonical_order_and_crypto_drops_fundamentals():
    assert engine.analysts_for("NVDA", ("fundamentals", "market")) == ("market", "fundamentals")
    assert engine.analysts_for("NVDA", ANALYSTS) == ANALYSTS
    assert engine.analysts_for("BTC-USD", ANALYSTS) == ("market", "social", "news")
    assert engine.analysts_for("BTC-USD", ("fundamentals",)) == ()
    assert engine.analysts_for("NWR.DEMO", ("news", "fundamentals")) == ("news", "fundamentals")
    assert engine.analysts_for("NVDA", ("market", "astrology")) == ("market",)
    assert engine.analysts_for("NVDA", ()) == ()


def test_benchmark_follows_the_market_of_the_ticker():
    assert engine.benchmark_for("NVDA") == "SPY"
    assert engine.benchmark_for("7203.T") == "^N225"
    assert engine.benchmark_for("CNC.TO") == "^GSPTSE"
    for ticker in ("NWR.DEMO", "HLX.DEMO", "ORB.DEMO", "MKT.DEMO"):
        assert engine.benchmark_for(ticker) == "MKT.DEMO"


# -- prices ------------------------------------------------------------------


def test_price_rows_have_the_agreed_shape():
    rows = engine.builtin_prices()
    assert len(rows) >= 15
    for row in rows:
        assert set(row) == PRICE_KEYS
        assert isinstance(row["input_per_mtok"], float) and isinstance(row["output_per_mtok"], float)
        assert 0 <= row["input_per_mtok"] <= row["output_per_mtok"] <= 500
        assert row["source_url"].startswith("https://")
        assert date.fromisoformat(row["verified_on"]) <= date(2026, 12, 18)
    pairs = [(row["provider"], row["model"]) for row in rows]
    assert len(pairs) == len(set(pairs)), "one price per model"


def test_every_priced_model_belongs_to_a_listed_provider_and_model():
    listed = {
        (provider["id"], model["id"])
        for provider in engine.list_providers()
        for tier in ("quick_models", "deep_models")
        for model in provider[tier]
    }
    priced = {(row["provider"], row["model"]) for row in engine.builtin_prices()}
    assert priced <= listed
    # A model that could not be verified has no price rather than a guess.
    assert ("openai", "gpt-5.6") in listed - priced


def test_a_dated_price_change_takes_effect_on_its_day():
    def price(day: date):
        row = next(r for r in engine.builtin_prices(day) if r["model"] == "gemini-3.8-flash")
        return row["input_per_mtok"], row["output_per_mtok"]

    assert price(date(2026, 12, 18)) == (0.75, 3.75)
    assert price(date(2026, 12, 31)) == (0.75, 3.75)
    assert price(date(2027, 1, 1)) == (1.50, 7.50)
    assert len(engine.builtin_prices(date(2026, 12, 18))) == len(engine.builtin_prices(date(2027, 6, 1)))


def test_local_models_are_free():
    local = [row for row in engine.builtin_prices() if row["provider"] == "ollama"]
    assert local and all(row["input_per_mtok"] == 0.0 == row["output_per_mtok"] for row in local)


# -- estimate ----------------------------------------------------------------


def request(**changes) -> RunRequest:
    base = RunRequest(ticker="NVDA", trade_date="2026-12-17", provider="openai",
                      quick_model="quick-m", deep_model="deep-m")
    return replace(base, **changes)


def test_typical_tokens_for_one_round_with_every_analyst():
    usage = pricing.typical_tokens(ANALYSTS, 1)
    # Quick tier: the four analysts, two debate turns, the trader, three risk turns.
    assert usage["quick"] == (82_000 + 20_000 + 10_700 + 33_900, 8_700 + 2_000 + 800 + 3_000)
    # Deep tier: the Research Manager and the Portfolio Manager.
    assert usage["deep"] == (11_500 + 14_500, 1_200 + 1_500)


def test_typical_tokens_grow_with_depth_and_analysts():
    one = pricing.typical_tokens(ANALYSTS, 1)
    three = pricing.typical_tokens(ANALYSTS, 3)
    few = pricing.typical_tokens(("market",), 1)
    for tier in ("quick", "deep"):
        assert three[tier][0] > one[tier][0] > few[tier][0]
    assert three["quick"][1] > one["quick"][1] > few["quick"][1]
    # The two managers write one verdict each, whatever the depth.
    assert three["deep"][1] == one["deep"][1] == few["deep"][1]
    assert pricing.typical_tokens(("news", "market"), 1) == pricing.typical_tokens(("market", "news"), 1)


def test_estimate_without_history_is_a_band_around_typical_usage():
    estimate = engine.estimate_run_cost(request(), PAIR)
    usage = pricing.typical_tokens(ANALYSTS, 1)
    typical = (usage["quick"][0] * 1.0 + usage["quick"][1] * 2.0
               + usage["deep"][0] * 10.0 + usage["deep"][1] * 20.0) / 1_000_000

    assert typical == pytest.approx(0.4896)
    # Half the typical figure to two and a half times it.
    assert estimate == {
        "est_cost_usd_low": 0.2448,
        "est_cost_usd_high": 1.22,
        "basis": "typical token usage",
        "priced": True,
    }
    assert engine.estimate_run_cost(request(), PAIR, []) == estimate
    assert engine.estimate_run_cost(request(), PAIR, None) == estimate


def test_estimate_grows_with_depth():
    shallow = engine.estimate_run_cost(request(depth=1), PAIR)
    deep = engine.estimate_run_cost(request(depth=5), PAIR)
    assert deep["est_cost_usd_low"] > shallow["est_cost_usd_low"]
    assert deep["est_cost_usd_high"] > shallow["est_cost_usd_high"]


def test_estimate_is_unpriced_when_either_model_has_no_price():
    unknown = {"est_cost_usd_low": None, "est_cost_usd_high": None, "basis": None, "priced": False}
    assert engine.estimate_run_cost(request(), {}) == unknown
    assert engine.estimate_run_cost(request(), {("openai", "quick-m"): (1.0, 2.0)}) == unknown
    assert engine.estimate_run_cost(request(provider="anthropic"), PAIR) == unknown
    # History cannot stand in for a missing price.
    history = [{"provider": "openai", "quick_model": "quick-m", "deep_model": "deep-m", "depth": 1,
                "analysts": list(ANALYSTS), "est_cost_usd": 0.5}]
    assert engine.estimate_run_cost(request(), {}, history) == unknown


def test_sample_runs_are_free():
    free = {"est_cost_usd_low": 0.0, "est_cost_usd_high": 0.0, "basis": None, "priced": True}
    assert engine.estimate_run_cost(request(ticker="NWR.DEMO"), {}) == free
    assert engine.estimate_run_cost(request(demo=True), {}) == free


def run_row(cost, **changes):
    row = {"provider": "openai", "quick_model": "quick-m", "deep_model": "deep-m", "depth": 1,
           "analysts": list(ANALYSTS), "est_cost_usd": cost}
    row.update(changes)
    return row


def test_estimate_prefers_the_users_own_runs():
    one = engine.estimate_run_cost(request(), PAIR, [run_row(2.0)])
    assert one == {"est_cost_usd_low": 1.0, "est_cost_usd_high": 3.0,
                   "basis": "your last run with this model pair", "priced": True}

    three = engine.estimate_run_cost(request(), PAIR, [run_row(2.0), run_row(4.0), run_row(3.0)])
    assert three == {"est_cost_usd_low": 1.4, "est_cost_usd_high": 5.2,
                     "basis": "your last 3 runs with this model pair", "priced": True}

    six = engine.estimate_run_cost(request(), PAIR, [run_row(2.0)] * 5 + [run_row(4.0)])
    assert six == {"est_cost_usd_low": 1.7, "est_cost_usd_high": 4.6,
                   "basis": "your last 6 runs with this model pair", "priced": True}


def test_only_comparable_runs_count_and_at_most_twelve():
    typical = engine.estimate_run_cost(request(), PAIR)
    others = [
        run_row(9.0, provider="anthropic"),
        run_row(9.0, quick_model="other"),
        run_row(9.0, deep_model="other"),
        run_row(9.0, depth=3),
        run_row(None),
        run_row(0.0),
        run_row(-1.0),
        run_row(True),
        run_row("2.0"),
        run_row(9.0, analysts=[]),
        run_row(9.0, analysts=None),
    ]
    assert engine.estimate_run_cost(request(), PAIR, others) == typical

    many = [run_row(2.0)] * 12 + [run_row(50.0)]
    capped = engine.estimate_run_cost(request(), PAIR, many)
    assert capped["basis"] == "your last 12 runs with this model pair"
    assert capped["est_cost_usd_high"] == 2.3


def test_history_is_scaled_to_the_analysts_of_this_run():
    full = [run_row(4.0)]
    all_four = engine.estimate_run_cost(request(), PAIR, full)
    market_only = engine.estimate_run_cost(request(analysts=("market",)), PAIR, full)
    assert market_only["est_cost_usd_high"] < all_four["est_cost_usd_high"]
    assert market_only["est_cost_usd_low"] < all_four["est_cost_usd_low"]

    # And the other way round: a small run predicts a larger one upwards.
    small = [run_row(1.0, analysts=["market"])]
    grown = engine.estimate_run_cost(request(), PAIR, small)
    same = engine.estimate_run_cost(request(analysts=("market",)), PAIR, small)
    assert same["est_cost_usd_low"] == 0.5 and same["est_cost_usd_high"] == 1.5
    assert grown["est_cost_usd_low"] > same["est_cost_usd_low"]


def test_small_amounts_keep_four_decimals_and_large_ones_two():
    cheap = {("openai", "quick-m"): (0.1, 0.5), ("openai", "deep-m"): (0.1, 0.5)}
    low = engine.estimate_run_cost(request(), cheap)["est_cost_usd_low"]
    assert 0 < low < 1 and round(low, 4) == low

    costly = {("openai", "quick-m"): (100.0, 500.0), ("openai", "deep-m"): (100.0, 500.0)}
    high = engine.estimate_run_cost(request(), costly)["est_cost_usd_high"]
    assert high > 1 and round(high, 2) == high
