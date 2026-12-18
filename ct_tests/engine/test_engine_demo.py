"""The sample engine: replay invariants, the simulated market and the sample history."""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest

from counterthesis import engine
from counterthesis.contracts import (
    AGENT_TEAM,
    AGENTS,
    ANALYST_AGENT,
    ANALYST_SECTION,
    ANALYSTS,
    BEARISH_RATINGS,
    BULLISH_RATINGS,
    HOLDING_PERIOD_DAYS,
    MESSAGE_MAX_CHARS,
    RATINGS,
    SECTION_BY_KEY,
    SECTIONS,
    TOOL_RESULT_MAX_CHARS,
    EngineContext,
    EngineError,
    RunCancelled,
    RunRequest,
    normalize_rating,
)
from counterthesis.engine import demo_market
from counterthesis.engine.demo import REPLAY_SECONDS, DemoEngine, build_script, growth, replay_counts
from counterthesis.engine.demo_data import BEARISH, BULLISH, COMPANIES, NEUTRAL
from counterthesis.engine.demo_report import build_analysis, default_stance

TICKERS = ("NWR.DEMO", "HLX.DEMO", "ORB.DEMO")
TODAY = date(2026, 12, 18)
ENGINE_EVENTS = {"agent.status", "section", "message", "tool.call", "stats", "decision"}
STATS_KEYS = {"llm_calls", "tool_calls", "tokens_in", "tokens_out", "est_cost_usd", "elapsed_s"}
ORDER = {"pending": 0, "in_progress": 1, "completed": 2}
SECTION_KEYS = [section.key for section in SECTIONS]
PINNED_NWR = [
    ("2026-12-14", 148.44), ("2026-12-15", 152.0), ("2026-12-16", 151.65), ("2026-12-17", 161.09),
    ("2026-12-18", 159.44),
]
PINNED_MKT = [
    ("2026-12-14", 6389.3), ("2026-12-15", 6425.06), ("2026-12-16", 6357.73), ("2026-12-17", 6427.29),
    ("2026-12-18", 6392.87),
]
# Dates spread over three decades, for checks that must hold whatever the price did.
MANY_DAYS = [date(2001, 3, 14) + timedelta(days=397 * n) for n in range(24)]


def sample_request(ticker: str = "NWR.DEMO", **changes) -> RunRequest:
    return replace(RunRequest(ticker=ticker, trade_date="2026-12-17"), **changes)


def replay(ctx, events, ticker: str = "NWR.DEMO", **changes):
    return DemoEngine(ctx).run(sample_request(ticker, **changes), events, lambda: False)


def words(text: str) -> int:
    return len(text.split())


# -- the replay --------------------------------------------------------------


@pytest.mark.parametrize("ticker", TICKERS)
def test_a_replay_emits_engine_events_in_pipeline_order(ctx, events, ticker):
    result = replay(ctx, events, ticker)

    assert set(events.types) == ENGINE_EVENTS
    assert events.types[-1] == "stats"
    first_type, first = events.events[0]
    assert first_type == "message" and first["kind"] == "system" and first["agent"] is None
    assert "fictional company" in first["content"] and "Not investment advice" in first["content"]
    assert "No model is called" in first["content"]

    for data in events.of("agent.status"):
        assert data["team"] == AGENT_TEAM[data["agent"]]
    for agent in AGENTS:
        seen = events.statuses(agent)
        assert seen == ["pending", "in_progress", "completed"], agent

    # Every analyst is at work before anything is written, and all of them are
    # done before the debate opens.
    types = events.types
    position = {
        (data["agent"], data["status"]): index
        for index, (kind, data) in enumerate(events.events) if kind == "agent.status"
    }
    first_section = types.index("section")
    analysts = [ANALYST_AGENT[a] for a in ANALYSTS]
    assert all(position[(agent, "in_progress")] < first_section for agent in analysts)
    stages = [
        analysts,
        ["Bull Researcher", "Bear Researcher"],
        ["Research Manager"],
        ["Trader"],
        ["Aggressive Analyst", "Conservative Analyst", "Neutral Analyst"],
        ["Portfolio Manager"],
    ]
    for earlier, later in zip(stages, stages[1:]):
        closed = max(position[(agent, "completed")] for agent in earlier)
        opened = min(position[(agent, "in_progress")] for agent in later)
        assert closed < opened

    decisions = events.of("decision")
    assert decisions == [{"rating": result.rating}]
    assert result.rating in RATINGS
    last_decision_text = max(i for i, (kind, data) in enumerate(events.events)
                             if kind == "section" and data["key"] == "final_decision")
    assert last_decision_text < types.index("decision") < position[("Portfolio Manager", "completed")] + 2


