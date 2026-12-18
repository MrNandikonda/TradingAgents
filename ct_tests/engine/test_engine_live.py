"""The live engine end to end: the real TradingAgents graph on a scripted model."""

from __future__ import annotations

import os
import threading
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest

from counterthesis import engine
from counterthesis.contracts import (
    AGENT_TEAM,
    AGENTS,
    ANALYST_AGENT,
    ANALYST_SECTION,
    ANALYSTS,
    MAX_DEPTH,
    MESSAGE_MAX_CHARS,
    SECTION_BY_KEY,
    SECTIONS,
    TOOL_RESULT_MAX_CHARS,
    EngineContext,
    EngineError,
    RunCancelled,
)
from counterthesis.engine.live import LiveEngine
from counterthesis.engine.testing import MARKER, Script, ScriptedHarness, run_scripted

ENGINE_EVENTS = {"agent.status", "section", "message", "tool.call", "stats", "decision"}
STATS_KEYS = {"llm_calls", "tool_calls", "tokens_in", "tokens_out", "est_cost_usd", "elapsed_s"}
SECTION_KEYS = [section.key for section in SECTIONS]
DEEP_AGENTS = {"Research Manager", "Portfolio Manager"}
STAGES = [
    [ANALYST_AGENT[a] for a in ANALYSTS],
    ["Bull Researcher", "Bear Researcher"],
    ["Research Manager"],
    ["Trader"],
    ["Aggressive Analyst", "Conservative Analyst", "Neutral Analyst"],
    ["Portfolio Manager"],
]


def named(name: str, message: str = "failed", **attributes) -> BaseException:
    """An exception whose class has the given name, as a provider SDK would raise."""
    error = type(name, (Exception,), {"__module__": "provider_sdk"})(message)
    for attribute, value in attributes.items():
        setattr(error, attribute, value)
    return error


def status_positions(events):
    return {
        (data["agent"], data["status"]): index
        for index, (kind, data) in enumerate(events.events) if kind == "agent.status"
    }


# -- one full run --------------------------------------------------------------


def test_a_run_reports_the_whole_pipeline(ctx, events, live_request):
    run = run_scripted(live_request, ctx, emit=events)
    result = run.result

    assert set(events.types) == ENGINE_EVENTS
    assert events.events == run.events

    # Everyone is announced as pending, then all analysts start together.
    opening = events.events[:16]
    assert [kind for kind, _ in opening] == ["agent.status"] * 16
    assert [(data["agent"], data["status"]) for _, data in opening[:12]] == [(agent, "pending") for agent in AGENTS]
    assert [(data["agent"], data["status"]) for _, data in opening[12:]] == [
        (ANALYST_AGENT[a], "in_progress") for a in ANALYSTS
    ]
    for data in events.of("agent.status"):
        assert data["team"] == AGENT_TEAM[data["agent"]]
    for agent in AGENTS:
        assert events.statuses(agent) == ["pending", "in_progress", "completed"], agent

    position = status_positions(events)
    for earlier, later in zip(STAGES, STAGES[1:]):
        assert max(position[(agent, "completed")] for agent in earlier) < min(
            position[(agent, "in_progress")] for agent in later
        )

    # Every section, under its contract title and author, and the result holds the final text.
    written = {}
    for data in events.of("section"):
        section = SECTION_BY_KEY[data["key"]]
        assert (data["title"], data["agent"]) == (section.title, section.agent)
        written[data["key"]] = data["content"]
    assert list(result.sections) == SECTION_KEYS
    assert result.sections == written
    for analyst in ANALYSTS:
        assert MARKER in result.sections[ANALYST_SECTION[analyst]]
    assert "report for NVDA" in result.sections["market_report"]
    assert result.sections["bull_case"].startswith("#### Round 1\n\n")
    assert result.sections["trader_plan"].rstrip().endswith("FINAL TRANSACTION PROPOSAL: **BUY**")
    assert result.sections["final_decision"].startswith("**Rating**: Overweight")

    # The decision follows the Portfolio Manager's text; stats close the run.
    assert events.of("decision") == [{"rating": "OVERWEIGHT"}]
    assert result.rating == "OVERWEIGHT"
    last_text = max(i for i, (kind, data) in enumerate(events.events)
                    if kind == "section" and data["key"] == "final_decision")
    assert last_text < events.types.index("decision") < len(events.events) - 1
    assert events.types[-1] == "stats"


