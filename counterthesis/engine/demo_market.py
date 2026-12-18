"""Simulated prices for the sample workspace.

Four fictional instruments: three companies and the index they are measured
against. A close exists for every weekday from the epoch on and is a pure
function of the ticker and the date, so any range returns the same numbers.

Each series is a typical price, a slow cycle around it, a share of the
market's swings, and the company's own mean-reverting noise with an occasional
gap. Nothing drifts: prices stay in a believable band in any decade, which
keeps the fixed financials of the sample companies in proportion to their
share prices whatever date is analysed.
"""

from __future__ import annotations

import hashlib
import math
import threading
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

from counterthesis.contracts import DEMO_BENCHMARK

EPOCH = date(1998, 1, 5)          # a Monday; session 0
LAST_DAY = date(2199, 12, 31)     # bounds the work a single request can ask for
SESSIONS_PER_YEAR = 260
HISTORY_SESSIONS = 261            # closes the technical figures look back over
_GAP_EVERY = 63                   # sessions between a company's outsized moves
_GAP_SIZE = 3.2


@dataclass(frozen=True)
class Profile:
    """The character of one simulated series."""

    level: float    # typical price
    beta: float     # share of the market's swings it follows
    sigma: float    # size of its own daily moves (log)
    kappa: float    # daily pull back towards the typical price
    cycle: float    # amplitude of its slow cycle (log)
    period: int     # length of that cycle in sessions
    gaps: bool      # whether it has occasional outsized days


PROFILES: Dict[str, Profile] = {
    DEMO_BENCHMARK: Profile(5900.0, 0.00, 0.0098, 0.0040, 0.07, 940, False),
    "NWR.DEMO": Profile(104.0, 1.25, 0.0185, 0.0080, 0.12, 410, True),
    "HLX.DEMO": Profile(41.0, 1.05, 0.0165, 0.0090, 0.10, 330, True),
    "ORB.DEMO": Profile(44.0, 0.75, 0.0100, 0.0100, 0.06, 520, True),
}

_lock = threading.Lock()
_noise: Dict[str, List[float]] = {}


def is_sample_instrument(ticker: str) -> bool:
    return ticker.upper() in PROFILES


def session_index(day: date) -> Optional[int]:
    """The number of the session on ``day`` (0 at the epoch); ``None`` when there is none."""
    if day < EPOCH or day.weekday() >= 5:
        return None
    weeks, weekday = divmod((day - EPOCH).days, 7)
    return weeks * 5 + weekday


def session_day(index: int) -> date:
    weeks, weekday = divmod(index, 5)
    return EPOCH + timedelta(days=weeks * 7 + weekday)


def session_before(day: date) -> Optional[int]:
    """The number of the last session strictly before ``day``; ``None`` before the epoch."""
    return _session_on_or_before(day - timedelta(days=1))


def first_analysis_day() -> date:
    """The earliest date with a full year of simulated history behind it."""
    return session_day(HISTORY_SESSIONS - 1)


def demo_prices(ticker: str, start: date, end: date) -> List[Tuple[str, float]]:
    """Daily closes of a sample instrument from ``start`` to ``end`` inclusive, weekdays only.

    Empty for a ticker that is not one of the four sample instruments.
    """
    symbol = ticker.upper()
    if symbol not in PROFILES:
        return []
    first = _session_on_or_after(max(start, EPOCH))
    last = _session_on_or_before(min(end, LAST_DAY))
    if last is None or first > last:
        return []
    return [(session_day(index).isoformat(), _close(symbol, index)) for index in range(first, last + 1)]


def closes_before(ticker: str, as_of: date, count: int) -> List[Tuple[date, float]]:
    """The last ``count`` closes on or before ``as_of``, oldest first."""
    last = _session_on_or_before(min(as_of, LAST_DAY))
    if last is None:
        return []
    symbol = ticker.upper()
    return [(session_day(index), _close(symbol, index)) for index in range(max(0, last - count + 1), last + 1)]


def forward_return(ticker: str, trade_date: date, sessions: int) -> float:
    """Return from the first close after ``trade_date`` to the close ``sessions`` sessions later."""
    entry = _session_on_or_after(max(trade_date + timedelta(days=1), EPOCH))
    symbol = ticker.upper()
    return _close(symbol, entry + sessions) / _close(symbol, entry) - 1.0


