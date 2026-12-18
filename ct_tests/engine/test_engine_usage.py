"""Usage counting, cost maths and the pacing of stats events."""

from __future__ import annotations

import threading
from types import SimpleNamespace
from uuid import uuid4

import pytest

from counterthesis.engine.usage import (
    StatsReporter,
    UsageMeter,
    cost_of,
    make_callback_handler,
    read_usage,
    requested_model,
)

PRICES = {("openai", "quick"): (1.0, 2.0), ("openai", "deep"): (10.0, 20.0)}


def meter(prices=PRICES, clock=lambda: 0.0) -> UsageMeter:
    return UsageMeter("openai", prices, "deep", clock)


def test_cost_is_tokens_times_the_price_per_million():
    assert cost_of(1_000_000, 0, (3.0, 15.0)) == 3.0
    assert cost_of(0, 1_000_000, (3.0, 15.0)) == 15.0
    assert cost_of(250_000, 50_000, (2.0, 10.0)) == pytest.approx(1.0)


def test_calls_tokens_and_cost_are_kept_per_model():
    usage = meter()
    usage.llm_started("a", "quick")
    usage.llm_finished("a", "quick", 1000, 100)
    usage.llm_started("b", "quick")
    usage.llm_finished("b", "quick", 3000, 300)
    usage.llm_started("c", "deep")
    usage.llm_finished("c", "deep", 2000, 500)
    usage.tool_started()
    usage.tool_started()

    assert usage.by_model() == {
        "quick": {"llm_calls": 2, "tokens_in": 4000, "tokens_out": 400, "est_cost_usd": 0.0048},
        "deep": {"llm_calls": 1, "tokens_in": 2000, "tokens_out": 500, "est_cost_usd": 0.03},
    }
    totals = usage.totals()
    assert totals == {
        "llm_calls": 3, "tool_calls": 2, "tokens_in": 6000, "tokens_out": 900,
        "est_cost_usd": 0.0348, "elapsed_s": 0.0,
    }
    assert usage.cost() == 0.0348
    assert usage.unpriced_models() == []


def test_cost_is_unknown_as_soon_as_one_model_in_use_has_no_price():
    usage = meter()
    usage.llm_started("a", "quick")
    usage.llm_finished("a", "quick", 1000, 100)
    assert usage.cost() == 0.0012

    usage.llm_started("b", "mystery")
    usage.llm_finished("b", "mystery", 10, 10)

    assert usage.cost() is None
    assert usage.totals()["est_cost_usd"] is None
    assert usage.unpriced_models() == ["mystery"]
    assert usage.by_model()["mystery"]["est_cost_usd"] is None
    assert usage.by_model()["quick"]["est_cost_usd"] == 0.0012


def test_no_calls_cost_nothing():
    assert meter().totals()["est_cost_usd"] == 0.0
    assert meter(prices={}).cost() == 0.0


def test_a_call_is_billed_to_the_name_that_has_a_price():
    usage = meter()
    # The provider answers under a dated snapshot name: the requested name is priced.
    usage.llm_started("a", "quick")
    usage.llm_finished("a", "quick-2026-11-01", 1000, 0)
    # The provider prefixes its model names.
    usage.llm_started("b", "models/deep")
    usage.llm_finished("b", "models/deep", 1000, 0)
    # No model name anywhere: the deep model is assumed.
    usage.llm_started("c", None)
    usage.llm_finished("c", None, 1000, 0)

    assert {name: row["llm_calls"] for name, row in usage.by_model().items()} == {"quick": 1, "deep": 2}
    assert usage.cost() == pytest.approx(0.001 + 0.02)


def test_repeated_and_out_of_order_notices_count_once():
    usage = meter()
    usage.llm_started("a", "quick")
    usage.llm_started("a", "quick")
    usage.llm_finished("a", "quick", 100, 10)
    usage.llm_finished("a", "quick", 100, 10)
    usage.llm_started("a", "quick")
    # A finish with no start still counts the call.
    usage.llm_finished("b", "deep", 5, 5)
    # A failed call stays counted and carries no tokens.
    usage.llm_started("c", "quick")
    usage.llm_failed("c")
    usage.llm_finished("c", "quick", 999, 999)

    totals = usage.totals()
    assert (totals["llm_calls"], totals["tokens_in"], totals["tokens_out"]) == (3, 105, 15)