def test_messages_and_tool_calls_are_attributed(ctx, events, live_request):
    from tradingagents.graph.analyst_execution import ANALYST_NODE_SPECS

    owner = {tool.name: spec.agent_node for spec in ANALYST_NODE_SPECS.values() for tool in spec.tools}
    run_scripted(live_request, ctx, emit=events)

    calls = events.of("tool.call")
    assert calls and all(set(call) == {"name", "args"} and isinstance(call["args"], dict) for call in calls)
    assert {call["name"] for call in calls} <= set(owner)
    assert {"name": "get_stock_data", "args": {"start_date": "2026-11-17", "end_date": "2026-12-17"}} in calls

    results = events.messages("tool_result")
    assert len(results) == len(calls)
    for message in results:
        assert message["agent"] in owner.values()
        assert message["content"].startswith("## get_") and len(message["content"]) <= TOOL_RESULT_MAX_CHARS
    assert Counter(owner[call["name"]] for call in calls) == Counter(message["agent"] for message in results)
    assert not [message for message in results if message["agent"] == "Sentiment Analyst"]

    spoken = events.messages("agent")
    assert {message["agent"] for message in spoken} == set(AGENTS)
    assert all(0 < len(message["content"]) <= MESSAGE_MAX_CHARS for message in events.of("message"))
    assert events.messages("system") == []

    # An author speaks before the section shows what it said.
    for agent in ("Bull Researcher", "Research Manager", "Portfolio Manager"):
        said = next(i for i, (kind, data) in enumerate(events.events)
                    if kind == "message" and data["agent"] == agent)
        shown = next(i for i, (kind, data) in enumerate(events.events)
                     if kind == "section" and data["agent"] == agent)
        assert said < shown


def test_usage_is_counted_per_model_and_priced(ctx, events, live_request):
    run = run_scripted(live_request, ctx, emit=events)
    stats = run.result.stats

    assert set(stats) == STATS_KEYS | {"by_model"}
    assert {key: stats[key] for key in STATS_KEYS} == events.of("stats")[-1]
    assert stats["llm_calls"] == len(run.calls) == 15
    assert stats["tool_calls"] == len(events.of("tool.call")) == 11

    by_model = stats["by_model"]
    assert set(by_model) == {"quick-m", "deep-m"}
    used = Counter(call["model"] for call in run.calls)
    assert {model: row["llm_calls"] for model, row in by_model.items()} == dict(used)
    assert {call["agent"] for call in run.calls if call["model"] == "deep-m"} == DEEP_AGENTS
    assert stats["tokens_in"] == sum(row["tokens_in"] for row in by_model.values()) > 0
    assert stats["tokens_out"] == sum(row["tokens_out"] for row in by_model.values()) > 0

    quick, deep = by_model["quick-m"], by_model["deep-m"]
    assert quick["est_cost_usd"] == pytest.approx((quick["tokens_in"] * 1.0 + quick["tokens_out"] * 2.0) / 1e6, abs=1e-6)
    assert deep["est_cost_usd"] == pytest.approx((deep["tokens_in"] * 10.0 + deep["tokens_out"] * 20.0) / 1e6, abs=1e-6)
    assert stats["est_cost_usd"] == pytest.approx(quick["est_cost_usd"] + deep["est_cost_usd"], abs=1e-6)


def test_fixed_token_counts_give_an_exact_cost(ctx, live_request):
    run = run_scripted(live_request, ctx, script=Script(tokens_in=1000, tokens_out=100))
    stats = run.result.stats
    assert (stats["tokens_in"], stats["tokens_out"]) == (15_000, 1_500)
    # 13 quick calls at $1/$2 and 2 deep calls at $10/$20 per million tokens.
    assert stats["est_cost_usd"] == pytest.approx(13 * 0.0012 + 2 * 0.012)


def test_a_run_without_prices_reports_an_unknown_cost(tmp_path, events, live_request):
    run = run_scripted(live_request, EngineContext(data_dir=str(tmp_path)), emit=events)
    assert run.result.stats["est_cost_usd"] is None
    assert events.of("stats")[-1]["est_cost_usd"] is None
    assert all(row["est_cost_usd"] is None for row in run.result.stats["by_model"].values())
    assert events.messages("system") == []


# -- what a request changes ----------------------------------------------------


