"""Shapes shared by the bundled sample companies.

Every text is a template: ``{name}`` placeholders are filled with figures
computed from the simulated prices on the analysis date, so a sample report
always agrees with the price chart shown next to it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, Mapping, Tuple

BULLISH = "bullish"
NEUTRAL = "neutral"
BEARISH = "bearish"


@dataclass(frozen=True)
class Stance:
    """What the decision makers write when the call leans one way."""

    research: str
    trader: str
    aggressive: str
    conservative: str
    neutral: str
    decision: str


@dataclass(frozen=True)
class Company:
    """One fictional company and the sample analysis written about it."""

    ticker: str
    name: str
    lean: str
    macro_indicator: str    # what its News Analyst asks the macro tool for
    # (close, price target) -> the valuation figures its templates use
    ratios: Callable[[float, float], Dict[str, str]]
    sentiment: str
    news: str
    fundamentals: str
    bull: Tuple[str, ...]   # one turn per debate round
    bear: Tuple[str, ...]
    stances: Mapping[str, Stance]
    tool_results: Mapping[str, str]


def usd(value: float) -> str:
    return f"${value:,.2f}"


def usd_millions(millions: float) -> str:
    """``$6.4 billion`` or ``$840 million``."""
    if abs(millions) >= 1000:
        return f"${millions / 1000:,.1f} billion"
    return f"${millions:,.0f} million"


def times(value: float) -> str:
    return f"{value:.1f}"


def percent(fraction: float, digits: int = 1) -> str:
    return f"{fraction * 100:.{digits}f}%"