def usual_volatility(ticker: str) -> float:
    """The annualised volatility (percent) the series is built to have."""
    profile = PROFILES[ticker.upper()]
    market = PROFILES[DEMO_BENCHMARK].sigma * profile.beta
    return math.sqrt((profile.sigma**2 + market**2) * SESSIONS_PER_YEAR) * 100.0


def technicals(ticker: str, as_of: date) -> Dict[str, float]:
    """Trend and momentum figures of a sample instrument on ``as_of``, from its own closes.

    ``max_move`` is the largest one-day change (percent, signed) of the last
    sixty sessions and ``max_move_day`` the ordinal of the day it happened on.
    """
    history = closes_before(ticker, as_of, HISTORY_SESSIONS)
    closes = [close for _, close in history]
    close = closes[-1]

    def change(sessions: int) -> float:
        return (close / closes[-sessions - 1] - 1.0) * 100.0 if len(closes) > sessions else 0.0

    daily = [math.log(later / earlier) for earlier, later in zip(closes[-21:-1], closes[-20:])]
    mean = _average(daily) if daily else 0.0
    variance = _average([(move - mean) ** 2 for move in daily]) if daily else 0.0
    moves = [
        ((later / earlier - 1.0) * 100.0, day.toordinal())
        for (_, earlier), (day, later) in zip(history[-61:-1], history[-60:])
    ]
    max_move, max_move_day = max(moves, key=lambda move: abs(move[0])) if moves else (0.0, history[-1][0].toordinal())
    return {
        "close": close,
        "change_5": change(5),
        "change_20": change(20),
        "change_60": change(60),
        "sma_20": _average(closes[-20:]),
        "sma_50": _average(closes[-50:]),
        "sma_200": _average(closes[-200:]),
        "rsi_14": _rsi(closes),
        "volatility": math.sqrt(variance * SESSIONS_PER_YEAR) * 100.0,
        "high_60": max(closes[-60:]),
        "low_60": min(closes[-60:]),
        "max_move": max_move,
        "max_move_day": float(max_move_day),
    }


def _session_on_or_after(day: date) -> int:
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return (day - EPOCH).days // 7 * 5 + day.weekday()


def _session_on_or_before(day: date) -> Optional[int]:
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return session_index(day)


def _gaussian(ticker: str, index: int) -> float:
    """A standard normal draw fixed by ``ticker`` and ``index``."""
    digest = hashlib.blake2b(f"{ticker}|{index}".encode(), digest_size=16).digest()
    first = (int.from_bytes(digest[:8], "big") + 1) / 2.0**64
    second = int.from_bytes(digest[8:], "big") / 2.0**64
    return math.sqrt(-2.0 * math.log(first)) * math.cos(2.0 * math.pi * second)


def _noise_until(ticker: str, index: int) -> List[float]:
    """The series' mean-reverting noise for sessions ``0..index``, built from the epoch."""
    profile = PROFILES[ticker]
    with _lock:
        states = _noise.setdefault(ticker, [])
        offset = sum(map(ord, ticker)) % _GAP_EVERY
        while len(states) <= index:
            position = len(states)
            shock = _gaussian(ticker, position)
            if profile.gaps and position % _GAP_EVERY == offset:
                shock *= _GAP_SIZE
            previous = states[-1] if states else 0.0
            states.append((1.0 - profile.kappa) * previous + profile.sigma * shock)
        return states


def _close(ticker: str, index: int) -> float:
    profile = PROFILES[ticker]
    phase = (sum(map(ord, ticker)) % 97) / 97.0 * 2.0 * math.pi
    log_price = (
        math.log(profile.level)
        + profile.cycle * math.sin(2.0 * math.pi * index / profile.period + phase)
        + _noise_until(ticker, index)[index]
    )
    if profile.beta:
        log_price += profile.beta * _noise_until(DEMO_BENCHMARK, index)[index]
    return round(math.exp(log_price), 2)


def _average(values: List[float]) -> float:
    return sum(values) / len(values)


def _rsi(closes: List[float], window: int = 14) -> float:
    changes = [later - earlier for earlier, later in zip(closes[-window - 1:-1], closes[-window:])]
    gains = sum(change for change in changes if change > 0)
    losses = -sum(change for change in changes if change < 0)
    if gains + losses == 0:
        return 50.0
    return 100.0 * gains / (gains + losses)