@pytest.mark.parametrize("chosen", [("market",), ("social",), ("news", "fundamentals"), ("fundamentals", "market", "social")])
def test_only_the_selected_analysts_run(ctx, events, live_request, chosen):
    run = run_scripted(replace(live_request, analysts=chosen), ctx, emit=events)
    selected = [a for a in ANALYSTS if a in chosen]

    assert list(run.result.sections) == [
        key for key in SECTION_KEYS if key not in ANALYST_SECTION.values() or key in {ANALYST_SECTION[a] for a in selected}
    ]
    for analyst in ANALYSTS:
        expected = ["pending", "in_progress", "completed"] if analyst in selected else []
        assert events.statuses(ANALYST_AGENT[analyst]) == expected
    asked = {call["agent"] for call in run.calls}
    assert asked == {ANALYST_AGENT[a] for a in selected} | set(AGENTS[4:])
    assert run.result.rating == "OVERWEIGHT"

    opening = [data["agent"] for _, data in events.events[: 8 + len(selected)]]
    assert opening == [ANALYST_AGENT[a] for a in selected] + list(AGENTS[4:])


def test_depth_sets_the_number_of_debate_rounds(ctx, events, live_request):
    run = run_scripted(replace(live_request, depth=2), ctx, emit=events)
    turns = Counter(call["agent"] for call in run.calls)

    for debater in ("Bull Researcher", "Bear Researcher", "Aggressive Analyst", "Conservative Analyst", "Neutral Analyst"):
        assert turns[debater] == 2
    assert turns["Research Manager"] == turns["Trader"] == turns["Portfolio Manager"] == 1
    for key in ("bull_case", "bear_case", "risk_aggressive", "risk_conservative", "risk_neutral"):
        text = run.result.sections[key]
        assert text.startswith("#### Round 1\n\n") and "\n\n#### Round 2\n\n" in text and "Round 3" not in text
    assert "turn 1" in run.result.sections["bull_case"] and "turn 2" in run.result.sections["bull_case"]

    # A debater stays at work until its last round is in.
    for agent in AGENTS:
        assert events.statuses(agent) == ["pending", "in_progress", "completed"]
    position = status_positions(events)
    last_bull_text = max(i for i, (kind, data) in enumerate(events.events)
                         if kind == "section" and data["key"] == "bull_case")
    assert position[("Bull Researcher", "completed")] > last_bull_text
    # The section grows: the second version extends the first.
    versions = [data["content"] for data in events.of("section") if data["key"] == "bull_case"]
    assert len(versions) == 2 and versions[1].startswith(versions[0])


def test_the_deepest_run_fits_the_engines_step_limit(ctx, events, live_request):
    run = run_scripted(replace(live_request, depth=MAX_DEPTH), ctx, emit=events)
    turns = Counter(call["agent"] for call in run.calls)

    for debater in ("Bull Researcher", "Bear Researcher", "Aggressive Analyst", "Conservative Analyst", "Neutral Analyst"):
        assert turns[debater] == MAX_DEPTH
    assert list(run.result.sections) == SECTION_KEYS
    assert f"#### Round {MAX_DEPTH}" in run.result.sections["risk_neutral"]
    assert run.result.rating == "OVERWEIGHT"
    for agent in AGENTS:
        assert events.statuses(agent) == ["pending", "in_progress", "completed"]


@pytest.mark.parametrize(
    ("scripted", "rating"),
    [("Buy", "BUY"), ("Overweight", "OVERWEIGHT"), ("Hold", "HOLD"), ("Underweight", "UNDERWEIGHT"), ("Sell", "SELL")],
)
def test_the_rating_is_mapped_to_the_contract_scale(ctx, events, live_request, scripted, rating):
    run = run_scripted(live_request, ctx, emit=events, script=Script(rating=scripted))
    assert run.result.rating == rating
    assert events.of("decision") == [{"rating": rating}]
    assert run.result.sections["final_decision"].startswith(f"**Rating**: {scripted}")


def test_a_decision_without_a_rating_is_reported_as_none(ctx, events, live_request):
    run = run_scripted(live_request, ctx, emit=events, script=Script(rating=None))

    assert run.result.rating is None
    assert events.of("decision") == [{"rating": None}]
    assert "could not agree on a call" in run.result.sections["final_decision"]
    assert list(run.result.sections) == SECTION_KEYS
    assert events.statuses("Portfolio Manager") == ["pending", "in_progress", "completed"]


def test_models_without_structured_output_still_fill_every_section(ctx, events, live_request):
    run = run_scripted(live_request, ctx, emit=events, script=Script(structured=False))

    assert run.result.rating == "OVERWEIGHT"
    assert list(run.result.sections) == SECTION_KEYS
    assert run.result.sections["final_decision"].startswith("**Rating**: Overweight")
    assert run.result.sections["sentiment_report"].startswith("## Sentiment report for NVDA")
    for agent in AGENTS:
        assert events.statuses(agent) == ["pending", "in_progress", "completed"]


