"""The sample engine: a recorded analysis of a fictional company, replayed.

It follows the pipeline of a live run and emits the same events, but calls no
model, fetches nothing and costs nothing. The model-call and tool-call counts
in its ``stats`` events are those of the replayed steps; token counts and cost
are zero because no model ran.

The recording was made at one debate round with all four analysts. A run that
selects fewer analysts leaves their reports out; the debate depth and the
output language of the request do not change the text.
"""

from __future__ import annotations

import itertools
import math
import re
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable, Dict, Iterable, List, Sequence, Tuple

from counterthesis.contracts import (
    AGENT_TEAM,
    ANALYST_AGENT,
    ANALYST_SECTION,
    ANALYSTS,
    EV_AGENT_STATUS,
    EV_DECISION,
    EV_MESSAGE,
    EV_SECTION,
    EV_TOOL_CALL,
    MESSAGE_MAX_CHARS,
    SECTION_BY_KEY,
    TOOL_RESULT_MAX_CHARS,
    CancelCheck,
    Emitter,
    EngineContext,
    EngineError,
    RunCancelled,
    RunRequest,
    RunResult,
)
from counterthesis.engine import demo_market
from counterthesis.engine.demo_data import COMPANIES
from counterthesis.engine.demo_report import FICTIONAL_MARK, SampleAnalysis, build_analysis
from counterthesis.engine.runconfig import INVALID_REQUEST
from counterthesis.engine.translate import clip, render_rounds
from counterthesis.engine.usage import StatsReporter

ENGINE_NAME = "Sample replay"
REPLAY_SECONDS = 52.0          # length of a replay at demo_speed 1.0
MAX_SLOWDOWN = 20.0
_SLICE_S = 0.2                 # longest wait between two cancellation checks

# Pauses are shares of the replay, not seconds: the whole script is scaled to
# REPLAY_SECONDS whatever its length.
_PAUSE_STATUS = 0.05
_PAUSE_MESSAGE = 0.15
_PAUSE_TOOL_CALL = 0.6
_PAUSE_TOOL_RESULT = 0.9
_PAUSE_WRITING = 0.3
_WORDS_PER_PAUSE = 70.0

_DEBATE = ("bull_case", "bear_case")
_RISK = ("risk_aggressive", "risk_conservative", "risk_neutral")
_LATER_STAGES: Tuple[Tuple[str, ...], ...] = (
    _DEBATE,
    ("research_decision",),
    ("trader_plan",),
    _RISK,
    ("final_decision",),
)

_PIECE_WORDS = 30
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'(])")

_INTRO = (
    "Sample run: a recorded analysis of {name}, a fictional company, on simulated prices. "
    "No model is called and nothing is billed. Not investment advice."
)
_ENGLISH_ONLY = "Sample analyses are written in English only."
_ALL_ANALYSTS_RECORDED = (
    "Sample analyses were recorded with all four analysts, so the discussion may cite a report that is "
    "not part of this run."
)


@dataclass(frozen=True)
class Step:
    """One event of the replay and the share of the replay that passes before it."""

    event: str
    data: Dict[str, Any]
    pause: float = 0.0
    llm_calls: int = 0
    tool_calls: int = 0


@dataclass
class _Progress:
    """Running totals of a replay, in the shape of a ``stats`` payload."""

    clock: Callable[[], float]
    started: float = field(init=False)
    llm_calls: int = 0
    tool_calls: int = 0

    def __post_init__(self) -> None:
        self.started = self.clock()

    def totals(self) -> Dict[str, Any]:
        return {
            "llm_calls": self.llm_calls,
            "tool_calls": self.tool_calls,
            "tokens_in": 0,
            "tokens_out": 0,
            "est_cost_usd": 0.0,
            "elapsed_s": round(max(0.0, self.clock() - self.started), 1),
        }


def demo_tickers() -> List[Dict[str, str]]:
    """The sample companies, flagship first."""
    return [{"ticker": company.ticker, "name": company.name + FICTIONAL_MARK} for company in COMPANIES.values()]


def growth(content: str) -> List[str]:
    """``content`` as it looks while being written: each entry extends the one before.

    A report grows by paragraph, list item and table; a long paragraph grows a
    few sentences at a time. The last entry is ``content`` itself.
    """
    cuts: List[int] = []
    lines = content.split("\n")
    offset = 0
    for index, line in enumerate(lines):
        end = offset + len(line)
        following = lines[index + 1] if index + 1 < len(lines) else ""
        is_item = line.startswith("- ")
        is_row = line.startswith("|")
        if line and not line.startswith(("#", ">")) and (is_item or not following):
            if not (is_item or is_row):
                cuts.extend(offset + cut for cut in _sentence_cuts(line))
            cuts.append(end)
        offset = end + 1
    if not cuts or cuts[-1] != len(content):
        cuts.append(len(content))
    return [content[:cut] for cut in cuts]


