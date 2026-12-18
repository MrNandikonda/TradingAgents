"""The pure translator, driven with hand-built ``(messages, state)`` pairs."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import pytest

from counterthesis.contracts import AGENT_STATUSES, AGENTS, ANALYSTS, MESSAGE_MAX_CHARS, TOOL_RESULT_MAX_CHARS
from counterthesis.engine.translate import StreamTranslator, clean_turn, clip, message_text, render_rounds

TOOL_AGENTS = {"get_stock_data": "Market Analyst", "get_news": "News Analyst", "get_fundamentals": "Fundamentals Analyst"}
REPORTS = {
    "market": ("market_report", "Market Analyst"),
    "social": ("sentiment_report", "Sentiment Analyst"),
    "news": ("news_report", "News Analyst"),
    "fundamentals": ("fundamentals_report", "Fundamentals Analyst"),
}


class Message:
    """The attributes of a LangChain message the translator reads."""

    def __init__(self, kind: str, content: Any = "", id: Optional[str] = None, **extra: Any) -> None:
        self.type = kind
        self.content = content
        self.id = id
        self.tool_calls = extra.get("tool_calls", [])
        self.name = extra.get("name")
        self.tool_call_id = extra.get("tool_call_id")


def full_state(**changes: Any) -> Dict[str, Any]:
    state: Dict[str, Any] = {
        "investment_debate_state": {"bull_history": "", "bear_history": "", "count": 0},
        "risk_debate_state": {"aggressive_history": "", "conservative_history": "", "neutral_history": "", "count": 0},
        "market_report": "",
        "sentiment_report": "",
        "news_report": "",
        "fundamentals_report": "",
        "investment_plan": "",
        "trader_investment_plan": "",
        "final_trade_decision": "",
    }
    state.update(changes)
    return state


def play(translator: StreamTranslator, analysts: tuple, depth: int) -> Dict[str, Any]:
    """Feed the pairs of a whole run, shaped as the engine's stream shapes them."""
    seed = Message("human", "NVDA", id="seed")
    translator.start()
    translator.feed([seed], full_state())
    state = full_state()
    for analyst in analysts:
        key, agent = REPORTS[analyst]
        tool = next((name for name, owner in TOOL_AGENTS.items() if owner == agent), None)
        if tool:
            call = {"name": tool, "args": {"curr_date": "2026-12-17"}, "id": f"call-{analyst}"}
            translator.feed([Message("ai", "", id=f"{analyst}-ask", tool_calls=[call])], None)
            translator.feed([Message("tool", f"{tool} rows", id=f"{analyst}-rows", name=tool, tool_call_id=call["id"])], None)
        report = f"{agent} report"
        translator.feed([Message("ai", report, id=f"{analyst}-report")], {key: report})
        state[key] = report
    translator.feed([seed], dict(state))

    bull = bear = ""
    for round_number in range(1, depth + 1):
        bull += f"\nBull Analyst: bull point {round_number}"
        state["investment_debate_state"] = {"bull_history": bull, "bear_history": bear, "count": 2 * round_number - 1}
        translator.feed([seed], dict(state))
        bear += f"\nBear Analyst: bear point {round_number}"
        state["investment_debate_state"] = {"bull_history": bull, "bear_history": bear, "count": 2 * round_number}
        translator.feed([seed], dict(state))
    state["investment_plan"] = "**Recommendation**: Buy"
    translator.feed([seed], dict(state))
    state["trader_investment_plan"] = "Trader plan"
    trader = Message("ai", "Trader plan", id="trader")
    translator.feed([seed, trader], dict(state))

    histories = {"aggressive_history": "", "conservative_history": "", "neutral_history": ""}
    count = 0
    for round_number in range(1, depth + 1):
        for name, label in (("aggressive", "Aggressive Analyst"), ("conservative", "Conservative Analyst"), ("neutral", "Neutral Analyst")):
            histories[f"{name}_history"] += f"\n{label}: {name} view {round_number}"
            count += 1
            state["risk_debate_state"] = {**histories, "count": count}
            translator.feed([seed, trader], dict(state))
    state["final_trade_decision"] = "**Rating**: Buy"
    translator.feed([seed, trader], dict(state))
    translator.finish()
    return state