def test_a_crypto_pair_runs_without_the_fundamentals_analyst(ctx, events, live_request):
    run = run_scripted(replace(live_request, ticker="BTC-USD"), ctx, emit=events)

    assert "fundamentals_report" not in run.result.sections and len(run.result.sections) == 11
    assert events.statuses("Fundamentals Analyst") == []
    assert "Fundamentals Analyst" not in {call["agent"] for call in run.calls}

    with pytest.raises(EngineError) as caught:
        run_scripted(replace(live_request, ticker="BTC-USD", analysts=("fundamentals",)), ctx)
    assert caught.value.code == "invalid_request"
    assert "does not cover crypto pairs" in caught.value.message


def test_the_output_language_reaches_the_engine(ctx, live_request):
    run = run_scripted(replace(live_request, output_language="German"), ctx)
    results = [data["content"] for kind, data in run.events if kind == "message" and data["kind"] == "tool_result"]
    assert results and all(content.endswith("Run language: German.") for content in results)
    assert "German" in next(call["prompt"] for call in run.calls if call["agent"] == "Portfolio Manager")


# -- stopping a run --------------------------------------------------------------


def test_a_run_cancelled_before_it_starts_does_nothing(ctx, events, live_request):
    harness = ScriptedHarness(Script())
    with pytest.raises(RunCancelled):
        LiveEngine(ctx, harness=harness).run(live_request, events, lambda: True)
    assert events.events == [] and harness.calls == []
    assert not (Path(ctx.data_dir) / "engine").exists()


def test_a_run_cancelled_midway_stops_at_the_next_step(ctx, events, live_request):
    harness = ScriptedHarness(Script())

    def should_cancel() -> bool:
        return "bull_case" in {data["key"] for data in events.of("section")}

    with pytest.raises(RunCancelled):
        LiveEngine(ctx, harness=harness).run(live_request, events, should_cancel)

    assert "decision" not in events.types and "stats" not in events.types
    assert "final_decision" not in {data["key"] for data in events.of("section")}
    assert events.statuses("Portfolio Manager") == ["pending"]
    asked = {call["agent"] for call in harness.calls}
    assert "Bull Researcher" in asked and "Trader" not in asked and "Portfolio Manager" not in asked
    # Nothing of the unfinished run is recorded.
    memory = Path(ctx.data_dir) / "engine" / "memory" / "trading_memory.md"
    assert not memory.exists() or "NVDA" not in memory.read_text()
    assert not list((Path(ctx.data_dir) / "engine").rglob("full_states_log_*.json"))

    # The engine is usable straight after.
    again = run_scripted(live_request, ctx)
    assert again.result.rating == "OVERWEIGHT"


def test_the_cost_cap_stops_a_run_that_passes_it(ctx, events, live_request):
    capped = replace(live_request, options={"max_cost_usd": 0.5})
    harness = ScriptedHarness(Script(tokens_in=100_000, tokens_out=10_000))   # $0.12 a quick call

    with pytest.raises(EngineError) as caught:
        LiveEngine(ctx, harness=harness).run(capped, events, lambda: False)

    assert caught.value.code == "budget_exceeded"
    assert "passed your limit of $0.50 per run" in caught.value.message
    assert "estimated cost ($" in caught.value.message
    assert "decision" not in events.types
    assert 5 <= len(harness.calls) < 15, "stopped while the run was still under way"
    assert "final_decision" not in {data["key"] for data in events.of("section")}


def test_a_run_under_its_cost_cap_completes(ctx, events, live_request):
    run = run_scripted(replace(live_request, options={"max_cost_usd": "25"}), ctx, emit=events)
    assert run.result.rating == "OVERWEIGHT"
    assert 0 < run.result.stats["est_cost_usd"] < 25
    assert events.messages("system") == []


def test_a_cost_cap_that_cannot_be_enforced_is_said_once(tmp_path, events, live_request):
    unpriced = EngineContext(data_dir=str(tmp_path), prices={("openai", "deep-m"): (10.0, 20.0)})
    run = run_scripted(replace(live_request, options={"max_cost_usd": 0.01}), unpriced, emit=events)

    notes = [message["content"] for message in events.messages("system")]
    assert notes == [
        "The cost limit cannot be enforced for this run: no price is known for quick-m. "
        "Add a price for it in Settings to enable the limit."
    ]
    assert run.result.rating == "OVERWEIGHT"
    assert run.result.stats["est_cost_usd"] is None


# -- failures ----------------------------------------------------------------------