def _sentence_cuts(paragraph: str) -> List[int]:
    """Offsets inside a long paragraph at which a few more sentences are complete."""
    if len(paragraph.split()) < 2 * _PIECE_WORDS:
        return []
    cuts: List[int] = []
    start = 0
    for match in _SENTENCE_END.finditer(paragraph):
        written = len(paragraph[start:match.start()].split())
        remaining = len(paragraph[match.end():].split())
        if written >= _PIECE_WORDS and remaining >= _PIECE_WORDS // 2:
            cuts.append(match.start())
            start = match.end()
    return cuts


def build_script(analysis: SampleAnalysis, analysts: Sequence[str]) -> List[Step]:
    """The events of a replay, in order, for the selected analysts."""
    company = COMPANIES[analysis.ticker]
    later_agents = [SECTION_BY_KEY[key].agent for stage in _LATER_STAGES for key in stage]
    script = [_system(_INTRO.format(name=company.name))]
    script += [_status(agent, "pending") for agent in [*(ANALYST_AGENT[a] for a in analysts), *later_agents]]
    script += [_status(ANALYST_AGENT[analyst], "in_progress") for analyst in analysts]
    script += _side_by_side([_analyst_chunks(analysis, analyst) for analyst in analysts])

    script += _open(_DEBATE)
    for round_index in range(max(len(analysis.turns[key]) for key in _DEBATE)):
        for key in _DEBATE:
            script += _turn(analysis, key, round_index)
    script += _close(_DEBATE)
    for key in ("research_decision", "trader_plan"):
        script += _open((key,)) + _write(key, analysis.sections[key]) + _close((key,))
    script += _open(_RISK)
    for key in _RISK:
        script += _turn(analysis, key, 0)
    script += _close(_RISK)
    script += _open(("final_decision",)) + _write("final_decision", analysis.sections["final_decision"])
    script += _close(("final_decision",))
    script.append(Step(EV_DECISION, {"rating": analysis.rating}, _PAUSE_MESSAGE))
    return script


def _status(agent: str, status: str) -> Step:
    return Step(EV_AGENT_STATUS, {"agent": agent, "team": AGENT_TEAM[agent], "status": status}, _PAUSE_STATUS)


def _system(content: str) -> Step:
    return Step(EV_MESSAGE, {"kind": "system", "agent": None, "content": content})


def _said(agent: str, text: str) -> Step:
    content = clip(text, MESSAGE_MAX_CHARS)
    return Step(EV_MESSAGE, {"kind": "agent", "agent": agent, "content": content}, _PAUSE_MESSAGE, llm_calls=1)


def _open(keys: Iterable[str]) -> List[Step]:
    return [_status(SECTION_BY_KEY[key].agent, "in_progress") for key in keys]


def _close(keys: Iterable[str]) -> List[Step]:
    return [_status(SECTION_BY_KEY[key].agent, "completed") for key in keys]


def _section_steps(key: str, partials: Sequence[str]) -> List[Step]:
    """The section growing through ``partials``; writing time follows the words added."""
    section = SECTION_BY_KEY[key]
    steps: List[Step] = []
    written = 0
    for partial in partials:
        words = len(partial.split())
        pause = _PAUSE_WRITING + (words - written) / _WORDS_PER_PAUSE
        written = words
        steps.append(
            Step(EV_SECTION, {"key": key, "title": section.title, "agent": section.agent, "content": partial}, pause)
        )
    return steps


def _write(key: str, content: str) -> List[Step]:
    return [*_section_steps(key, growth(content)), _said(SECTION_BY_KEY[key].agent, content)]


def _turn(analysis: SampleAnalysis, key: str, round_index: int) -> List[Step]:
    """One debater's turn of one round; earlier rounds stay in the section above it."""
    turns = analysis.turns[key]
    if round_index >= len(turns):
        return []
    earlier, text = turns[:round_index], turns[round_index]
    partials = [render_rounds([*earlier, partial]) for partial in growth(text)]
    return [*_section_steps(key, partials), _said(SECTION_BY_KEY[key].agent, text)]