@pytest.mark.parametrize("ticker", TICKERS)
def test_every_section_is_written_and_only_ever_grows(ctx, events, ticker):
    result = replay(ctx, events, ticker)

    assert list(result.sections) == SECTION_KEYS
    written = {}
    order = []
    for data in events.of("section"):
        section = SECTION_BY_KEY[data["key"]]
        assert (data["title"], data["agent"]) == (section.title, section.agent)
        previous = written.get(data["key"], "")
        assert data["content"].startswith(previous) and len(data["content"]) > len(previous)
        written[data["key"]] = data["content"]
        if data["key"] not in order:
            order.append(data["key"])
    assert written == result.sections
    assert all(text.strip() for text in written.values())
    # After the analysts, sections open in reading order.
    assert order[4:] == SECTION_KEYS[4:]
    assert sorted(order[:4]) == sorted(SECTION_KEYS[:4])
    # A report is revealed in several steps, not dropped in whole.
    steps = Counter(data["key"] for data in events.of("section"))
    assert all(steps[key] >= 5 for key in [*SECTION_KEYS[:4], "final_decision"]), steps


@pytest.mark.parametrize("ticker", TICKERS)
def test_a_section_is_being_written_while_its_author_is_at_work(ctx, events, ticker):
    replay(ctx, events, ticker)
    status = {}
    for kind, data in events.events:
        if kind == "agent.status":
            status[data["agent"]] = data["status"]
        elif kind == "section":
            assert status[data["agent"]] == "in_progress"
        elif kind == "message" and data["kind"] in ("agent", "tool_result"):
            assert status[data["agent"]] == "in_progress"


def test_the_analysts_work_side_by_side(ctx, events):
    replay(ctx, events)
    authors = [data["agent"] for data in events.of("section") if data["key"] in ANALYST_SECTION.values()]
    switches = sum(1 for earlier, later in zip(authors, authors[1:]) if earlier != later)
    assert switches > 12, "analyst reports grow in turns, not one after the other"


@pytest.mark.parametrize("ticker", TICKERS)
def test_tool_calls_mirror_the_engines_own_tools(ctx, events, ticker):
    from tradingagents.graph.analyst_execution import ANALYST_NODE_SPECS

    owner = {tool.name: spec.agent_node for spec in ANALYST_NODE_SPECS.values() for tool in spec.tools}
    arguments = {
        tool.name: set(tool.tool_call_schema.model_json_schema().get("properties", {}))
        for spec in ANALYST_NODE_SPECS.values() for tool in spec.tools
    }
    replay(ctx, events, ticker)

    calls = 0
    for index, (kind, data) in enumerate(events.events):
        if kind != "tool.call":
            continue
        calls += 1
        assert data["name"] in owner
        assert set(data["args"]) <= arguments[data["name"]], data
        answer_kind, answer = events.events[index + 1]
        assert answer_kind == "message" and answer["kind"] == "tool_result"
        assert answer["agent"] == owner[data["name"]]
        assert 0 < len(answer["content"]) <= TOOL_RESULT_MAX_CHARS
    assert calls == len(events.messages("tool_result")) == 14
    assert not [m for m in events.messages("tool_result") if m["agent"] == "Sentiment Analyst"]


@pytest.mark.parametrize("ticker", TICKERS)
def test_messages_are_attributed_and_short(ctx, events, ticker):
    result = replay(ctx, events, ticker)
    spoken = events.messages("agent")
    assert {message["agent"] for message in spoken} == set(AGENTS)
    for message in events.of("message"):
        assert set(message) == {"kind", "agent", "content"}
        assert 0 < len(message["content"]) <= MESSAGE_MAX_CHARS
    final = [m for m in spoken if m["agent"] == "Portfolio Manager"][-1]["content"]
    assert result.sections["final_decision"].startswith(final.rstrip("…"))


@pytest.mark.parametrize("ticker", TICKERS)
def test_a_replay_costs_nothing_and_counts_what_it_replayed(ctx, events, ticker):
    result = replay(ctx, events, ticker)
    reports = events.of("stats")

    assert reports, "at least the final stats"
    for stats in reports:
        assert set(stats) == STATS_KEYS
        assert (stats["tokens_in"], stats["tokens_out"], stats["est_cost_usd"]) == (0, 0, 0.0)
    assert result.stats == {**reports[-1], "by_model": {}}
    assert result.stats["tool_calls"] == len(events.of("tool.call"))
    assert result.stats["llm_calls"] >= len(AGENTS)
    script = build_script(build_analysis(ticker, date(2026, 12, 17)), ANALYSTS)
    assert replay_counts(script) == (result.stats["llm_calls"], result.stats["tool_calls"])


def test_two_replays_of_the_same_request_are_identical(ctx):
    def run():
        seen = []
        result = DemoEngine(ctx).run(sample_request(), lambda kind, data: seen.append((kind, data)), lambda: False)
        return [event for event in seen if event[0] != "stats"], result.rating, result.sections

    assert run() == run()


# -- speed and cancellation ---------------------------------------------------


