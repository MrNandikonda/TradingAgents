"""Orrery Bancorp (ORB.DEMO): a fictional regional bank.

Every figure, loan and event below is invented.
"""

from __future__ import annotations

from typing import Dict

from counterthesis.engine.demo_data.model import (
    BEARISH,
    BULLISH,
    NEUTRAL,
    Company,
    Stance,
    percent,
    times,
    usd_millions,
)

_SHARES_M = 118.0
_EPS = 4.17
_TANGIBLE_BOOK = 36.40
_DIVIDEND = 1.64
_BUYBACK_M = 150.0


def _ratios(close: float, target: float) -> Dict[str, str]:
    market_cap = close * _SHARES_M
    return {
        "market_cap": usd_millions(market_cap),
        "pe": times(close / _EPS),
        "p_tbv": f"{close / _TANGIBLE_BOOK:.2f}",
        "dividend_yield": percent(_DIVIDEND / close),
        "buyback_share": percent(_BUYBACK_M / market_cap),
        "target_ptbv": f"{target / _TANGIBLE_BOOK:.2f}",
    }


_SENTIMENT = """\
**Overall Sentiment:** **Neutral** (Score: 5.1/10)
**Confidence:** Medium

{ticker} attracts little retail attention: 160 posts on the sampled investor forums in the past week, about the same as the week before, split evenly between bullish and bearish. Those who own it talk about the dividend and the buyback. Those who avoid it talk about commercial property loans, usually without separating office lending, which is 3.6% of Orrery's loan book, from the rest.

Professional positioning is just as undecided. Short interest is 2.9% of the free float and has barely moved in a quarter. Of sixteen brokers, five rate the shares a buy, ten a hold and one a sell, and the gap between the highest and lowest earnings estimate for next year is the narrowest in three years.

| Signal | Reading | Direction |
|---|---|---|
| Forum mentions, week on week | Flat | No change |
| Bullish to bearish posts | 1.0 : 1 | Neutral |
| Short interest, % of float | 2.9% (was 3.0%) | No change |
| Broker ratings | 5 buy / 10 hold / 1 sell | Neutral |

**Read:** no strong view in either direction. Sentiment will follow the next credit-quality figures, not lead them."""

_NEWS = """\
### Company news
- **Buyback resumed.** The board authorised repurchases of up to $150 million over the next year, the first since buybacks were paused five quarters ago.
- **Margin guidance.** Management said the net interest margin, 3.12% last quarter, should find its floor within two quarters as deposit costs stop rising.
- **Office loans.** The bank moved two office loans totalling $86 million to non-performing status and added $31 million to reserves.
- **Supervisory review.** The annual review by the banking supervisor closed with no new requirements.

### Economy and sector
- The central bank of the sample economy held its policy rate at 4.25%. Futures imply one quarter-point cut over the next year.
- The yield curve is positive again: ten-year government yields are 35 basis points above two-year yields after eighteen months below them.
- Regional office vacancy reached 18.4%. Industrial and apartment vacancy remain under 6%.
- Unemployment in the bank's home region is 4.1%, unchanged over the year.

| Item | Effect on the thesis | Horizon |
|---|---|---|
| $150M buyback | Positive: {buyback_share} of the shares at the current price | 4 quarters |
| Margin floor within two quarters | Positive, if deposit costs behave | 2 quarters |
| Office loans to non-performing | Negative: credit costs rising from a low base | Ongoing |
| Positive yield curve | Positive for spreads on new lending | 4 to 8 quarters |"""

_FUNDAMENTALS = """\
Orrery is a regional bank with $58.4 billion of assets. It lends mainly to mid-sized businesses and households in one region and funds itself with customer deposits.

| Last twelve months | Value | A year earlier |
|---|---|---|
| Net interest income | $1,640M | $1,705M |
| Net interest margin | 3.12% | 3.31% |
| Fee income | $410M | $388M |
| Efficiency ratio (costs to income) | 58.4% | 56.9% |
| Earnings per share | $4.17 | $4.52 |
| Return on tangible equity | 11.6% | 13.4% |
| Non-performing loans | 0.62% of loans | 0.48% |
| Net charge-offs | 0.31% of loans | 0.22% |
| Core capital ratio (CET1) | 10.9% | 10.4% |

**Funding.** Loans are 86% of deposits. Deposits that pay no interest fell from 27% to 23% of the total, which is what pushed the margin down, and the average cost of deposits is now 2.04%. About 31% of deposits are above the insurance limit.

**Credit.** Commercial property is 24% of the $41.2 billion loan book. Office lending is $1.5 billion, or 3.6%. Reserves are 1.28% of loans, about twice the level of non-performing loans.

| Valuation at {close} | Value |
|---|---|
| Market value | {market_cap} |
| Price to earnings, trailing | {pe} |
| Price to tangible book ($36.40 a share) | {p_tbv} |
| Dividend yield ($1.64 a share) | {dividend_yield} |

**Read:** adequately capitalised and modestly profitable, with a margin near its low and credit costs rising from a low base. The valuation depends on which of those two moves faster."""