def test_a_symbol_without_prices_fails_before_any_model_call(ctx, events, live_request):
    harness = ScriptedHarness(Script())
    with pytest.raises(EngineError) as caught:
        LiveEngine(ctx, harness=harness).run(replace(live_request, ticker="NODATA1"), events, lambda: False)

    assert caught.value.code == "data_unavailable"
    assert 'No price data was found for "NODATA1" up to 2026-12-17' in caught.value.message
    assert harness.calls == [] and events.events == []


def vendors_failed(reason: str = "Yahoo Finance request failed: YFTzMissingError") -> str:
    """What the engine's data router returns when every price vendor failed the request."""
    from tradingagents.dataflows import router
    from tradingagents.dataflows.errors import VendorUnavailableError

    return router.vendor_unavailable("get_stock_data", VendorUnavailableError(reason))


def no_rows(symbol: str) -> str:
    """What the engine's data router returns when the vendors have nothing for the symbol."""
    from tradingagents.dataflows import router
    from tradingagents.dataflows.errors import NoMarketDataError

    return router.no_data_available(NoMarketDataError(symbol))


def refused(ctx, events, request) -> EngineError:
    """The error of a run that must end before any model call or event."""
    harness = ScriptedHarness(Script())
    with pytest.raises(EngineError) as caught:
        LiveEngine(ctx, harness=harness).run(request, events, lambda: False)
    assert harness.calls == [] and events.events == []
    return caught.value


def test_a_symbol_the_data_source_does_not_know_fails_before_any_model_call(ctx, events, live_request, price_feed):
    # Yahoo fails a request for a symbol it has never heard of, and prices the reference symbol.
    price_feed.answers["NVDQ"] = vendors_failed()

    error = refused(ctx, events, replace(live_request, ticker="NVDQ"))

    assert error.code == "data_unavailable"
    assert error.message.startswith('No price data was found for "NVDQ" up to 2026-12-17. Check the ticker symbol')
    assert price_feed.asked == ["NVDQ", "SPY", "NVDQ"]


def test_a_data_source_that_is_down_fails_before_any_model_call(ctx, events, live_request, price_feed):
    price_feed.answers["NVDA"] = price_feed.answers["SPY"] = vendors_failed("Yahoo Finance rate limited after 3 retries")

    error = refused(ctx, events, live_request)

    assert error.code == "data_unavailable"
    assert error.message.startswith("Market data for NVDA could not be fetched: the data source is unreachable")
    assert "ticker symbol" not in error.message
    assert price_feed.asked == ["NVDA", "SPY"]


def test_the_reference_symbol_is_not_checked_against_itself(ctx, events, live_request, price_feed):
    price_feed.answers["SPY"] = vendors_failed()

    error = refused(ctx, events, replace(live_request, ticker="SPY"))

    assert error.message.startswith("Market data for SPY could not be fetched")
    assert price_feed.asked == ["SPY"]


def test_a_passing_hiccup_of_the_data_source_does_not_stop_the_run(ctx, events, live_request, price_feed):
    price_feed.answers["NVDA"] = [vendors_failed(), price_feed.PRICED]

    run = run_scripted(live_request, ctx, emit=events)

    assert run.result.rating == "OVERWEIGHT"
    assert price_feed.asked == ["NVDA", "SPY", "NVDA"]


def test_what_the_price_check_concludes_from_each_answer(ctx, events, live_request, price_feed):
    from tradingagents.dataflows.errors import NoMarketDataError, VendorNotConfiguredError

    no_data, source_down = 'No price data was found for "NVDA"', "Market data for NVDA could not be fetched"
    not_configured = VendorNotConfiguredError("ALPHA_VANTAGE_API_KEY is not set")
    offline = named("ConnectionError", "Max retries exceeded")
    type(offline).__module__ = "requests.exceptions"
    cases = [
        # (answer for the symbol, answer for the reference symbol, expected message, symbols asked)
        (no_rows("NVDA"), price_feed.PRICED, no_data, ["NVDA"]),
        (NoMarketDataError("NVDA"), price_feed.PRICED, no_data, ["NVDA"]),
        (vendors_failed(), no_rows("SPY"), no_data, ["NVDA", "SPY", "NVDA"]),
        (not_configured, not_configured, source_down, ["NVDA", "SPY"]),
        (offline, offline, source_down, ["NVDA", "SPY"]),
        (vendors_failed(), RuntimeError("the check itself broke"), source_down, ["NVDA", "SPY"]),
    ]
    for answer, reference_answer, expected, asked in cases:
        price_feed.asked.clear()
        price_feed.answers.update({"NVDA": answer, "SPY": reference_answer})
        error = refused(ctx, events, live_request)
        assert error.code == "data_unavailable" and error.message.startswith(expected)
        assert price_feed.asked == asked