def test_speed_zero_plays_without_waiting(tmp_path, events, clock):
    ctx = EngineContext(data_dir=str(tmp_path), demo_speed=0.0)
    DemoEngine(ctx, clock=clock, sleep=clock.sleep).run(sample_request(), events, lambda: False)

    assert clock.sleeps == 0 and clock.now == 0.0
    assert len(events.of("stats")) == 1
    assert events.of("stats")[0]["elapsed_s"] == 0.0


@pytest.mark.parametrize("ticker", TICKERS)
def test_at_recorded_speed_a_replay_takes_about_a_minute(tmp_path, clock, ticker):
    ctx = EngineContext(data_dir=str(tmp_path), demo_speed=1.0)
    timeline = []
    result = DemoEngine(ctx, clock=clock, sleep=clock.sleep).run(
        sample_request(ticker), lambda kind, data: timeline.append((clock.now, kind, data)), lambda: False
    )

    assert 45.0 <= clock.now <= 60.0
    assert clock.now == pytest.approx(REPLAY_SECONDS)
    assert result.stats["elapsed_s"] == pytest.approx(REPLAY_SECONDS, abs=0.1)

    # Stats tick about once a second and never run backwards.
    stats = [(at, data) for at, kind, data in timeline if kind == "stats"]
    assert 40 <= len(stats) <= 60
    for (earlier_at, earlier), (later_at, later) in zip(stats, stats[1:]):
        assert later_at - earlier_at >= 0.99 or later is stats[-1][1]
        assert later["elapsed_s"] >= earlier["elapsed_s"]
        assert later["llm_calls"] >= earlier["llm_calls"] and later["tool_calls"] >= earlier["tool_calls"]

    # The pace is believable: no long silences, the analysts take the larger
    # part of the run, and the decision comes at the very end.
    moments = [at for at, kind, _ in timeline if kind != "stats"]
    assert max(later - earlier for earlier, later in zip(moments, moments[1:])) <= 2.5
    analysts_done = max(at for at, kind, data in timeline
                        if kind == "agent.status" and data["team"] == "Analyst Team" and data["status"] == "completed")
    assert 20.0 <= analysts_done <= 40.0
    assert next(at for at, kind, _ in timeline if kind == "decision") >= 45.0


@pytest.mark.parametrize(
    ("speed", "seconds"),
    [(0.5, 26.0), (2.0, 104.0), (1000.0, 1040.0), (-3.0, 0.0), (float("nan"), 52.0), (float("inf"), 52.0)],
)
def test_pauses_scale_with_the_speed_setting(tmp_path, clock, speed, seconds):
    ctx = EngineContext(data_dir=str(tmp_path), demo_speed=speed)
    DemoEngine(ctx, clock=clock, sleep=clock.sleep).run(sample_request(), lambda kind, data: None, lambda: False)
    assert clock.now == pytest.approx(seconds)


def test_a_small_selection_still_plays_without_long_silences(tmp_path, clock):
    ctx = EngineContext(data_dir=str(tmp_path), demo_speed=1.0)
    moments = []
    DemoEngine(ctx, clock=clock, sleep=clock.sleep).run(
        sample_request(analysts=("social",)),
        lambda kind, data: moments.append(clock.now) if kind != "stats" else None,
        lambda: False,
    )
    assert clock.now == pytest.approx(REPLAY_SECONDS)
    assert max(later - earlier for earlier, later in zip(moments, moments[1:])) <= 5.0


def test_a_run_cancelled_before_it_starts_emits_nothing(ctx, events):
    with pytest.raises(RunCancelled):
        DemoEngine(ctx).run(sample_request(), events, lambda: True)
    assert events.events == []


def test_cancelling_between_steps_stops_an_instant_replay(ctx, events):
    checks = []

    def should_cancel() -> bool:
        checks.append(len(events.events))
        return len(events.events) >= 40

    with pytest.raises(RunCancelled):
        DemoEngine(ctx).run(sample_request(), events, should_cancel)
    assert len(events.events) == 40
    assert "decision" not in events.types
    assert len(checks) >= 40, "the check runs before every step"


def test_cancelling_during_a_pause_takes_effect_within_a_moment(tmp_path, events, clock):
    ctx = EngineContext(data_dir=str(tmp_path), demo_speed=20.0)
    with pytest.raises(RunCancelled):
        DemoEngine(ctx, clock=clock, sleep=clock.sleep).run(sample_request(), events, lambda: clock.now >= 30.0)
    assert 30.0 <= clock.now <= 30.25
    assert "decision" not in events.types
    assert events.statuses("Portfolio Manager") == ["pending"]


# -- what a request changes ---------------------------------------------------