def test_start_announces_everyone_then_puts_the_analysts_to_work(events):
    translator = StreamTranslator(ANALYSTS, 1, events)
    translator.start()

    statuses = events.of("agent.status")
    assert [s["agent"] for s in statuses[:12]] == list(AGENTS)
    assert {s["status"] for s in statuses[:12]} == {"pending"}
    assert [(s["agent"], s["status"]) for s in statuses[12:]] == [(agent, "in_progress") for agent in AGENTS[:4]]
    assert statuses[0] == {"agent": "Market Analyst", "team": "Analyst Team", "status": "pending"}
    assert translator.agents == AGENTS


def test_single_round_run_emits_every_section_once_and_in_pipeline_order(events):
    translator = StreamTranslator(ANALYSTS, 1, events, TOOL_AGENTS)
    play(translator, ANALYSTS, depth=1)

    sections = events.of("section")
    assert [s["key"] for s in sections] == [
        "market_report", "sentiment_report", "news_report", "fundamentals_report",
        "bull_case", "bear_case", "research_decision", "trader_plan",
        "risk_aggressive", "risk_conservative", "risk_neutral", "final_decision",
    ]
    assert sections[0] == {
        "key": "market_report", "title": "Market & Technicals", "agent": "Market Analyst", "content": "Market Analyst report",
    }
    assert translator.sections["bull_case"] == "#### Round 1\n\nbull point 1"
    assert translator.sections["risk_neutral"] == "#### Round 1\n\nneutral view 1"
    assert translator.sections["final_decision"] == "**Rating**: Buy"
    for agent in AGENTS:
        assert events.statuses(agent) == list(AGENT_STATUSES)


def test_every_authors_words_reach_the_feed_before_their_section(events):
    translator = StreamTranslator(ANALYSTS, 1, events, TOOL_AGENTS)
    play(translator, ANALYSTS, depth=1)

    said = [(m["agent"], m["content"]) for m in events.messages("agent")]
    assert ("Market Analyst", "Market Analyst report") in said
    assert ("Bull Researcher", "bull point 1") in said
    assert ("Research Manager", "**Recommendation**: Buy") in said
    assert ("Neutral Analyst", "neutral view 1") in said
    assert ("Portfolio Manager", "**Rating**: Buy") in said
    # The Trader's plan is in the engine's own message list: shown once, attributed.
    assert said.count(("Trader", "Trader plan")) == 1
    for key, agent in (("bull_case", "Bull Researcher"), ("final_decision", "Portfolio Manager")):
        section_at = next(i for i, (kind, data) in enumerate(events.events) if kind == "section" and data["key"] == key)
        spoken_at = next(
            i for i, (kind, data) in enumerate(events.events)
            if kind == "message" and data["kind"] == "agent" and data["agent"] == agent
        )
        assert spoken_at < section_at


def test_multi_round_debates_grow_under_round_headings(events):
    translator = StreamTranslator(ANALYSTS, 3, events, TOOL_AGENTS)
    play(translator, ANALYSTS, depth=3)

    bull = [s["content"] for s in events.of("section") if s["key"] == "bull_case"]
    assert bull == [
        "#### Round 1\n\nbull point 1",
        "#### Round 1\n\nbull point 1\n\n#### Round 2\n\nbull point 2",
        "#### Round 1\n\nbull point 1\n\n#### Round 2\n\nbull point 2\n\n#### Round 3\n\nbull point 3",
    ]
    conservative = [s["content"] for s in events.of("section") if s["key"] == "risk_conservative"]
    assert len(conservative) == 3 and conservative[-1].count("#### Round") == 3
    # Debaters stay at work until the debate is over, then finish once.
    assert events.statuses("Bull Researcher") == list(AGENT_STATUSES)
    assert events.statuses("Aggressive Analyst") == list(AGENT_STATUSES)