_BULL = (
    "The bear case treats the margin squeeze as permanent and the office book as the whole bank. Neither "
    "is true. The margin fell because customers moved money out of accounts that pay nothing. That "
    "migration has slowed to a trickle, and management expects the floor within two quarters. From "
    "there, every loan that reprices does so at a wider spread, because the yield curve is positive for "
    "the first time in eighteen months. Office lending is 3.6% of loans, and reserves already cover "
    "non-performing loans twice. Capital has risen to 10.9%, which is why the board has restarted a "
    "$150M buyback. At {p_tbv} times tangible book, shareholders collect a dividend yield of "
    "{dividend_yield} while they wait for a bank that earned 13.4% on tangible equity a year ago to do "
    "so again.",
)

_BEAR = (
    "The bull is extrapolating a margin floor that management has promised and not yet delivered, while "
    "the credit numbers are moving the wrong way today. Non-performing loans rose from 0.48% to 0.62% in "
    "a year and charge-offs from 0.22% to 0.31%. Office is 3.6% of the book, yes, but commercial "
    "property is 24%, and office vacancy of 18.4% drags down the value of whatever stands next to it. "
    "Costs are rising faster than income: the efficiency ratio went from 56.9% to 58.4%. And 31% of "
    "deposits are uninsured, which is fine until the day it matters. A bank earning 11.6% on tangible "
    "equity deserves a price close to its tangible book, and Orrery trades at {p_tbv} times. The buyback "
    "is {buyback_share} of the shares. One bad quarter of provisions is worth more than that.",
)

_BULLISH = Stance(
    research="""\
**Recommendation**: {rating}

**Rationale**: On balance the bull's timing is better supported. The margin has fallen for six quarters for one reason, deposit migration, and that has nearly stopped. A positive yield curve then works in the bank's favour for years. The bear's credit figures are accurate and start from a low base: reserves cover non-performing loans twice and capital is at 10.9%. The shares, at {p_tbv} times tangible book, are valued on a return of 11.6%, which we take to be the low of the cycle. {tape}

**Strategic Actions**: Accumulate gradually and collect the dividend. Check two numbers each quarter: the net interest margin, which should stop falling within two quarters, and non-performing loans, which should stay under 0.80%. If the margin is still falling in three quarters, the thesis is wrong.""",
    trader="""\
**Action**: Buy

**Reasoning**: Research expects the margin to trough while credit stays contained. This is a slow thesis in a share that does not move much, so there is no need to hurry the entry. {setup} At {vol} annual volatility an ordinary week is worth about {weekly_move} a share.

**Entry Price**: Accumulate between {entry_low} and {close} over several weeks.

**Stop Loss**: {stop}, {stop_pct} below the close, or a second consecutive quarter with non-performing loans above 0.80%.

**Position Sizing**: {size_cap}.

FINAL TRANSACTION PROPOSAL: **BUY**""",
    aggressive=(
        "This is the kind of position that gets sized too small because it is dull. A bank at {p_tbv} "
        "times tangible book that is buying back {buyback_share} of itself, with a margin about to turn "
        "and a yield curve that has just gone positive: the range of outcomes is narrow and tilted "
        "upward. I would take the whole position now. Spending several weeks accumulating a share that "
        "moves {weekly_move} in a normal week saves nothing, and it risks missing the quarter in which "
        "the margin stops falling."
    ),
    conservative=(
        "I can support owning some, not a full weight. The margin floor is a forecast. The rise in "
        "non-performing loans is a fact, and commercial property is a quarter of the book. Banks look "
        "cheap on tangible book just before the book is marked down. I would hold the position to half "
        "of the planned size until one quarter of stable margin has been reported, and I would treat 31% "
        "uninsured deposits as a reason never to make this a top holding."
    ),
    neutral=(
        "The disagreement is about how much evidence to demand before buying the full amount, and the "
        "bank reports every quarter, so waiting costs little. The trader's gradual entry is the right "
        "shape. I would link it to the data: half the position now, and the rest when a quarter shows "
        "the margin flat or higher with non-performing loans under 0.80%. The dividend pays for the "
        "patience."
    ),
    decision="""\
**Executive Summary**: {rating} on {ticker} with {size}, accumulated between {entry_low} and {close}. Stop at {stop}; objective {target}.

**Investment Thesis**: Orrery's earnings have been squeezed by deposit costs, and that pressure is close to its end while the yield curve has turned in the bank's favour. Credit costs are rising, but from a low base, against reserves of 1.28% of loans and a capital ratio of 10.9%. At {p_tbv} times tangible book, a dividend yield of {dividend_yield} pays for the wait if the recovery is slow. {why_tier} I adopt the neutral analyst's staging: half now, half after a quarter of stable margin. The thesis fails if the margin is still falling in three quarters or non-performing loans pass 0.80%.

**Price Target**: {target} ({upside} above the close), about {target_ptbv} times tangible book.

**Time Horizon**: Nine to twelve months.""",
)