@pytest.mark.parametrize("chosen", [("market",), ("social", "fundamentals"), ("news", "market", "social")])
def test_only_the_selected_analysts_take_part(ctx, events, chosen):
    result = replay(ctx, events, analysts=chosen)
    selected = [a for a in ANALYSTS if a in chosen]
    left_out = [a for a in ANALYSTS if a not in chosen]

    for analyst in selected:
        assert events.statuses(ANALYST_AGENT[analyst]) == ["pending", "in_progress", "completed"]
        assert ANALYST_SECTION[analyst] in result.sections
    for analyst in left_out:
        assert events.statuses(ANALYST_AGENT[analyst]) == []
        assert ANALYST_SECTION[analyst] not in result.sections
        assert not [m for m in events.of("message") if m["agent"] == ANALYST_AGENT[analyst]]
    assert {data["key"] for data in events.of("section")} == set(result.sections)
    assert list(result.sections) == [key for key in SECTION_KEYS if key in result.sections]
    assert len(result.sections) == 8 + len(selected)

    notes = [m["content"] for m in events.messages("system")]
    assert len(notes) == 2 and "recorded with all four analysts" in notes[1]
    assert events.types[:2] == ["message", "message"]


def test_the_analyst_order_of_a_request_does_not_matter(ctx):
    def sections(analysts):
        return DemoEngine(ctx).run(sample_request(analysts=analysts), lambda kind, data: None, lambda: False).sections

    assert sections(("news", "market")) == sections(("market", "news"))


def test_another_output_language_is_answered_in_english_with_a_note(ctx, events):
    german = replay(ctx, events, output_language="German")
    notes = [m["content"] for m in events.messages("system")]
    assert notes[1] == "Sample analyses are written in English only."

    plain = DemoEngine(ctx).run(sample_request(output_language=" english "), lambda kind, data: None, lambda: False)
    assert plain.sections == german.sections


def test_depth_does_not_change_a_recording(ctx):
    def run(depth):
        return DemoEngine(ctx).run(sample_request(depth=depth), lambda kind, data: None, lambda: False)

    assert run(1).sections == run(5).sections


def test_the_ticker_is_read_leniently(ctx, events):
    result = replay(ctx, events, " nwr.demo ")
    assert "Northwind Robotics" in result.sections["market_report"]


@pytest.mark.parametrize(
    ("changes", "code", "fragment"),
    [
        ({"ticker": "XYZ.DEMO"}, "data_unavailable", "XYZ.DEMO is not a sample ticker. Sample runs are available for: NWR.DEMO, HLX.DEMO, ORB.DEMO."),
        ({"ticker": "MKT.DEMO"}, "data_unavailable", "is not a sample ticker"),
        ({"ticker": "NVDA", "demo": True}, "data_unavailable", "NVDA is not a sample ticker"),
        ({"ticker": ""}, "data_unavailable", "This ticker is not a sample ticker"),
        ({"trade_date": "yesterday"}, "invalid_request", "YYYY-MM-DD"),
        ({"trade_date": "20261217"}, "invalid_request", "YYYY-MM-DD"),
        ({"trade_date": "1998-06-01"}, "data_unavailable", "prices from 1999 to 2199"),
        ({"trade_date": "2200-01-03"}, "data_unavailable", "prices from 1999 to 2199"),
        ({"analysts": ()}, "invalid_request", "Choose at least one analyst."),
        ({"analysts": ("astrology",)}, "invalid_request", "Choose at least one analyst."),
    ],
)
def test_requests_the_sample_engine_cannot_serve_are_refused(ctx, events, changes, code, fragment):
    with pytest.raises(EngineError) as caught:
        DemoEngine(ctx).run(sample_request(**changes), events, lambda: False)
    assert caught.value.code == code
    assert fragment in caught.value.message
    assert events.events == []


def test_the_first_and_the_last_day_of_the_sample_market_can_be_analysed(ctx, events):
    first = demo_market.first_analysis_day()
    assert first == date(1999, 1, 4)
    for day in (first, demo_market.LAST_DAY):
        result = DemoEngine(ctx).run(sample_request(trade_date=day.isoformat()), events, lambda: False)
        assert result.rating in RATINGS


def test_a_weekend_date_is_analysed_on_the_last_close_before_it(ctx):
    saturday = build_analysis("NWR.DEMO", date(2026, 12, 12))
    friday = build_analysis("NWR.DEMO", date(2026, 12, 11))
    assert saturday.rating == friday.rating
    assert saturday.sections["bull_case"] == friday.sections["bull_case"]


# -- the sample texts ----------------------------------------------------------


def test_the_sample_tickers_are_marked_fictional():
    listed = engine.demo_tickers()
    assert [entry["ticker"] for entry in listed] == list(TICKERS)
    for entry in listed:
        assert set(entry) == {"ticker", "name"}
        assert entry["name"].endswith(" (fictional)")
    assert listed[0]["name"] == "Northwind Robotics (fictional)"


WRITTEN_VIEWS = [(ticker, stance) for ticker in TICKERS for stance in COMPANIES[ticker].stances]