def _analyst_chunks(analysis: SampleAnalysis, analyst: str) -> List[List[Step]]:
    """An analyst's work in the units that interleave with its colleagues' work."""
    agent = ANALYST_AGENT[analyst]
    key = ANALYST_SECTION[analyst]
    chunks: List[List[Step]] = []
    for index, exchange in enumerate(analysis.tools[analyst]):
        # A model turn asks for the price history first and for everything else in a second turn.
        call = Step(
            EV_TOOL_CALL,
            {"name": exchange.name, "args": dict(exchange.args)},
            _PAUSE_TOOL_CALL,
            llm_calls=1 if index < 2 else 0,
            tool_calls=1,
        )
        result = Step(
            EV_MESSAGE,
            {"kind": "tool_result", "agent": agent, "content": clip(exchange.result, TOOL_RESULT_MAX_CHARS)},
            _PAUSE_TOOL_RESULT,
        )
        chunks.append([call, result])
    report = analysis.sections[key]
    chunks += [[step] for step in _section_steps(key, growth(report))]
    chunks.append([_said(agent, report), _status(agent, "completed")])
    return chunks


def _side_by_side(tracks: Sequence[List[List[Step]]]) -> List[Step]:
    """Analysts work at the same time: take one unit of work from each in turn."""
    return [
        step
        for row in itertools.zip_longest(*tracks, fillvalue=())
        for chunk in row
        for step in chunk
    ]


def replay_counts(script: Sequence[Step]) -> Tuple[int, int]:
    """Model turns and tool calls a replay of ``script`` reports."""
    return sum(step.llm_calls for step in script), sum(step.tool_calls for step in script)


class DemoEngine:
    """Replays the bundled sample analysis of a ``.DEMO`` ticker."""

    name = ENGINE_NAME

    def __init__(
        self,
        ctx: EngineContext,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._ctx = ctx
        self._clock = clock
        self._sleep = sleep

    def run(self, req: RunRequest, emit: Emitter, should_cancel: CancelCheck) -> RunResult:
        _check(should_cancel)
        analysts = tuple(analyst for analyst in ANALYSTS if analyst in req.analysts)
        if not analysts:
            raise EngineError(INVALID_REQUEST, "Choose at least one analyst.")
        analysis = build_analysis(*_subject(req))
        script = build_script(analysis, analysts)
        notes = []
        if len(analysts) < len(ANALYSTS):
            notes.append(_system(_ALL_ANALYSTS_RECORDED))
        if req.output_language.strip().lower() != "english":
            notes.append(_system(_ENGLISH_ONLY))
        script[1:1] = notes

        progress = _Progress(self._clock)
        stats = StatsReporter(progress, emit, self._clock)
        second_per_pause = REPLAY_SECONDS * _speed(self._ctx.demo_speed) / sum(step.pause for step in script)
        for step in script:
            self._wait(step.pause * second_per_pause, should_cancel, stats)
            progress.llm_calls += step.llm_calls
            progress.tool_calls += step.tool_calls
            emit(step.event, step.data)
            stats.tick()
        totals = stats.final()

        left_out = {ANALYST_SECTION[analyst] for analyst in ANALYSTS if analyst not in analysts}
        sections = {key: text for key, text in analysis.sections.items() if key not in left_out}
        return RunResult(rating=analysis.rating, sections=sections, stats={**totals, "by_model": {}})

    def _wait(self, seconds: float, should_cancel: CancelCheck, stats: StatsReporter) -> None:
        deadline = self._clock() + seconds
        while True:
            _check(should_cancel)
            remaining = deadline - self._clock()
            if remaining <= 0:
                return
            self._sleep(min(remaining, _SLICE_S))
            stats.tick()


def _check(should_cancel: CancelCheck) -> None:
    if should_cancel():
        raise RunCancelled()


def _speed(demo_speed: float) -> float:
    """The pause multiplier: 0 plays instantly, 1 at recorded speed, larger is slower."""
    if not isinstance(demo_speed, (int, float)) or not math.isfinite(demo_speed):
        return 1.0
    return min(max(float(demo_speed), 0.0), MAX_SLOWDOWN)


def _subject(req: RunRequest) -> Tuple[str, date]:
    """The sample company and the date a request asks about."""
    ticker = req.ticker.strip().upper()
    if ticker not in COMPANIES:
        known = ", ".join(COMPANIES)
        raise EngineError(
            "data_unavailable",
            f"{ticker or 'This ticker'} is not a sample ticker. Sample runs are available for: {known}.",
        )
    try:
        trade_date = date.fromisoformat(req.trade_date)
    except (TypeError, ValueError):
        raise EngineError(INVALID_REQUEST, "The analysis date must be a date in the form YYYY-MM-DD.") from None
    first = demo_market.first_analysis_day()
    if not first <= trade_date <= demo_market.LAST_DAY:
        raise EngineError(
            "data_unavailable",
            f"The sample market has prices from {first.year} to {demo_market.LAST_DAY.year}. "
            "Choose an analysis date in that range.",
        )
    return ticker, trade_date