_NEUTRAL = Stance(
    research="""\
**Recommendation**: Hold

**Rationale**: Each side has one good number and one promise. The bull has rising capital and a forecast that the margin will stop falling. The bear has rising problem loans and a fear that commercial property gets worse. The shares trade at {p_tbv} times tangible book on an 11.6% return, and neither case shows that price to be clearly wrong. {setup}

**Strategic Actions**: Hold for the dividend and do not add. Upgrade on a quarter in which the margin is flat or higher and non-performing loans are stable. Downgrade if non-performing loans pass 0.80% or deposits that pay no interest fall below 20% of the total.""",
    trader="""\
**Action**: Hold

**Reasoning**: Research finds the margin and credit trends offsetting each other, and nothing in the price action argues otherwise. {setup} At {vol} annual volatility an ordinary week is worth about {weekly_move} a share, so there is little to gain from trading around the position.

**Entry Price**: No new purchases at {close}. A price of {buy_below} or lower would restore a margin of safety.

**Stop Loss**: For existing holders, {stop}, {stop_pct} below the close.

**Position Sizing**: Keep existing holdings at their current weight.

FINAL TRANSACTION PROPOSAL: **HOLD**""",
    aggressive=(
        "Fairly priced for today's earnings is the wrong test, because today's earnings sit at the bottom "
        "of the margin cycle. When the margin turns, a bank does not re-rate gradually. Estimates rise "
        "for several quarters in a row. The buyback and the positive yield curve are already in place. I "
        "would sooner own half a position now and be early than wait for the quarter that confirms it "
        "and pay a tenth more."
    ),
    conservative=(
        "Hold suits me, with a cap on the weight. This is a leveraged balance sheet with a quarter of its "
        "loans in commercial property, at a point in the cycle when problem loans are rising. The reward "
        "for being right is modest. The loss from being wrong about credit is not. In a holding like "
        "this the dividend is the return, and I would not add capital in pursuit of more."
    ),
    neutral=(
        "Both arguments are about the same two lines of the next quarterly report. If the margin is flat "
        "and problem loans are stable, the aggressive case wins and we add. If either moves the wrong "
        "way, we were right to wait. Hold, with those triggers written down, is the decision that needs "
        "no forecast."
    ),
    decision="""\
**Executive Summary**: Hold {ticker}. Keep existing shares for the dividend yield of {dividend_yield}; no new purchases at {close}.

**Investment Thesis**: The margin is near its low and credit costs are rising from a low base. Those two trends roughly offset each other, and at {p_tbv} times tangible book for an 11.6% return on tangible equity I find no mispricing to act on. {setup_brief} The triggers are the ones research set: add after a quarter of flat or rising margin with stable problem loans; reduce if non-performing loans pass 0.80% or deposits that pay no interest fall below 20% of the total.

**Price Target**: {fair_low} to {fair_high}, a range around the current price; no directional target.

**Time Horizon**: Two quarterly reports.""",
)