def test_each_company_is_argued_the_ways_its_story_allows():
    assert WRITTEN_VIEWS == [
        ("NWR.DEMO", BULLISH), ("NWR.DEMO", NEUTRAL),
        ("HLX.DEMO", BEARISH), ("HLX.DEMO", NEUTRAL),
        ("ORB.DEMO", BULLISH), ("ORB.DEMO", NEUTRAL), ("ORB.DEMO", BEARISH),
    ]


@pytest.mark.parametrize(("ticker", "stance"), WRITTEN_VIEWS)
def test_every_written_view_says_it_is_a_sample_about_a_fictional_company(ticker, stance):
    company = COMPANIES[ticker]
    for day in MANY_DAYS[:6]:
        analysis = build_analysis(ticker, day, stance)
        assert list(analysis.sections) == SECTION_KEYS
        for key in ANALYST_SECTION.values():
            first_line = analysis.sections[key].splitlines()[0]
            assert first_line.startswith("> Sample report.")
            assert "fictional company" in first_line and "Not investment advice" in first_line
            assert company.name in first_line and ticker in first_line

        decision = analysis.sections["final_decision"].splitlines()
        assert decision[0] == f"**Rating:** {analysis.rating.capitalize()}"
        assert decision[1] == ""
        assert decision[2].startswith("*Sample decision about a fictional company")
        assert "Not investment advice" in decision[2]

        for key, text in analysis.sections.items():
            assert "{" not in text and "}" not in text, key
            assert "nan" not in text.lower().split() and "$-" not in text, key


@pytest.mark.parametrize("ticker", TICKERS)
def test_the_rating_line_reads_the_way_the_engine_reads_a_decision(ticker):
    from tradingagents.agents.rating import extract_rating

    seen = set()
    for stance in COMPANIES[ticker].stances:
        for day in MANY_DAYS:
            analysis = build_analysis(ticker, day, stance)
            read = extract_rating(analysis.sections["final_decision"])
            assert read is not None and normalize_rating(read) == analysis.rating
            seen.add(analysis.rating)
    expected = {
        "NWR.DEMO": {"BUY", "OVERWEIGHT", "HOLD"},
        "HLX.DEMO": {"SELL", "UNDERWEIGHT", "HOLD"},
        "ORB.DEMO": set(RATINGS),
    }[ticker]
    assert seen == expected


@pytest.mark.parametrize("ticker", TICKERS)
def test_a_decision_and_its_plan_agree_with_the_rating(ticker):
    for stance in COMPANIES[ticker].stances:
        for day in MANY_DAYS[:8]:
            analysis = build_analysis(ticker, day, stance)
            plan = analysis.sections["trader_plan"]
            verdict = analysis.sections["research_decision"]
            if analysis.rating in BULLISH_RATINGS:
                assert "**BUY**" in plan and "**Recommendation**: " in verdict
            elif analysis.rating in BEARISH_RATINGS:
                assert "**SELL**" in plan
            else:
                assert "**HOLD**" in plan
            assert plan.rstrip().splitlines()[-1].startswith("FINAL TRANSACTION PROPOSAL: **")


def test_the_flagship_reports_have_the_length_of_real_ones():
    for stance in COMPANIES["NWR.DEMO"].stances:
        for day in MANY_DAYS:
            analysis = build_analysis("NWR.DEMO", day, stance)
            for key in ANALYST_SECTION.values():
                assert 250 <= words(analysis.sections[key]) <= 450, (key, day, words(analysis.sections[key]))


@pytest.mark.parametrize("ticker", ["HLX.DEMO", "ORB.DEMO"])
def test_the_other_companies_get_shorter_but_complete_reports(ticker):
    for stance in COMPANIES[ticker].stances:
        for day in MANY_DAYS[:8]:
            analysis = build_analysis(ticker, day, stance)
            for key in ANALYST_SECTION.values():
                assert 150 <= words(analysis.sections[key]) <= 450, (key, day)
            for key in SECTION_KEYS[4:]:
                assert words(analysis.sections[key]) >= 40, (key, day)


@pytest.mark.parametrize("ticker", TICKERS)
def test_analyst_reports_carry_a_table_and_concrete_figures(ticker):
    analysis = build_analysis(ticker, date(2026, 12, 17))
    for key in ANALYST_SECTION.values():
        report = analysis.sections[key]
        assert "\n|---" in report, key
        assert sum(character.isdigit() for character in report) >= 15, key


@pytest.mark.parametrize("ticker", TICKERS)
def test_the_debate_is_a_clash_and_the_risk_desk_has_three_temperaments(ticker):
    analysis = build_analysis(ticker, date(2026, 12, 17))
    bull, bear = analysis.sections["bull_case"], analysis.sections["bear_case"]
    assert bull.startswith("#### Round 1\n\n") and bear.startswith("#### Round 1\n\n")
    assert bull != bear and words(bull) >= 100 and words(bear) >= 100
    # The bull opens; the bear answers the bull's argument, not the air.
    assert "bull" in analysis.turns["bear_case"][0].lower()
    assert len(analysis.turns["bull_case"]) == len(analysis.turns["bear_case"])

    risk = [analysis.sections[key] for key in ("risk_aggressive", "risk_conservative", "risk_neutral")]
    assert len(set(risk)) == 3
    assert all(words(text) >= 40 for text in risk)


