"""One dated sample analysis: the twelve sections and the tool exchanges behind them.

A sample company's story is fixed. Everything that depends on its share price
(the technical report, valuation ratios, the price levels in the plan and how
strongly the call is worded) is computed from the simulated closes on the
analysis date, so a sample report always agrees with the chart beside it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

from counterthesis.engine import demo_market
from counterthesis.engine.demo_data import BEARISH, BULLISH, COMPANIES, NEUTRAL, Company
from counterthesis.engine.demo_data.model import usd
from counterthesis.engine.translate import render_rounds

FICTIONAL_MARK = " (fictional)"

_NOTICE = "> Sample report. {name} ({ticker}) is a fictional company {subject}. Not investment advice."
_NOTICE_SUBJECT = {
    "market_report": "and its share prices are simulated",
    "sentiment_report": "and every figure below is invented for the sample workspace",
    "news_report": "and the events and economic figures below are invented for the sample workspace",
    "fundamentals_report": "and its financial statements are invented for the sample workspace",
}
_DECISION_NOTICE = (
    "*Sample decision about a fictional company, based on invented figures and simulated prices. "
    "Not investment advice.*"
)

# (stance, whether the trend confirms it) -> rating
_RATINGS = {
    (BULLISH, True): "BUY",
    (BULLISH, False): "OVERWEIGHT",
    (NEUTRAL, True): "HOLD",
    (NEUTRAL, False): "HOLD",
    (BEARISH, False): "UNDERWEIGHT",
    (BEARISH, True): "SELL",
}
_SIZES = {
    "BUY": "a full position, 4% of the portfolio",
    "OVERWEIGHT": "a half position, 2% of the portfolio",
    "HOLD": "the existing position",
    "UNDERWEIGHT": "sell half of the position",
    "SELL": "sell the whole position",
}

# A 14-day RSI or a distance from the 50-day average beyond these marks a
# price that has run ahead of (or fallen behind) its own recent history.
_RSI_STRETCHED, _RSI_WASHED_OUT = 70.0, 30.0
_FAR_FROM_AVERAGE = 0.10
_STOP_IN_WEEKLY_MOVES = 1.6
_WEEKS_PER_YEAR = 52


@dataclass(frozen=True)
class ToolExchange:
    """One data request an analyst makes and the answer it gets."""

    name: str
    args: Dict[str, Any]
    result: str


@dataclass(frozen=True)
class SampleAnalysis:
    ticker: str
    trade_date: date
    stance: str
    rating: str
    sections: Dict[str, str]
    turns: Dict[str, Tuple[str, ...]]           # debate sections: one turn per round
    tools: Dict[str, Tuple[ToolExchange, ...]]  # by analyst key


def default_stance(company: Company, technicals: Mapping[str, float]) -> str:
    """The view a sample run takes when nothing else decides it.

    Each company has a standing lean from its story; a price that has run far
    ahead of, or fallen far behind, its recent history tempers it.
    """
    distance = technicals["close"] / technicals["sma_50"] - 1.0
    stretched = technicals["rsi_14"] >= _RSI_STRETCHED or distance >= _FAR_FROM_AVERAGE
    washed_out = technicals["rsi_14"] <= _RSI_WASHED_OUT or distance <= -_FAR_FROM_AVERAGE
    if company.lean == BULLISH:
        return NEUTRAL if stretched else BULLISH
    if company.lean == BEARISH:
        return NEUTRAL if washed_out else BEARISH
    if washed_out:
        return BULLISH
    return BEARISH if stretched else NEUTRAL


def build_analysis(ticker: str, trade_date: date, stance: Optional[str] = None) -> SampleAnalysis:
    """The sample analysis of ``ticker`` on ``trade_date``.

    ``stance`` picks which of the company's written conclusions to use; left
    out, :func:`default_stance` decides from the price on that date.
    """
    company = COMPANIES[ticker.upper()]
    technicals = demo_market.technicals(company.ticker, trade_date)
    chosen = stance or default_stance(company, technicals)
    texts = company.stances[chosen]
    rating = _RATINGS[(chosen, _trend_confirms(chosen, technicals))]
    values = _values(company, trade_date, technicals, chosen, rating)

    def fill(template: str) -> str:
        return template.format(**values)

    def report(key: str, body: str) -> str:
        return f"{fill(_NOTICE.replace('{subject}', _NOTICE_SUBJECT[key]))}\n\n{body}"

    turns = {
        "bull_case": tuple(fill(turn) for turn in company.bull),
        "bear_case": tuple(fill(turn) for turn in company.bear),
        "risk_aggressive": (fill(texts.aggressive),),
        "risk_conservative": (fill(texts.conservative),),
        "risk_neutral": (fill(texts.neutral),),
    }
    sections = {
        "market_report": report("market_report", _market_report(technicals, values, company.ticker)),
        "sentiment_report": report("sentiment_report", fill(company.sentiment)),
        "news_report": report("news_report", fill(company.news)),
        "fundamentals_report": report("fundamentals_report", fill(company.fundamentals)),
        "bull_case": render_rounds(turns["bull_case"]),
        "bear_case": render_rounds(turns["bear_case"]),
        "research_decision": fill(texts.research),
        "trader_plan": fill(texts.trader),
        "risk_aggressive": render_rounds(turns["risk_aggressive"]),
        "risk_conservative": render_rounds(turns["risk_conservative"]),
        "risk_neutral": render_rounds(turns["risk_neutral"]),
        "final_decision": f"**Rating:** {values['rating']}\n\n{_DECISION_NOTICE}\n\n{fill(texts.decision)}",
    }
    tools = {
        "market": _market_tools(company.ticker, trade_date, technicals),
        "social": (),
        "news": _news_tools(company, trade_date, fill),
        "fundamentals": _fundamentals_tools(company, trade_date, fill),
    }
    return SampleAnalysis(company.ticker, trade_date, chosen, rating, sections, turns, tools)


def _trend_confirms(stance: str, technicals: Mapping[str, float]) -> bool:
    close = technicals["close"]
    if stance == BULLISH:
        return close > technicals["sma_50"] and close > technicals["sma_200"]
    if stance == BEARISH:
        return close < technicals["sma_50"] and close < technicals["sma_200"]
    return False


def _versus(price: float, reference: float) -> str:
    """``7.3% above`` / ``4.1% below``: where ``price`` sits against ``reference``."""
    gap = (price / reference - 1.0) * 100.0
    return f"{abs(gap):.1f}% {'above' if gap >= 0 else 'below'}"


def _long_date(day: date) -> str:
    return f"{day.day} {day:%B %Y}"


def _values(
    company: Company, trade_date: date, technicals: Mapping[str, float], stance: str, rating: str
) -> Dict[str, str]:
    close = technicals["close"]
    realised = technicals["volatility"] / 100.0
    usual = demo_market.usual_volatility(company.ticker) / 100.0
    weekly = realised / math.sqrt(_WEEKS_PER_YEAR)
    # Stops sit outside an ordinary week even when the last month was unusually quiet.
    stop = _STOP_IN_WEEKLY_MOVES * max(realised, usual) / math.sqrt(_WEEKS_PER_YEAR)
    direction = {BULLISH: 1.0, NEUTRAL: 0.0, BEARISH: -1.0}[stance]
    target = close * (1.0 + direction * 2.0 * stop)
    versus_50 = _versus(close, technicals["sma_50"])
    versus_200 = _versus(close, technicals["sma_200"])
    largest_move = technicals["max_move"]
    values = {
        "ticker": company.ticker,
        "name": company.name,
        "date": _long_date(trade_date),
        "close": usd(close),
        "sma_20": usd(technicals["sma_20"]),
        "sma_50": usd(technicals["sma_50"]),
        "sma_200": usd(technicals["sma_200"]),
        "high_60": usd(technicals["high_60"]),
        "low_60": usd(technicals["low_60"]),
        "change_5": f"{technicals['change_5']:+.1f}%",
        "change_20": f"{technicals['change_20']:+.1f}%",
        "change_60": f"{technicals['change_60']:+.1f}%",
        "vs_50": versus_50,
        "vs_200": versus_200,
        "rsi": f"{technicals['rsi_14']:.0f}",
        "vol": f"{technicals['volatility']:.0f}%",
        "weekly_move": usd(close * weekly),
        "max_move": f"{abs(largest_move):.1f}%",
        "max_move_signed": f"{largest_move:+.1f}%",
        "max_move_day": _long_date(date.fromordinal(int(technicals["max_move_day"]))),
        "entry_low": usd(close * (1.0 - weekly)),
        "exit_high": usd(close * (1.0 + weekly)),
        "buy_below": usd(close * (1.0 - 2.0 * weekly)),
        "stop": usd(close * (1.0 - stop)),
        "cover": usd(close * (1.0 + stop)),
        "stop_pct": f"{stop * 100:.0f}%",
        "fair_low": usd(close * (1.0 - stop)),
        "fair_high": usd(close * (1.0 + stop)),
        "target": usd(target),
        "upside": f"{2.0 * stop * 100:.0f}%",
        "downside": f"{2.0 * stop * 100:.0f}%",
        "rating": rating.capitalize(),
        "size": _SIZES[rating],
        "size_cap": _SIZES[rating][0].upper() + _SIZES[rating][1:],
        "setup": (
            f"The shares closed at {usd(close)}, {versus_50} their 50-day average and {versus_200} "
            f"their 200-day, with a 14-day RSI of {technicals['rsi_14']:.0f}."
        ),
        "setup_brief": f"The close is {versus_50} the 50-day average and the 14-day RSI is {technicals['rsi_14']:.0f}.",
        "tape": _tape(stance, close, technicals["sma_50"], versus_50),
        "why_tier": _why_tier(rating, versus_50, versus_200),
    }
    values.update(company.ratios(close, target))
    return values


def _tape(stance: str, close: float, average: float, versus_50: str) -> str:
    """Whether recent price action sides with a directional view."""
    if stance == NEUTRAL:
        return ""
    agrees = close >= average if stance == BULLISH else close <= average
    where = f"the close of {usd(close)} is {versus_50} the 50-day average"
    if agrees:
        return f"Price action agrees for now: {where}."
    staging = "build the position in stages" if stance == BULLISH else "reduce in stages"
    return f"Price action does not agree yet: {where}, which is a reason to {staging}."


def _why_tier(rating: str, versus_50: str, versus_200: str) -> str:
    """Why a directional call carries the stronger or the milder of its two ratings."""
    where = f"the close is {versus_50} the 50-day average and {versus_200} the 200-day"
    if rating == "BUY":
        return f"The rating is Buy and not Overweight because the trend confirms the thesis: {where}."
    if rating == "OVERWEIGHT":
        return f"The rating is Overweight and not Buy because the trend has not confirmed the thesis: {where}."
    if rating == "SELL":
        return f"The rating is Sell and not Underweight because the trend confirms the thesis: {where}."
    if rating == "UNDERWEIGHT":
        return f"The rating is Underweight and not Sell because the trend has not confirmed the thesis: {where}."
    return ""


def _market_report(technicals: Mapping[str, float], values: Mapping[str, str], ticker: str) -> str:
    close = technicals["close"]
    above_20 = close >= technicals["sma_20"]
    above_50 = close >= technicals["sma_50"]
    above_200 = close >= technicals["sma_200"]
    rising_short = technicals["sma_20"] >= technicals["sma_50"]
    rsi = technicals["rsi_14"]
    usual = demo_market.usual_volatility(ticker)
    busy = technicals["volatility"] / usual
    span = technicals["high_60"] - technicals["low_60"]
    position = (close - technicals["low_60"]) / span if span else 0.5

    if above_50 and above_200:
        trend_word = "up"
        trend = "Both averages are below the price, which is what an uptrend looks like on this measure."
    elif not above_50 and not above_200:
        trend_word = "down"
        trend = "Both averages are above the price, which is what a downtrend looks like on this measure."
    elif above_200:
        trend_word = "mixed"
        trend = "The price is under the shorter average and over the longer one: a pullback inside a longer advance."
    else:
        trend_word = "mixed"
        trend = "The price is over the shorter average and under the longer one: a rebound inside a longer decline."

    if rsi >= _RSI_STRETCHED:
        rsi_word = "Stretched"
        rsi_read = "above 70, the zone usually called overbought, where strong trends can nonetheless stay for weeks"
    elif rsi <= _RSI_WASHED_OUT:
        rsi_word = "Washed out"
        rsi_read = "below 30, the zone usually called oversold, where weak trends can nonetheless stay for weeks"
    elif rsi >= 55:
        rsi_word, rsi_read = "Firm", "in the upper half of its range without being stretched"
    elif rsi <= 45:
        rsi_word, rsi_read = "Soft", "in the lower half of its range without being washed out"
    else:
        rsi_word, rsi_read = "Neutral", "close to the middle of its range"

    if busy >= 1.25:
        vol_word, vol_read = "Elevated", f"well above the {usual:.0f}% that is usual for these shares"
    elif busy <= 0.8:
        vol_word, vol_read = "Quiet", f"below the {usual:.0f}% that is usual for these shares"
    else:
        vol_word, vol_read = "Normal", f"close to the {usual:.0f}% that is usual for these shares"

    if position >= 2 / 3:
        range_word = "upper"
    elif position <= 1 / 3:
        range_word = "lower"
    else:
        range_word = "middle"

    if rising_short == above_200:
        agreement = "Short-term momentum and the longer trend point the same way."
    else:
        agreement = (
            "Short-term momentum and the longer trend point in different directions, which is common when a "
            "market is changing course."
        )
    summary = f"the trend is {trend_word}, momentum is {rsi_word.lower()} and volatility is {vol_word.lower()}."
    side = "above" if above_20 else "below"

    return f"""\
