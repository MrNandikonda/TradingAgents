"""The sample workspace's history: completed sample calls from the last three months.

The track record these calls add up to is arranged, not earned. Each call is
scored against the simulated prices that followed it (the contract's rule:
entry at the first close after the call, exit a holding period later, against
the sample index), and the calls are chosen so the record looks like an honest
one: a little better than a coin flip, with clear misses and several holds. It
shows what the screens look like. It is not evidence that anything works.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, List, Sequence

from counterthesis.contracts import ANALYSTS, DEMO_BENCHMARK, HOLDING_PERIOD_DAYS
from counterthesis.engine import demo_market
from counterthesis.engine.demo import REPLAY_SECONDS, build_script, replay_counts
from counterthesis.engine.demo_data import BEARISH, BULLISH, COMPANIES, NEUTRAL
from counterthesis.engine.demo_report import build_analysis

HISTORY_RUNS = 24
# Sessions between consecutive calls, newest first; 24 calls span 62 sessions,
# just under three months.
_GAPS = (3, 2, 3)
_NEWEST_OFFSET = 1          # sessions between the newest call and the last close before today

# The record aimed for: about 55% of the directional calls right, never fewer
# than half or more than six in ten when the prices allow it, and holds for a
# quarter of the calls (more only when that is what keeps the record honest).
_TARGET_HIT_RATE = 0.55
_HIT_RATE_BAND = (0.5, 0.6)
_HOLDS_ONE_SIDED = range(4, 9)  # among calls on companies whose view only leans one way
_HOLDS_TWO_SIDED = 2            # among calls on companies that are argued both ways


@dataclass(frozen=True)
class _Slot:
    ticker: str
    day: date
    edge: float             # the share's return over the scoring window less the benchmark's


def demo_history(today: date) -> List[Dict[str, Any]]:
    """About 24 completed sample calls from the three months before ``today``, oldest first.

    The same ``today`` always gives the same list. Each entry has ``ticker``,
    ``trade_date``, ``created_at`` (a UTC time on the trade date), ``rating``,
    ``sections`` and ``stats``.
    """
    slots = _slots(min(today, demo_market.LAST_DAY))
    entries = []
    for slot, stance in zip(slots, _stances(slots)):
        analysis = build_analysis(slot.ticker, slot.day, stance)
        llm_calls, tool_calls = replay_counts(build_script(analysis, ANALYSTS))
        entries.append(
            {
                "ticker": slot.ticker,
                "trade_date": slot.day.isoformat(),
                "created_at": _created_at(slot),
                "rating": analysis.rating,
                "sections": dict(analysis.sections),
                "stats": {
                    "llm_calls": llm_calls,
                    "tool_calls": tool_calls,
                    "tokens_in": 0,
                    "tokens_out": 0,
                    "est_cost_usd": 0.0,
                    "elapsed_s": round(REPLAY_SECONDS - 5.0 + 10.0 * _draw(slot, "elapsed"), 1),
                },
            }
        )
    return entries


def _slots(today: date) -> List[_Slot]:
    """When and on what the sample calls were made, oldest first."""
    last = demo_market.session_before(today)
    earliest = demo_market.session_index(demo_market.first_analysis_day())
    if last is None or earliest is None:
        return []
    tickers = list(COMPANIES)
    slots = []
    offset = _NEWEST_OFFSET
    for number in range(HISTORY_RUNS):
        session = last - offset
        if session < earliest:
            break
        ticker = tickers[number % len(tickers)]
        day = demo_market.session_day(session)
        edge = demo_market.forward_return(ticker, day, HOLDING_PERIOD_DAYS) - demo_market.forward_return(
            DEMO_BENCHMARK, day, HOLDING_PERIOD_DAYS
        )
        slots.append(_Slot(ticker, day, edge))
        offset += _GAPS[number % len(_GAPS)]
    return slots[::-1]


def _stances(slots: Sequence[_Slot]) -> List[str]:
    """The view taken in each call, arranged so the scored record is a believable one."""
    one_sided, two_sided = [], []
    for index, slot in enumerate(slots):
        argued_both_ways = {BULLISH, BEARISH} <= set(COMPANIES[slot.ticker].stances)
        (two_sided if argued_both_ways else one_sided).append(index)

    def clarity(index: int) -> float:
        return abs(slots[index].edge)

    def lean_was_right(index: int) -> bool:
        return (slots[index].edge > 0) == (COMPANIES[slots[index].ticker].lean == BULLISH)

    # A company argued one way keeps its lean or holds. Its least clear-cut
    # outcomes become the holds, so the clear hits and the clear misses stay.
    hits = sorted((index for index in one_sided if lean_was_right(index)), key=clarity)
    misses = sorted((index for index in one_sided if not lean_was_right(index)), key=clarity)
    quiet = set(sorted(two_sided, key=clarity)[:_HOLDS_TWO_SIDED])
    calls = [index for index in two_sided if index not in quiet]
    mix = _mix(len(hits), len(misses), len(calls))

    stances = [NEUTRAL] * len(slots)
    for index in hits[mix.held_hits:] + misses[mix.held_misses:]:
        stances[index] = COMPANIES[slots[index].ticker].lean
    # A company argued both ways makes up the balance, right and wrong by turns.
    hits_left, misses_left = mix.two_sided_hits, len(calls) - mix.two_sided_hits
    for position, index in enumerate(calls):
        right = hits_left > 0 and (position % 2 == 0 or misses_left == 0)
        if right:
            hits_left -= 1
        else:
            misses_left -= 1
        beat_benchmark = slots[index].edge > 0
        stances[index] = BULLISH if beat_benchmark == right else BEARISH
    return stances


@dataclass(frozen=True)
class _Mix:
    held_hits: int        # one-sided calls that would have been right, made holds
    held_misses: int      # one-sided calls that would have been wrong, made holds
    two_sided_hits: int   # two-sided calls made in the direction that proved right
    hit_rate: float


def _mix(hits: int, misses: int, calls: int) -> _Mix:
    """How many holds and how many right calls give the record closest to the one aimed for.

    ``hits`` and ``misses`` count the one-sided calls by how their lean turned
    out; ``calls`` counts the two-sided directional calls, whose direction is
    free.
    """
    candidates = [_mix_with(hits, misses, calls, holds) for holds in _HOLDS_ONE_SIDED]
    low, high = _HIT_RATE_BAND
    for mix in candidates:
        if low <= mix.hit_rate <= high:
            return mix
    return min(candidates, key=lambda mix: abs(mix.hit_rate - _TARGET_HIT_RATE))


def _mix_with(hits: int, misses: int, calls: int, holds: int) -> _Mix:
    """The mix when ``holds`` of the one-sided calls are made holds."""
    holds = min(holds, hits + misses)
    directional = hits + misses - holds + calls
    target = round(_TARGET_HIT_RATE * directional)
    # Hold the kind of outcome there is too much of, leaving the two-sided
    # calls to be right about half the time.
    held_hits = min(max(hits - (target - calls // 2), 0), holds)
    held_misses = min(holds - held_hits, misses)
    held_hits = holds - held_misses
    # Two-sided calls are never all right or all wrong.
    fewest, most = min(1, calls), max(calls - 1, 0)
    two_sided_hits = min(max(target - (hits - held_hits), fewest), most)
    rate = (hits - held_hits + two_sided_hits) / directional if directional else _TARGET_HIT_RATE
    return _Mix(held_hits, held_misses, two_sided_hits, rate)


def _draw(slot: _Slot, purpose: str) -> float:
    """A number in [0, 1) fixed by the call and what it is used for."""
    digest = hashlib.blake2b(f"{slot.ticker}|{slot.day.isoformat()}|{purpose}".encode(), digest_size=8).digest()
    return int.from_bytes(digest, "big") / 2.0**64


def _created_at(slot: _Slot) -> str:
    """A time during the trade date's afternoon and evening, UTC."""
    seconds = 13 * 3600 + int(_draw(slot, "created") * 8 * 3600)
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{slot.day.isoformat()}T{hours:02d}:{minutes:02d}:{secs:02d}Z"
