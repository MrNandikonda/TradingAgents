"""The run quality checks (``counterthesis.quality``; ``API.md``, "Run quality checks")."""

from __future__ import annotations

import time

import pytest

from counterthesis import quality
from counterthesis.quality import assess, assess_run, similarity

BULL = (
    "Backlog is up 31 percent, which is more than a year of revenue already ordered. Recurring software "
    "and service revenue grew 38 percent and is now 31 percent of sales, and every robot shipped adds a "
    "subscription that renews at 96 percent. The bear case treats one customer's calendar as a verdict on "
    "the business, and the evidence does not support that reading of the quarter. "
) * 3
BEAR = (
    "The bull is describing a good company, and I am asked whether it is a good holding at 43 times "
    "trailing earnings. Three facts argue for caution. One customer is 21 percent of revenue and has just "
    "shown that it sets the timetable. Free cash flow covered less than half of reported profit, and the "
    "guidance assumes a second-half recovery that management has not explained. "
) * 3
RISKY = "Lean into the position now; the pullback is the entry the plan was waiting for, and waiting costs more. " * 4
SAFE = "Halve the position and wait for the next filing; the downside to one customer is not priced at all. " * 4
NEUTRAL = "Take a starter position, add on confirmation of the re-phased deliveries, and cap the loss at eight percent. " * 4


def sections(**overrides: str) -> dict[str, str]:
    filed = {
        "market_report": "Price and volume. " * 30,
        "bull_case": f"#### Round 1\n\n{BULL}",
        "bear_case": f"#### Round 1\n\n{BEAR}",
        "research_decision": "The bull has the stronger evidence and the bear the better sense of timing. " * 5,
        "trader_plan": "The bull has the stronger evidence and the bear the better sense of timing. " * 5,
        "risk_aggressive": RISKY,
        "risk_conservative": SAFE,
        "risk_neutral": NEUTRAL,
        "final_decision": "**Rating:** Overweight. " + "The committee leans to the bull case. " * 8,
    }
    filed.update(overrides)
    return filed


def check(filed: dict[str, str], rating: str | None = "OVERWEIGHT", tool_calls: int | None = 9) -> list[dict]:
    return assess(sections=filed, rating=rating, tool_calls=tool_calls, analysts=("market",))


def codes(warnings: list[dict]) -> list[str]:
    return [warning["code"] for warning in warnings]


def test_a_sound_run_raises_nothing():
    assert check(sections()) == []


def test_a_bear_case_that_repeats_the_bull_case_word_for_word_is_reported():
    warnings = check(sections(bear_case=f"#### Round 1\n\n{BULL}"))
    assert codes(warnings) == ["duplicate_sections"]
    warning = warnings[0]
    assert warning["sections"] == ["bull_case", "bear_case"]
    assert warning["severity"] == "warning"
    assert warning["message"].startswith('"Bull Case" and "Bear Case" are word-for-word the same.')
    assert "unreliable" in warning["message"]


def test_spacing_case_and_round_headings_do_not_hide_a_copy():
    copy = "#### Round 1\n\n" + BULL.upper().replace(". ", ".\n\n")
    warnings = check(sections(bull_case=BULL, bear_case=copy))
    assert codes(warnings) == ["duplicate_sections"]
    assert "word-for-word the same" in warnings[0]["message"]


def test_a_copy_with_a_few_words_changed_is_almost_identical():
    nearly = BULL.replace("Backlog is up 31 percent", "The backlog rose 31 percent", 1) + " I rest my case."
    warnings = check(sections(bear_case=nearly))
    assert codes(warnings) == ["duplicate_sections"]
    assert "almost identical" in warnings[0]["message"]


def test_two_honest_arguments_that_share_an_opening_are_not_reported():
    opening = "Thank you. I have read the four analyst reports and the price history for the period. "
    assert check(sections(bull_case=opening + BULL, bear_case=opening + BEAR)) == []