def test_debaters_finish_only_when_the_last_round_is_over(events):
    translator = StreamTranslator(("market",), 2, events)
    translator.start()
    translator.feed([], full_state())
    translator.feed([], {"market_report": "report"})
    history = "\nBull Analyst: one"
    translator.feed([], full_state(market_report="report", investment_debate_state={"bull_history": history, "bear_history": "", "count": 1}))
    assert events.statuses("Bull Researcher") == ["pending", "in_progress"]
    translator.feed([], full_state(
        market_report="report",
        investment_debate_state={"bull_history": history, "bear_history": "\nBear Analyst: two", "count": 2},
    ))
    assert events.statuses("Bear Researcher") == ["pending", "in_progress"]
    assert events.statuses("Research Manager") == ["pending"]
    translator.feed([], full_state(
        market_report="report",
        investment_debate_state={
            "bull_history": history + "\nBull Analyst: three", "bear_history": "\nBear Analyst: two\nBear Analyst: four", "count": 4,
        },
    ))
    assert events.statuses("Bull Researcher") == list(AGENT_STATUSES)
    assert events.statuses("Research Manager") == ["pending", "in_progress"]


@pytest.mark.parametrize("analysts", [("news",), ("market", "fundamentals"), ("social", "news", "fundamentals")])
def test_a_subset_of_analysts_leaves_the_others_out_entirely(events, analysts):
    translator = StreamTranslator(analysts, 1, events, TOOL_AGENTS)
    state = play(translator, analysts, depth=1)

    left_out = [REPORTS[a] for a in ANALYSTS if a not in analysts]
    for key, agent in left_out:
        assert events.statuses(agent) == []
        assert key not in translator.sections
    assert len(translator.agents) == len(analysts) + 8
    assert [s["key"] for s in events.of("section")][: len(analysts)] == [REPORTS[a][0] for a in ANALYSTS if a in analysts]

    # A report of an analyst that is not part of the run is not a section.
    translator.feed([], {**state, "market_report": "x", "sentiment_report": "y", "news_report": "z", "fundamentals_report": "w"})
    assert all(key not in translator.sections for key, _ in left_out)


def test_statuses_only_move_forward_and_are_emitted_on_change(events):
    translator = StreamTranslator(ANALYSTS, 1, events, TOOL_AGENTS)
    state = play(translator, ANALYSTS, depth=1)
    before = len(events.events)

    # The same state again, a stale earlier state and a late report change nothing.
    translator.feed([], dict(state))
    translator.feed([], full_state())
    translator.feed([Message("ai", "Market Analyst report", id="market-report")], {"market_report": "Market Analyst report"})
    translator.finish()

    assert len(events.events) == before
    order = {status: index for index, status in enumerate(AGENT_STATUSES)}
    for agent in AGENTS:
        seen = [order[status] for status in events.statuses(agent)]
        assert seen == sorted(set(seen))


def test_parallel_analysts_finish_independently(events):
    translator = StreamTranslator(("market", "news"), 1, events, TOOL_AGENTS)
    translator.start()
    translator.feed([Message("human", "NVDA", id="seed")], full_state())
    translator.feed([Message("ai", "", id="m1", tool_calls=[{"name": "get_stock_data", "args": {}, "id": "c1"}])], None)
    translator.feed([Message("ai", "", id="n1", tool_calls=[{"name": "get_news", "args": {}, "id": "c2"}])], None)
    translator.feed([Message("tool", "news rows", id="n2", name="get_news", tool_call_id="c2")], None)
    translator.feed([Message("ai", "news done", id="n3")], {"news_report": "news done"})

    assert events.statuses("News Analyst") == list(AGENT_STATUSES)
    assert events.statuses("Market Analyst") == ["pending", "in_progress"]
    assert events.statuses("Bull Researcher") == ["pending"]

    translator.feed([Message("tool", "price rows", id="m2", name="get_stock_data", tool_call_id="c1")], None)
    translator.feed([Message("ai", "market done", id="m3")], {"market_report": "market done"})

    assert events.statuses("Market Analyst") == list(AGENT_STATUSES)
    assert events.statuses("Bull Researcher") == ["pending", "in_progress"]
    assert [(m["agent"], m["content"]) for m in events.messages("tool_result")] == [
        ("News Analyst", "news rows"), ("Market Analyst", "price rows"),
    ]
    assert [(m["agent"], m["content"]) for m in events.messages("agent")] == [
        ("News Analyst", "news done"), ("Market Analyst", "market done"),
    ]