def test_a_price_check_that_breaks_is_left_to_the_run(ctx, events, live_request, price_feed):
    price_feed.answers["NVDA"] = RuntimeError("the check itself broke")

    run = run_scripted(live_request, ctx, emit=events)

    assert run.result.rating == "OVERWEIGHT" and price_feed.asked == ["NVDA"]


@pytest.mark.parametrize(
    ("failure", "code", "fragment"),
    [
        (named("AuthenticationError", status_code=401), "provider_auth", "OpenAI rejected the API key (HTTP 401)"),
        (named("RateLimitError", status_code=429), "provider_rate_limit", "rate limiting this key"),
        (named("NotFoundError", status_code=404), "model_not_found", 'the model "quick-m" or "deep-m"'),
        (named("APIConnectionError", "Connection error."), "provider_unreachable", "could not be reached"),
        (ValueError("broken state"), "engine_failure", "ValueError: broken state"),
    ],
)
def test_a_provider_failure_becomes_a_clear_error(ctx, events, live_request, failure, code, fragment):
    with pytest.raises(EngineError) as caught:
        run_scripted(live_request, ctx, emit=events, script=Script(fail_agent="Bull Researcher", failure=failure))

    assert caught.value.code == code
    assert fragment in caught.value.message
    # The original error is not chained: its text may carry what must not be logged.
    assert caught.value.__cause__ is None and caught.value.__suppress_context__
    assert "decision" not in events.types
    assert events.statuses("Market Analyst") == ["pending", "in_progress", "completed"]
    assert events.statuses("Bull Researcher") == ["pending", "in_progress"]


def test_a_failure_never_shows_a_stored_key(tmp_path, live_request, caplog):
    key = "sk-live-0123456789abcdefghijklmnop"
    ctx = EngineContext(data_dir=str(tmp_path), api_keys={"openai": key, "alpha_vantage": "AV-SECRET-123456"})
    failure = RuntimeError(f"request to https://user:{key}@api.example.com failed, apikey=AV-SECRET-123456")

    with caplog.at_level("DEBUG"), pytest.raises(EngineError) as caught:
        run_scripted(live_request, ctx, script=Script(fail_agent="Market Analyst", failure=failure))

    assert caught.value.code == "engine_failure"
    for secret in (key, "AV-SECRET-123456"):
        assert secret not in caught.value.message
        assert secret not in caplog.text
    assert "RuntimeError" in caught.value.message


def test_a_request_the_engine_cannot_run_is_refused_up_front(ctx, events, live_request):
    for changes, fragment in [
        ({"provider": "chatgpt"}, "is not available"),
        ({"deep_model": ""}, "Choose both a quick model and a deep model"),
        ({"depth": 9}, "Depth must be between 1 and 5."),
        ({"trade_date": "next Friday"}, "The analysis date must be a date in the form YYYY-MM-DD."),
    ]:
        with pytest.raises(EngineError) as caught:
            run_scripted(replace(live_request, **changes), ctx, emit=events)
        assert caught.value.code == "invalid_request" and fragment in caught.value.message
    assert events.events == []


def test_a_real_run_needs_a_stored_key(ctx, events, live_request):
    with pytest.raises(EngineError) as caught:
        engine.get_engine(live_request, ctx).run(live_request, events, lambda: False)
    assert caught.value.code == "missing_api_key"
    assert caught.value.message == "No API key is saved for OpenAI. Add one in Settings, then run again."
    assert events.events == []