def test_negative_or_missing_token_counts_are_ignored():
    usage = meter()
    usage.llm_started("a", "quick")
    usage.llm_finished("a", "quick", -5, 0)
    assert usage.totals()["tokens_in"] == 0


def test_counting_is_safe_from_many_threads():
    usage = meter()

    def work(worker: int) -> None:
        for call in range(200):
            call_id = (worker, call)
            usage.llm_started(call_id, "quick")
            usage.tool_started()
            usage.llm_finished(call_id, "quick", 10, 1)

    threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    totals = usage.totals()
    assert (totals["llm_calls"], totals["tool_calls"], totals["tokens_in"], totals["tokens_out"]) == (1600, 1600, 16000, 1600)


def test_elapsed_time_follows_the_clock():
    now = [100.0]
    usage = UsageMeter("openai", PRICES, "deep", lambda: now[0])
    now[0] = 112.34
    assert usage.totals()["elapsed_s"] == 12.3


def test_requested_model_reads_langchain_start_arguments():
    assert requested_model({"invocation_params": {"model": "gpt-x"}}) == "gpt-x"
    assert requested_model({"invocation_params": {"model_name": "claude-x"}}) == "claude-x"
    assert requested_model({"metadata": {"ls_model_name": "gemini-x"}}) == "gemini-x"
    assert requested_model({"invocation_params": {"model": " "}, "metadata": {}}) is None
    assert requested_model({}) is None


def _result(usage=None, metadata=None, llm_output=None):
    message = SimpleNamespace(usage_metadata=usage, response_metadata=metadata or {})
    return SimpleNamespace(generations=[[SimpleNamespace(message=message)]], llm_output=llm_output)


def test_read_usage_understands_current_and_legacy_result_shapes():
    assert read_usage(_result({"input_tokens": 12, "output_tokens": 3}, {"model_name": "m"})) == ("m", 12, 3)
    assert read_usage(_result(None, {"model": "m2"}, {"token_usage": {"prompt_tokens": 7, "completion_tokens": 2}})) == ("m2", 7, 2)
    assert read_usage(_result(None, {}, {"usage": {"input_tokens": 4, "output_tokens": 1}, "model_name": "m3"})) == ("m3", 4, 1)
    assert read_usage(_result()) == (None, 0, 0)
    assert read_usage(SimpleNamespace(generations=[], llm_output=None)) == (None, 0, 0)
    assert read_usage(_result({"input_tokens": "many", "output_tokens": None})) == (None, 0, 0)


def test_callback_handler_feeds_the_meter():
    usage = meter()
    handler = make_callback_handler(usage)
    first, second = uuid4(), uuid4()

    handler.on_chat_model_start({}, [[]], run_id=first, invocation_params={"model": "quick"})
    handler.on_tool_start({}, "args", run_id=uuid4())
    handler.on_llm_end(_result({"input_tokens": 1000, "output_tokens": 100}, {"model_name": "quick"}), run_id=first)
    handler.on_llm_start({}, ["prompt"], run_id=second, invocation_params={"model": "deep"})
    handler.on_llm_error(RuntimeError("boom"), run_id=second)

    totals = usage.totals()
    assert (totals["llm_calls"], totals["tool_calls"], totals["tokens_in"], totals["tokens_out"]) == (2, 1, 1000, 100)
    assert totals["est_cost_usd"] == 0.0012


def test_stats_are_reported_at_most_once_a_second_and_once_at_the_end(events):
    now = [0.0]
    usage = UsageMeter("openai", PRICES, "deep", lambda: now[0])
    reporter = StatsReporter(usage, events, lambda: now[0])

    for moment in (0.2, 0.9, 1.0, 1.4, 1.99, 2.0, 2.5, 3.7):
        now[0] = moment
        reporter.tick()
    assert [stats["elapsed_s"] for stats in events.of("stats")] == [1.0, 2.0, 3.7]

    final = reporter.final()
    assert events.of("stats")[-1] == final
    assert set(final) == {"llm_calls", "tool_calls", "tokens_in", "tokens_out", "est_cost_usd", "elapsed_s"}