def test_messages_are_deduplicated_by_id_and_cut_to_the_contract_limits(events):
    translator = StreamTranslator(ANALYSTS, 1, events, TOOL_AGENTS)
    translator.start()
    long_text = "word " * 1000
    ai = Message("ai", long_text, id="a1")
    tool = Message("tool", long_text, id="t1", name="get_news")
    for _ in range(3):
        translator.feed([Message("human", "Continue", id="h1"), Message("system", "rules", id="s1"), ai, tool], None)

    messages = events.of("message")
    assert [m["kind"] for m in messages] == ["agent", "tool_result"]
    assert len(messages[0]["content"]) <= MESSAGE_MAX_CHARS and messages[0]["content"].endswith("…")
    assert len(messages[1]["content"]) <= TOOL_RESULT_MAX_CHARS and messages[1]["content"].endswith("…")

    # Without an id, identical text of the same kind is one message.
    translator.feed([Message("ai", "no id"), Message("ai", "no id")], None)
    assert [m["content"] for m in events.messages("agent")][-1:] == ["no id"]
    assert len(events.messages("agent")) == 2


def test_tool_calls_carry_json_arguments_and_results_find_their_agent(events):
    translator = StreamTranslator(ANALYSTS, 1, events, TOOL_AGENTS)
    translator.start()
    calls = [
        {"name": "get_news", "args": {"dates": ("2026-12-01", "2026-12-17"), "limit": 5, "strict": True, "when": object}, "id": "c1"},
        {"name": "mystery_tool", "args": None, "id": "c2"},
    ]
    translator.feed([Message("ai", [{"type": "text", "text": "Looking it up."}], id="a1", tool_calls=calls)], None)
    translator.feed([Message("tool", "answer", id="t1", tool_call_id="c1")], None)
    translator.feed([Message("tool", "who knows", id="t2", name="mystery_tool", tool_call_id="c9")], None)

    first, second = events.of("tool.call")
    assert first["name"] == "get_news"
    assert first["args"]["dates"] == ["2026-12-01", "2026-12-17"] and first["args"]["limit"] == 5
    assert isinstance(first["args"]["when"], str)
    assert second == {"name": "mystery_tool", "args": {}}
    assert events.messages("agent") == [{"kind": "agent", "agent": "News Analyst", "content": "Looking it up."}]
    assert [m["agent"] for m in events.messages("tool_result")] == ["News Analyst", None]


def test_memory_note_is_shown_once_as_a_system_message(events):
    translator = StreamTranslator(ANALYSTS, 1, events)
    translator.start()
    note = "Two earlier calls on NVDA could not be scored: no prices."
    translator.feed([], full_state(memory_note=note))
    translator.feed([], full_state(memory_note=note))
    translator.feed([], full_state(memory_note=""))

    assert events.messages("system") == [{"kind": "system", "agent": None, "content": note}]


def test_a_rewritten_debate_history_starts_over(events):
    translator = StreamTranslator(ANALYSTS, 2, events)
    translator.start()
    translator.feed([], full_state(investment_debate_state={"bull_history": "\nBull Analyst: first", "bear_history": "", "count": 1}))
    translator.feed([], full_state(investment_debate_state={"bull_history": "Bull Analyst: rewritten", "bear_history": "", "count": 1}))

    assert translator.sections["bull_case"] == "#### Round 1\n\nrewritten"


def test_text_helpers():
    assert clip("short", 10) == "short"
    assert clip("x" * 20, 10) == "x" * 9 + "…"
    assert clean_turn("\nBull Analyst: Bull Analyst: the point", "Bull Analyst") == "the point"
    assert clean_turn("**Bear Analyst:** the point", "Bear Analyst") == "the point"
    assert clean_turn("No label here", "Bull Analyst") == "No label here"
    assert render_rounds(["a", "b"]) == "#### Round 1\n\na\n\n#### Round 2\n\nb"
    assert message_text([{"type": "text", "text": "one"}, {"type": "tool_use", "id": "x"}, "two"]) == "one\ntwo"
    assert message_text(None) == ""