def test_the_run_completes_when_the_engines_own_record_cannot_be_saved(ctx, events, live_request, monkeypatch):
    from tradingagents.graph.trading_graph import TradingAgentsGraph

    def fail(self, *args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(TradingAgentsGraph, "record_decision", fail)
    run = run_scripted(live_request, ctx, emit=events)

    assert run.result.rating == "OVERWEIGHT" and len(run.result.sections) == 12
    notes = [message["content"] for message in events.messages("system")]
    assert len(notes) == 1 and "could not save its own record of this run (OSError)" in notes[0]
    assert events.types[-1] == "stats"


# -- memory ----------------------------------------------------------------------


def test_with_memory_on_a_later_run_learns_from_an_earlier_decision(ctx, live_request):
    memory = Path(ctx.data_dir) / "engine" / "memory" / "trading_memory.md"

    first = run_scripted(replace(live_request, trade_date="2026-11-02"), ctx)
    assert "[2026-11-02 | NVDA | Overweight | pending]" in memory.read_text()
    assert "Lessons from prior decisions" not in next(
        call["prompt"] for call in first.calls if call["agent"] == "Portfolio Manager"
    )

    second = run_scripted(live_request, ctx)
    prompt = next(call["prompt"] for call in second.calls if call["agent"] == "Portfolio Manager")
    assert "Lessons from prior decisions and outcomes" in prompt
    assert "[2026-11-02 | NVDA | Overweight" in prompt and "pending" not in prompt.split("[2026-11-02")[1][:80]
    # The earlier call was graded over the contract's holding period, with a lesson drawn by the model.
    log = memory.read_text()
    assert "| 5d | resolved:" in log and "REFLECTION:" in log
    assert "[2026-12-17 | NVDA | Overweight | pending]" in log
    assert second.result.stats["llm_calls"] == first.result.stats["llm_calls"] + 1


def test_with_memory_off_nothing_is_read_or_written(tmp_path, live_request):
    prices = {("openai", "quick-m"): (1.0, 2.0), ("openai", "deep-m"): (10.0, 20.0)}
    remembering = EngineContext(data_dir=str(tmp_path), prices=prices)
    forgetful = EngineContext(data_dir=str(tmp_path), prices=prices, memory_enabled=False)
    memory = tmp_path / "engine" / "memory" / "trading_memory.md"

    run_scripted(replace(live_request, trade_date="2026-11-02"), forgetful)
    assert not memory.exists() and not memory.parent.exists()

    run_scripted(replace(live_request, trade_date="2026-11-02"), remembering)
    before = memory.read_bytes()

    run = run_scripted(live_request, forgetful)
    prompt = next(call["prompt"] for call in run.calls if call["agent"] == "Portfolio Manager")
    assert "Lessons from prior decisions" not in prompt and "2026-11-02" not in prompt
    assert memory.read_bytes() == before
    assert run.result.stats["llm_calls"] == 15


def test_everything_a_run_writes_stays_under_its_data_directory(ctx, live_request):
    run_scripted(live_request, ctx)
    written = sorted(str(path.relative_to(ctx.data_dir)) for path in Path(ctx.data_dir).rglob("*") if path.is_file())
    assert written
    assert all(name.startswith("engine" + os.sep) for name in written)
    assert "engine/results/NVDA/TradingAgentsStrategy_logs/full_states_log_2026-12-17.json" in written
    assert "engine/memory/trading_memory.md" in written


# -- isolation ---------------------------------------------------------------------


def test_two_runs_at_once_keep_their_own_settings(tmp_path):
    prices = {("openai", "quick-m"): (1.0, 2.0), ("openai", "deep-m"): (10.0, 20.0)}
    plans = {
        "NVDA": ("German", 1, "Buy"),
        "MSFT": ("Japanese", 2, "Sell"),
        "AAPL": ("French", 1, "Hold"),
    }
    runs, errors = {}, []

    def work(ticker: str) -> None:
        language, depth, rating = plans[ticker]
        request = engine_request(ticker, output_language=language, depth=depth)
        ctx = EngineContext(data_dir=str(tmp_path / ticker), prices=prices)
        try:
            runs[ticker] = run_scripted(request, ctx, script=Script(rating=rating, call_delay_s=0.01))
        except BaseException as exc:  # noqa: BLE001 - reported by the assertion below
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(ticker,)) for ticker in plans]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert errors == [] and set(runs) == set(plans)
    for ticker, (language, depth, rating) in plans.items():
        run = runs[ticker]
        assert run.result.rating == rating.upper()
        results = [data["content"] for kind, data in run.events if kind == "message" and data["kind"] == "tool_result"]
        assert results and all(content.endswith(f"Run language: {language}.") for content in results)
        texts = " ".join(run.result.sections.values())
        assert f"on {ticker}" in texts
        assert not any(f"on {other}" in texts for other in plans if other != ticker)
        assert ("#### Round 2" in run.result.sections["bull_case"]) == (depth == 2)
        assert Counter(call["agent"] for call in run.calls)["Bull Researcher"] == depth
        assert (tmp_path / ticker / "engine" / "memory" / "trading_memory.md").exists()


def engine_request(ticker: str, **changes):
    from counterthesis.contracts import RunRequest

    base = RunRequest(ticker=ticker, trade_date="2026-12-17", provider="openai", quick_model="quick-m", deep_model="deep-m")
    return replace(base, **changes)