### Trend
{values['ticker']} closed at {values['close']} on {values['date']}. That is {values['change_5']} over five sessions, {values['change_20']} over twenty and {values['change_60']} over sixty. The close is {values['vs_50']} the 50-day average of {values['sma_50']} and {values['vs_200']} the 200-day average of {values['sma_200']}. {trend}

### Momentum
The 14-day RSI is {values['rsi']}, {rsi_read}. The 20-day average of {values['sma_20']} is {'above' if rising_short else 'below'} the 50-day, so short-term momentum is {'positive' if rising_short else 'negative'}. {agreement}

### Volatility and range
Over the last twenty sessions the shares moved at an annualised {values['vol']}, {vol_read}. At that rate an ordinary week is worth about {values['weekly_move']} a share in either direction, and a stop placed closer than that will be hit by noise. The sixty-session range runs from {values['low_60']} to {values['high_60']}, and the close is in the {range_word} third of that range. The largest one-day move in that period was {values['max_move_signed']} on {values['max_move_day']}.

| Measure | Value | Read |
|---|---|---|
| Close | {values['close']} | {values['change_20']} in twenty sessions |
| 20-day average | {values['sma_20']} | Price {side} |
| 50-day average | {values['sma_50']} | Price {values['vs_50']} |
| 200-day average | {values['sma_200']} | Price {values['vs_200']} |
| RSI, 14-day | {values['rsi']} | {rsi_word} |
| Volatility, 20-day annualised | {values['vol']} | {vol_word} |
| 60-session range | {values['low_60']} to {values['high_60']} | Close in {range_word} third |