def test_the_flagship_debate_runs_two_rounds():
    analysis = build_analysis("NWR.DEMO", date(2026, 12, 17))
    assert len(analysis.turns["bull_case"]) == 2
    assert "#### Round 2\n\n" in analysis.sections["bull_case"]
    assert "#### Round 2\n\n" in analysis.sections["bear_case"]
    # In the second round each side takes on what the other said in the first.
    assert "bear" in analysis.turns["bull_case"][1].lower()
    assert "bull" in analysis.turns["bear_case"][1].lower()


def test_the_market_report_quotes_the_simulated_prices(ctx):
    day = date(2026, 12, 17)
    report = build_analysis("NWR.DEMO", day).sections["market_report"]
    (_, close), = engine.demo_prices("NWR.DEMO", day, day)
    assert f"${close:,.2f}" in report
    figures = demo_market.technicals("NWR.DEMO", day)
    assert f"${figures['sma_50']:,.2f}" in report and f"${figures['sma_200']:,.2f}" in report


def test_the_default_view_is_tempered_by_an_extreme_price():
    calm = {"close": 100.0, "sma_50": 100.0, "rsi_14": 50.0}
    stretched = {"close": 100.0, "sma_50": 100.0, "rsi_14": 74.0}
    far_above = {"close": 112.0, "sma_50": 100.0, "rsi_14": 60.0}
    washed_out = {"close": 100.0, "sma_50": 100.0, "rsi_14": 26.0}
    far_below = {"close": 89.0, "sma_50": 100.0, "rsi_14": 40.0}
    northwind, halden, orrery = (COMPANIES[ticker] for ticker in TICKERS)

    assert [default_stance(northwind, t) for t in (calm, stretched, far_above, washed_out)] == [BULLISH, NEUTRAL, NEUTRAL, BULLISH]
    assert [default_stance(halden, t) for t in (calm, washed_out, far_below, stretched)] == [BEARISH, NEUTRAL, NEUTRAL, BEARISH]
    assert [default_stance(orrery, t) for t in (calm, washed_out, far_below, stretched, far_above)] == [NEUTRAL, BULLISH, BULLISH, BEARISH, BEARISH]


def test_growth_reveals_a_text_piece_by_piece():
    text = (
        "> A notice.\n\n### Heading\nFirst paragraph.\n\n- item one\n- item two\n\n"
        "| A | B |\n|---|---|\n| 1 | 2 |\n\nLast paragraph."
    )
    pieces = growth(text)
    assert pieces[-1] == text
    assert all(later.startswith(earlier) and len(later) > len(earlier) for earlier, later in zip(pieces, pieces[1:]))
    # Headings and quoted notices appear with the text under them; a table appears whole.
    assert not any(piece.endswith(("### Heading", "> A notice.", "|---|---|", "| A | B |")) for piece in pieces)
    assert [piece.rsplit("\n", 1)[-1] for piece in pieces] == [
        "First paragraph.", "- item one", "- item two", "| 1 | 2 |", "Last paragraph.",
    ]

    long_paragraph = " ".join(f"Sentence number {n} has exactly seven words here." for n in range(30))
    steps = growth(long_paragraph)
    assert len(steps) >= 4 and steps[-1] == long_paragraph
    assert all(step.endswith(".") for step in steps)
    assert growth("One line.") == ["One line."]
    assert growth("") == [""]


# -- the simulated market ------------------------------------------------------


def test_prices_are_weekday_closes_in_date_order():
    rows = engine.demo_prices("NWR.DEMO", date(2026, 9, 1), date(2026, 12, 18))
    days = [date.fromisoformat(day) for day, _ in rows]

    assert days[0] == date(2026, 9, 1) and days[-1] == date(2026, 12, 18)
    assert days == sorted(set(days))
    assert all(day.weekday() < 5 for day in days)
    assert len(days) == 79
    assert all(isinstance(day, str) and isinstance(close, float) and close > 0 for day, close in rows)
    assert all(round(close, 2) == close for _, close in rows)


@pytest.mark.parametrize("ticker", [*TICKERS, "MKT.DEMO"])
def test_a_close_does_not_depend_on_the_range_asked_for(ticker):
    whole = dict(engine.demo_prices(ticker, date(2020, 1, 1), date(2026, 12, 18)))
    assert len(whole) > 1800
    for start, end in [
        (date(2026, 12, 17), date(2026, 12, 17)),
        (date(2024, 2, 26), date(2024, 3, 8)),
        (date(2020, 1, 1), date(2020, 1, 10)),
        (date(2023, 7, 1), date(2026, 12, 18)),
    ]:
        part = engine.demo_prices(ticker, start, end)
        assert part and all(whole[day] == close for day, close in part)
    assert engine.demo_prices(ticker.lower(), date(2026, 12, 14), date(2026, 12, 18)) == engine.demo_prices(
        ticker, date(2026, 12, 14), date(2026, 12, 18)
    )