def test_the_provider_key_is_in_the_environment_only_while_clients_are_built(ctx, live_request, monkeypatch):
    from counterthesis.engine import live, runconfig
    from counterthesis.engine.usage import UsageMeter, make_callback_handler

    monkeypatch.setenv("OPENAI_API_KEY", "sk-from-the-shell")
    seen = []

    class Watching(ScriptedHarness):
        def _tier_client(self, config, tier, **extra):
            seen.append(os.environ.get("OPENAI_API_KEY"))
            return super()._tier_client(config, tier, **extra)

    harness = Watching(Script())
    config = runconfig.build_config(live_request, ctx)
    harness.configure(config, live_request)
    handler = make_callback_handler(UsageMeter("openai", {}, "deep-m", lambda: 0.0))

    live._build_graph(config, ANALYSTS, handler, {"OPENAI_API_KEY": "sk-stored"}, harness)

    assert seen and set(seen) == {"sk-stored"}
    assert os.environ["OPENAI_API_KEY"] == "sk-from-the-shell"


# -- real model clients against a local endpoint -----------------------------------


def catalog_request(live_request, fake_provider, **changes):
    """A request for the first OpenAI models of the catalog, sent to the local endpoint."""
    openai = next(provider for provider in engine.list_providers() if provider["id"] == "openai")
    return replace(
        live_request,
        quick_model=openai["quick_models"][0]["id"],
        deep_model=openai["deep_models"][0]["id"],
        backend_url=fake_provider.url,
        **changes,
    )


def test_a_real_client_run_uses_the_stored_key_and_meters_real_responses(
    fake_provider, price_feed, tmp_path, events, live_request
):
    key = "sk-test-stored-key-0123456789"
    prices = {
        (row["provider"], row["model"]): (row["input_per_mtok"], row["output_per_mtok"])
        for row in engine.builtin_prices()
    }
    ctx = EngineContext(data_dir=str(tmp_path), api_keys={"openai": key}, prices=prices)
    request = catalog_request(live_request, fake_provider)
    quick_price, deep_price = prices[("openai", request.quick_model)], prices[("openai", request.deep_model)]

    result = engine.get_engine(request, ctx).run(request, events, lambda: False)

    # The endpoint answers "ok" to everything: every agent files that, and a
    # decision without a rating is reported as none.
    assert list(result.sections) == SECTION_KEYS
    assert result.rating is None and events.of("decision") == [{"rating": None}]
    for agent in AGENTS:
        assert events.statuses(agent) == ["pending", "in_progress", "completed"]

    requests = fake_provider.requests
    assert requests and set(fake_provider.keys) == {key}
    assert {entry["path"] for entry in requests} <= {"/v1/chat/completions", "/v1/responses"}
    assert {entry["model"] for entry in requests} == {request.quick_model, request.deep_model}
    # While the run talks to the provider, no key sits in the process environment.
    assert {tuple(entry["environment_keys"]) for entry in requests} == {()}
    assert "OPENAI_API_KEY" not in os.environ

    # Usage comes from the responses themselves: 50 tokens in and 10 out per call.
    stats = result.stats
    assert stats["llm_calls"] == len(requests)
    assert (stats["tokens_in"], stats["tokens_out"]) == (50 * len(requests), 10 * len(requests))
    quick = sum(1 for entry in requests if entry["model"] == request.quick_model)
    deep = len(requests) - quick
    assert quick >= 10 and deep >= 2
    assert stats["by_model"][request.deep_model]["llm_calls"] == deep
    assert stats["est_cost_usd"] == pytest.approx(
        quick * (50 * quick_price[0] + 10 * quick_price[1]) / 1e6
        + deep * (50 * deep_price[0] + 10 * deep_price[1]) / 1e6
    )


def test_a_rejected_key_fails_a_real_client_run_cleanly(fake_provider, price_feed, tmp_path, events, live_request):
    key = "sk-test-stored-key-0123456789"
    fake_provider.status = 401
    ctx = EngineContext(data_dir=str(tmp_path), api_keys={"openai": key})
    request = catalog_request(live_request, fake_provider, analysts=("market",))

    with pytest.raises(EngineError) as caught:
        engine.get_engine(request, ctx).run(request, events, lambda: False)

    assert caught.value.code == "provider_auth"
    assert caught.value.message.startswith("OpenAI rejected the API key (HTTP 401).")
    assert key not in caught.value.message
    assert "decision" not in events.types
    assert "OPENAI_API_KEY" not in os.environ