_BEARISH = Stance(
    research="""\
**Recommendation**: {rating}

**Rationale**: The bear's evidence is in the reported numbers and the bull's is in guidance. Problem loans and charge-offs have both risen for a year, costs are growing faster than income, and a quarter of the book is commercial property while office vacancy stands at 18.4%. The margin floor may well arrive, but it has been promised before it has been seen. At {p_tbv} times tangible book the shares do not pay much for that uncertainty. {tape}

**Strategic Actions**: Reduce the holding toward a below-benchmark weight while the buyback supports the price. Return to a full weight only after two quarters in which non-performing loans are stable and the margin has stopped falling.""",
    trader="""\
**Action**: Sell

**Reasoning**: Research judges credit costs more likely to surprise than the margin. The buyback puts a steady buyer in the market, which makes this a good time to reduce without moving the price. {setup} At {vol} annual volatility an ordinary week is worth about {weekly_move} a share.

**Entry Price**: Sell between {close} and {exit_high} over several weeks.

**Stop Loss**: A weekly close above {cover}, {stop_pct} above the close, together with a stable margin in the next report, would end the reduction.

**Position Sizing**: {size_cap}.

FINAL TRANSACTION PROPOSAL: **SELL**""",
    aggressive=(
        "You are selling a bank at {p_tbv} times tangible book just as its margin is about to turn and "
        "its board has started buying. Problem loans at 0.62% are not a credit event. They are a return "
        "to normal after an unusually clean year. If the committee wants less exposure to commercial "
        "property, there are worse banks to sell first. I would keep the whole holding and let the yield "
        "curve do its work."
    ),
    conservative=(
        "I support the reduction and would complete it within the month. Credit deterioration in "
        "commercial property moves slowly and then suddenly, and reserves that cover today's problem "
        "loans twice may not cover next year's. Thirty-one per cent of deposits are uninsured. None of "
        "this is a forecast of trouble. It is an observation that a dividend yield of {dividend_yield} "
        "is what we are paid to carry risks whose bad outcome is much larger than their good one."
    ),
    neutral=(
        "The reports support a lower weight, not an exit. The trends in credit are negative, the level is "
        "still benign, and the margin argument is plausible. Reducing toward a below-benchmark weight "
        "while the buyback provides liquidity respects both views. I would stop reducing if a quarter "
        "shows stable problem loans and a flat margin, which is the same evidence that would prove the "
        "aggressive analyst right."
    ),
    decision="""\
**Executive Summary**: {rating} on {ticker}: {size}, selling between {close} and {exit_high} while the buyback supports the price.

**Investment Thesis**: Orrery is adequately capitalised and in no danger, but the balance of the evidence has shifted. Problem loans and charge-offs have risen for four quarters, costs are outgrowing income, and a quarter of the loan book is commercial property in a region where office vacancy is 18.4%. The expected improvement in the margin is management guidance, not yet a reported number. At {p_tbv} times tangible book the price pays little for that uncertainty. {why_tier} I would return to a full weight after two quarters of stable problem loans and a margin that has stopped falling.

**Price Target**: {target} ({downside} below the close), about {target_ptbv} times tangible book.

**Time Horizon**: Two to three quarters.""",
)

COMPANY = Company(
    ticker="ORB.DEMO",
    name="Orrery Bancorp",
    lean=NEUTRAL,
    macro_indicator="yield_curve",
    ratios=_ratios,
    sentiment=_SENTIMENT,
    news=_NEWS,
    fundamentals=_FUNDAMENTALS,
    bull=_BULL,
    bear=_BEAR,
    stances={BULLISH: _BULLISH, NEUTRAL: _NEUTRAL, BEARISH: _BEARISH},
    tool_results={
        "get_news": (
            "Sample headlines for {ticker}: (1) Orrery Bancorp board authorises $150M buyback. (2) "
            "Management expects net interest margin to find its floor within two quarters. (3) Two "
            "office loans totalling $86M moved to non-performing; $31M added to reserves."
        ),
        "get_global_news": (
            "Sample economy: policy rate held at 4.25%. Ten-year yields 35 basis points above two-year "
            "yields. Regional office vacancy 18.4%. Regional unemployment 4.1%."
        ),
        "get_macro_indicators": "yield_curve (sample economy): +0.35 percentage points, positive for the first time in eighteen months.",
        "get_prediction_markets": "Sample market 'policy rate cut within twelve months': implied probability 58%.",
        "get_fundamentals": (
            "{ticker} (fictional), last twelve months: total assets $58.4B; loans $41.2B; deposits "
            "$47.9B; net interest margin 3.12%; EPS $4.17; core capital ratio 10.9%."
        ),
        "get_balance_sheet": (
            "Loans 86% of deposits; non-interest-bearing deposits 23% of total; uninsured deposits 31%; "
            "reserves 1.28% of loans; tangible book value $36.40 a share."
        ),
        "get_cashflow": "Dividends paid $194M; no shares repurchased in the last five quarters; new authorisation $150M.",
        "get_income_statement": (
            "Net interest income $1,640M; fee income $410M; operating costs $1,197M; provisions $128M; "
            "net income $492M."
        ),
        "get_insider_transactions": "Two directors bought a combined 9,000 shares after the last results.",
    },
)