def test_the_simulated_closes_do_not_change_between_versions():
    # Seeded sample runs are scored against these numbers, so they are part of
    # what a stored sample workspace depends on.
    assert engine.demo_prices("NWR.DEMO", date(2026, 12, 14), date(2026, 12, 18)) == PINNED_NWR
    assert engine.demo_prices("MKT.DEMO", date(2026, 12, 14), date(2026, 12, 18)) == PINNED_MKT


def test_ranges_without_sessions_and_unknown_tickers_give_nothing():
    assert engine.demo_prices("NVDA", date(2026, 12, 1), date(2026, 12, 18)) == []
    assert engine.demo_prices("XYZ.DEMO", date(2026, 12, 1), date(2026, 12, 18)) == []
    assert engine.demo_prices("NWR.DEMO", date(2026, 12, 18), date(2026, 12, 1)) == []
    assert engine.demo_prices("NWR.DEMO", date(2026, 12, 12), date(2026, 12, 13)) == []   # a weekend
    assert engine.demo_prices("NWR.DEMO", date(1990, 1, 1), date(1997, 12, 31)) == []
    assert engine.demo_prices("NWR.DEMO", date(2200, 1, 1), date(2200, 12, 31)) == []
    early = engine.demo_prices("NWR.DEMO", date(1990, 1, 1), date(1998, 1, 9))
    assert [day for day, _ in early] == ["1998-01-05", "1998-01-06", "1998-01-07", "1998-01-08", "1998-01-09"]
    assert engine.demo_prices("NWR.DEMO", date(2199, 12, 30), date(2300, 1, 1))[-1][0] == "2199-12-31"


@pytest.mark.parametrize(("ticker", "low", "high"), [
    ("NWR.DEMO", 40.0, 300.0), ("HLX.DEMO", 18.0, 95.0), ("ORB.DEMO", 25.0, 80.0), ("MKT.DEMO", 3500.0, 10000.0),
])
def test_prices_stay_in_a_believable_band_and_do_not_drift(ticker, low, high):
    rows = engine.demo_prices(ticker, date(1998, 1, 5), date(2060, 12, 31))
    closes = [close for _, close in rows]
    assert low < min(closes) and max(closes) < high

    moves = [later / earlier - 1.0 for earlier, later in zip(closes, closes[1:])]
    assert max(abs(move) for move in moves) < 0.25
    volatility = math.sqrt(sum(move * move for move in moves) / len(moves) * 260) * 100
    assert 10.0 < volatility < 50.0

    # The same level decades apart: a sample company's fixed financials stay in proportion.
    decade = 2600
    averages = [sum(closes[i:i + decade]) / decade for i in range(0, len(closes) - decade, decade)]
    assert max(averages) / min(averages) < 1.25


def test_the_shares_move_with_the_sample_index_but_not_in_lockstep():
    def returns(ticker):
        closes = [close for _, close in engine.demo_prices(ticker, date(2015, 1, 1), date(2026, 12, 18))]
        return [later / earlier - 1.0 for earlier, later in zip(closes, closes[1:])]

    market = returns("MKT.DEMO")
    for ticker in TICKERS:
        own = returns(ticker)
        mean_own, mean_market = sum(own) / len(own), sum(market) / len(market)
        covariance = sum((a - mean_own) * (b - mean_market) for a, b in zip(own, market))
        correlation = covariance / math.sqrt(
            sum((a - mean_own) ** 2 for a in own) * sum((b - mean_market) ** 2 for b in market)
        )
        assert 0.25 < correlation < 0.85, ticker


# -- the sample history --------------------------------------------------------


def outcome(entry, today: date):
    """Score one call by the contract's rule; ``None`` while it is still pending.

    Entry at the first close after the trade date, exit a holding period of
    sessions later, today's session never used, against the sample index.
    """
    after = date.fromisoformat(entry["trade_date"]) + timedelta(days=1)
    yesterday = today - timedelta(days=1)

    def window_return(ticker):
        closes = [close for _, close in engine.demo_prices(ticker, after, yesterday)]
        if len(closes) <= HOLDING_PERIOD_DAYS:
            return None
        return closes[HOLDING_PERIOD_DAYS] / closes[0] - 1.0

    own, index = window_return(entry["ticker"]), window_return("MKT.DEMO")
    if own is None or index is None:
        return None
    excess = own - index
    if entry["rating"] in BULLISH_RATINGS:
        return "hit" if excess > 0 else "miss", excess
    if entry["rating"] in BEARISH_RATINGS:
        return "hit" if excess < 0 else "miss", -excess
    return "neutral", 0.0