**Read:** {summary} This describes what the price has done. It does not forecast what it will do."""


def _market_tools(ticker: str, trade_date: date, technicals: Mapping[str, float]) -> Tuple[ToolExchange, ...]:
    day = trade_date.isoformat()
    recent = "\n".join(
        f"{session.isoformat()},{close:.2f}" for session, close in demo_market.closes_before(ticker, trade_date, 8)
    )

    def indicator(name: str, value: float, digits: int) -> ToolExchange:
        return ToolExchange(
            "get_indicators",
            {"indicator": name, "curr_date": day, "look_back_days": 30},
            f"{name} for {ticker} on {day}: {value:.{digits}f} (simulated prices)",
        )

    return (
        ToolExchange(
            "get_stock_data",
            {"start_date": (trade_date - timedelta(days=365)).isoformat(), "end_date": day},
            f"Simulated daily closes for {ticker} (sample market); most recent sessions:\nDate,Close\n{recent}",
        ),
        indicator("close_50_sma", technicals["sma_50"], 2),
        indicator("close_200_sma", technicals["sma_200"], 2),
        indicator("rsi", technicals["rsi_14"], 1),
        ToolExchange(
            "get_verified_market_snapshot",
            {"curr_date": day, "look_back_days": 30},
            f"Snapshot of {ticker} on {day} (simulated prices): close {technicals['close']:.2f}; "
            f"20-day average {technicals['sma_20']:.2f}; 50-day average {technicals['sma_50']:.2f}; "
            f"200-day average {technicals['sma_200']:.2f}; RSI(14) {technicals['rsi_14']:.1f}; "
            f"60-session range {technicals['low_60']:.2f} to {technicals['high_60']:.2f}.",
        ),
    )


def _news_tools(company: Company, trade_date: date, fill: Callable[[str], str]) -> Tuple[ToolExchange, ...]:
    day = trade_date.isoformat()
    week_ago = (trade_date - timedelta(days=7)).isoformat()
    results = company.tool_results
    return (
        ToolExchange("get_news", {"start_date": week_ago, "end_date": day}, fill(results["get_news"])),
        ToolExchange(
            "get_global_news", {"curr_date": day, "look_back_days": 7, "limit": 5}, fill(results["get_global_news"])
        ),
        ToolExchange(
            "get_macro_indicators",
            {"indicator": company.macro_indicator, "curr_date": day, "look_back_days": 90},
            fill(results["get_macro_indicators"]),
        ),
        ToolExchange(
            "get_prediction_markets", {"topic": "policy rate cut", "limit": 3}, fill(results["get_prediction_markets"])
        ),
    )


def _fundamentals_tools(
    company: Company, trade_date: date, fill: Callable[[str], str]
) -> Tuple[ToolExchange, ...]:
    day = trade_date.isoformat()
    results = company.tool_results
    statement = {"freq": "quarterly", "curr_date": day}
    return (
        ToolExchange("get_fundamentals", {"curr_date": day}, fill(results["get_fundamentals"])),
        ToolExchange("get_balance_sheet", dict(statement), fill(results["get_balance_sheet"])),
        ToolExchange("get_cashflow", dict(statement), fill(results["get_cashflow"])),
        ToolExchange("get_income_statement", dict(statement), fill(results["get_income_statement"])),
        ToolExchange("get_insider_transactions", {}, fill(results["get_insider_transactions"])),
    )