def test_three_risk_positions_that_are_the_same_make_one_warning():
    warnings = check(sections(risk_conservative=RISKY, risk_neutral=RISKY))
    assert codes(warnings) == ["duplicate_sections"]
    assert warnings[0]["sections"] == ["risk_aggressive", "risk_conservative", "risk_neutral"]
    assert warnings[0]["message"].startswith(
        '"Risk Desk: Aggressive", "Risk Desk: Conservative" and "Risk Desk: Neutral" are word-for-word the same.'
    )


def test_only_the_two_risk_positions_that_match_are_named():
    warnings = check(sections(risk_neutral=SAFE))
    assert [warning["sections"] for warning in warnings] == [["risk_conservative", "risk_neutral"]]


def test_sections_of_different_debates_are_never_compared():
    # The trader restating the research verdict is normal and is set up that way in sections().
    assert check(sections(risk_aggressive=BULL)) == []


def test_a_run_without_any_data_lookup_is_reported():
    warnings = check(sections(), tool_calls=0)
    assert codes(warnings) == ["no_data_lookups"]
    assert "may be invented" in warnings[0]["message"]


def test_an_unknown_tool_count_is_not_a_finding():
    assert check(sections(), tool_calls=None) == []


def test_no_analysts_means_no_lookup_was_expected():
    assert assess(sections=sections(), rating="HOLD", tool_calls=0, analysts=()) == []


def test_a_run_without_a_rating_is_reported():
    warnings = check(sections(), rating=None)
    assert codes(warnings) == ["no_verdict"]
    assert "cannot score" in warnings[0]["message"]


def test_a_thin_section_is_reported_with_its_length():
    warnings = check(sections(trader_plan="Hold."))
    assert codes(warnings) == ["thin_section"]
    assert warnings[0]["sections"] == ["trader_plan"]
    assert warnings[0]["message"].startswith('"Trader Plan" is only 5 characters long.')


def test_thin_copies_are_reported_as_thin_not_as_duplicates():
    warnings = check(sections(bull_case="I agree.", bear_case="I agree."))
    assert codes(warnings) == ["thin_section", "thin_section"]


def test_warnings_come_in_a_stable_order():
    warnings = check(sections(bear_case=BULL, trader_plan="Hold."), rating=None, tool_calls=0)
    assert codes(warnings) == ["duplicate_sections", "no_data_lookups", "no_verdict", "thin_section"]


def run(**overrides) -> dict:
    detail = {
        "status": "completed",
        "rating": "HOLD",
        "is_demo": False,
        "stats": {"tool_calls": 4},
        "params": {"analysts": ["market", "news"]},
        "sections": [{"key": key, "content": content} for key, content in sections(bear_case=BULL).items()],
    }
    detail.update(overrides)
    return detail


def test_a_run_in_detail_form_is_assessed():
    assert codes(assess_run(run())) == ["duplicate_sections"]


@pytest.mark.parametrize("status", ["queued", "running", "failed", "cancelled"])
def test_only_completed_runs_are_assessed(status):
    assert assess_run(run(status=status, rating=None)) == []


def test_sample_runs_are_never_assessed():
    assert assess_run(run(is_demo=True)) == []


def test_a_run_with_missing_parts_is_handled():
    assert assess_run({"status": "completed", "rating": "BUY"}) == []
    assert codes(assess_run({"status": "completed", "rating": None, "stats": None, "sections": None})) == ["no_verdict"]


def test_similarity_is_one_for_the_same_text_and_low_for_different_texts():
    assert similarity(BULL, BULL) == 1.0
    assert similarity(BULL, BEAR) < 0.5
    assert similarity("", BULL) == 0.0


def test_very_long_sections_are_compared_quickly():
    words = [f"word{index % 977}" for index in range(60_000)]
    first = " ".join(words)
    second = " ".join(reversed(words))
    started = time.perf_counter()
    assert similarity(first, second) < quality.SIMILARITY_THRESHOLD
    assert similarity(first, first + " and one more sentence") >= quality.SIMILARITY_THRESHOLD
    assert time.perf_counter() - started < 5