def test_the_history_is_two_dozen_completed_calls_from_the_last_three_months():
    history = engine.demo_history(TODAY)

    assert len(history) == 24
    days = [date.fromisoformat(entry["trade_date"]) for entry in history]
    assert days == sorted(days), "oldest first"
    assert all(day.weekday() < 5 for day in days)
    assert all(TODAY - timedelta(days=92) <= day < TODAY for day in days)
    assert days[-1] >= TODAY - timedelta(days=5)
    assert days[-1] - days[0] >= timedelta(days=75)
    assert len({(entry["ticker"], entry["trade_date"]) for entry in history}) == 24
    assert Counter(entry["ticker"] for entry in history) == {ticker: 8 for ticker in TICKERS}


def test_every_history_entry_is_a_complete_run():
    for entry in engine.demo_history(TODAY):
        assert set(entry) == {"ticker", "trade_date", "created_at", "rating", "sections", "stats"}
        assert entry["rating"] in RATINGS

        created = datetime.fromisoformat(entry["created_at"].replace("Z", "+00:00"))
        assert entry["created_at"].endswith("Z") and created.utcoffset() == timedelta(0)
        assert created.date().isoformat() == entry["trade_date"]
        assert 13 <= created.hour <= 20

        assert list(entry["sections"]) == SECTION_KEYS
        assert all(text.strip() for text in entry["sections"].values())
        decision = entry["sections"]["final_decision"]
        assert decision.startswith(f"**Rating:** {entry['rating'].capitalize()}\n")
        assert "fictional company" in decision
        assert COMPANIES[entry["ticker"]].name in entry["sections"]["market_report"]

        stats = entry["stats"]
        assert set(stats) == STATS_KEYS
        assert (stats["tokens_in"], stats["tokens_out"], stats["est_cost_usd"]) == (0, 0, 0.0)
        assert stats["llm_calls"] >= 12 and stats["tool_calls"] == 14
        assert 45.0 <= stats["elapsed_s"] <= 60.0


def test_the_history_is_the_same_every_time_for_a_given_day():
    assert engine.demo_history(TODAY) == engine.demo_history(TODAY)
    # A weekend and the Monday after it look back on the same closes.
    assert engine.demo_history(date(2026, 12, 12)) == engine.demo_history(date(2026, 12, 14))
    other = engine.demo_history(TODAY - timedelta(days=40))
    assert [e["trade_date"] for e in other] != [e["trade_date"] for e in engine.demo_history(TODAY)]


def test_a_history_entry_matches_the_report_a_run_on_that_day_shows():
    for entry in engine.demo_history(TODAY)[::5]:
        day = date.fromisoformat(entry["trade_date"])
        fresh = build_analysis(entry["ticker"], day)
        assert entry["sections"]["market_report"] == fresh.sections["market_report"]
        assert entry["sections"]["fundamentals_report"] == fresh.sections["fundamentals_report"]


SEEDING_DAYS = [TODAY, date(2026, 12, 19), date(2026, 12, 20), date(2027, 1, 1)] + [
    date(2026, 1, 5) + timedelta(days=41 * n) for n in range(30)
]


@pytest.mark.parametrize("today", SEEDING_DAYS, ids=lambda day: day.isoformat())
def test_the_sample_track_record_is_honest(today):
    history = engine.demo_history(today)
    scored = [outcome(entry, today) for entry in history]
    kinds = Counter(result[0] for result in scored if result is not None)
    directional = kinds["hit"] + kinds["miss"]

    assert len(history) == 24
    assert directional >= 10
    hit_rate = kinds["hit"] / directional
    assert 0.40 <= hit_rate <= 0.70, hit_rate
    assert kinds["miss"] >= 4, "clear misses are part of the record"
    assert sum(1 for entry in history if entry["rating"] == "HOLD") >= 4, "several holds"
    assert sum(1 for entry in history if entry["rating"] in BULLISH_RATINGS) >= 3
    assert sum(1 for entry in history if entry["rating"] in BEARISH_RATINGS) >= 3
    # The newest calls have not run their holding period yet.
    assert 1 <= sum(1 for result in scored if result is None) <= 3

    # Not a money machine: per call, the edge over the index is small either way.
    edges = [result[1] for result in scored if result is not None and result[0] in ("hit", "miss")]
    assert abs(sum(edges) / len(edges)) < 0.04
    assert min(edges) < -0.01, "at least one miss that cost something"


def test_the_history_copes_with_the_edges_of_the_sample_market():
    assert engine.demo_history(date(1990, 1, 1)) == []
    assert engine.demo_history(date(1999, 1, 4)) == []
    early = engine.demo_history(date(1999, 2, 1))
    assert 0 < len(early) < 24
    assert min(entry["trade_date"] for entry in early) >= "1999-01-04"
    late = engine.demo_history(date(2300, 1, 1))
    assert len(late) == 24 and late[-1]["trade_date"] <= "2199-12-31"

