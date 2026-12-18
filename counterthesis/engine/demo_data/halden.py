"""Halden Loomworks (HLX.DEMO): a fictional clothing company with too much stock.

Every figure, customer and event below is invented.
"""

from __future__ import annotations

from typing import Dict

from counterthesis.engine.demo_data.model import (
    BEARISH,
    NEUTRAL,
    Company,
    Stance,
    percent,
    times,
    usd_millions,
)

_SHARES_M = 96.0
_EPS = 2.68
_NET_DEBT_M = 840.0
_EBITDA_M = 549.0
_DIVIDEND = 1.20


def _ratios(close: float, target: float) -> Dict[str, str]:
    market_cap = close * _SHARES_M
    return {
        "market_cap": usd_millions(market_cap),
        "pe": times(close / _EPS),
        "ev_ebitda": times((market_cap + _NET_DEBT_M) / _EBITDA_M),
        "dividend_yield": percent(_DIVIDEND / close),
        "target_pe": times(target / _EPS),
    }


_SENTIMENT = """\
**Overall Sentiment:** **Bearish** (Score: 3.6/10)
**Confidence:** Medium

Discussion of {ticker} is thin and sour. The sampled investor forums carried 410 posts in the past week, 12% fewer than the week before, with bearish posts ahead by 1.7 to 1. The recurring subject is inventory: photographs of clearance racks in the company's own stores circulate widely, and people who say they buy for wholesale customers post about cancelled reorders. The dividend is the main reason given by those who still hold.

Short interest is 11.4% of the free float, up from 9.2% a quarter ago. That is high enough to produce sharp rallies on any good news, which is worth remembering before leaning on the bearish mood. Of twelve brokers, two rate the shares a buy, seven a hold and three a sell.

| Signal | Reading | Direction |
|---|---|---|
| Forum mentions, week on week | -12% | Fading interest |
| Bearish to bullish posts | 1.7 : 1 | Negative |
| Short interest, % of float | 11.4% (was 9.2%) | Shorts adding |
| Broker ratings | 2 buy / 7 hold / 3 sell | Negative |

**Read:** negative and well known. The inventory numbers justify the pessimism, and the short position is large enough to squeeze."""

_NEWS = """\
### Company news
- **Guidance cut.** Management lowered its full-year earnings range for the second time this year and blamed heavier markdowns to clear seasonal stock.
- **Wholesale orders.** Orders from wholesale partners for next season are 9% below last year's. Two department-store customers reduced the number of Halden styles they carry.
- **Store closures.** The company will close 40 of its 380 stores over the next year. It expects annual savings of $120 million from the closures and a smaller head office.
- **New operations chief.** A chief operating officer with a logistics background started this quarter and has made inventory the first priority.

### Economy and sector
- Clothing sales in the sample economy rose 1.2% from a year earlier, below inflation of 2.9%, so volumes are falling.
- Contract prices for cotton are 14% higher than a year ago, which reaches Halden's costs in about two quarters.
- Consumer confidence slipped for a third month.

| Item | Effect on the thesis | Horizon |
|---|---|---|
| Second guidance cut | Negative: credibility and margin | Now |
| Wholesale orders down 9% | Negative: next season's revenue | 2 to 3 quarters |
| Closures and $120M of savings | Positive, if delivered | 4 quarters |
| Cotton up 14% | Negative: gross margin | 2 quarters on |"""

_FUNDAMENTALS = """\
Halden designs outdoor clothing and workwear, sold through wholesale partners (58% of revenue) and its own stores and website (42%). Workwear is 34% of sales and the only category still growing, at 5%.

| Last twelve months | Value | A year earlier |
|---|---|---|
| Revenue | $3,420M | $3,533M |
| Gross margin | 43.6% | 46.4% |
| Operating income | $401M (11.7% margin) | $514M |
| Earnings per share | $2.68 | $3.41 |
| Inventory | $1,180M | $929M |
| Days of inventory | 223 | 179 |
| Free cash flow | $96M | $310M |
| Net debt | $840M (1.5 times EBITDA) | $690M |

Inventory is the whole story. Stock grew 27% while sales fell 3.2%, and it now takes 223 days to sell through. Management says 61% of units are year-round styles that need no markdown. The other 39% is seasonal and is being cleared at a discount, which is where 280 basis points of gross margin went. The dividend of $1.20 a share costs $115M a year and was not covered by free cash flow of $96M. The lending covenant allows net debt of 3.5 times EBITDA, so there is room.

| Valuation at {close} | Value |
|---|---|
| Market value | {market_cap} |
| Price to earnings, trailing | {pe} |
| Enterprise value to EBITDA | {ev_ebitda} |
| Dividend yield | {dividend_yield} |

**Read:** a sound brand with a working-capital problem. Debt is manageable. The dividend is the pressure point if cash flow does not recover within two or three quarters."""

_BULL = (
    "This is a balance-sheet scare about a business that is not broken. Workwear, a third of sales, is "
    "growing 5% and does not go out of fashion. Sixty-one per cent of the excess stock is year-round "
    "product that can be sold at full price next season simply by ordering less. That is a timing "
    "problem, not a write-off. Management has stopped pretending: 40 stores are closing, $120M of cost is "
    "coming out, and an operations chief from logistics now owns inventory. Net debt is 1.5 times EBITDA "
    "against a covenant of 3.5, so there is no solvency question. Meanwhile 11.4% of the float is sold "
    "short and only two brokers in twelve say buy. When free cash flow turns, as it must once purchasing "
    "is cut, the shares will not wait for the income statement to agree.",
)

_BEAR = (
    "The bull's case needs three things to go right at once, and the news says none of them has started. "
    "Wholesale orders for next season are down 9%, so the plan to order less and sell the year-round "
    "stock meets customers who are also ordering less. The 39% of stock that is seasonal is still being "
    "cleared, cotton is up 14% and reaches costs in two quarters, and guidance has been cut twice in a "
    "year. A third cut is the likely outcome, not the unlikely one. Then the dividend: $115M paid out of "
    "$96M of free cash flow. Either it is cut, and the holders who stay for the yield leave, or it is "
    "funded with debt while EBITDA falls. A heavily shorted stock can rally on any headline, I grant "
    "that. It is a reason to size the position carefully, not a reason to own it.",
)

_BEARISH = Stance(
    research="""\
**Recommendation**: {rating}

**Rationale**: The bear's sequence is the more likely one. Wholesale orders are already down 9%, the seasonal stock is still being cleared and cotton costs arrive in two quarters, so earnings have further to fall before the savings from store closures show up. The bull is right that the brand is intact and the debt manageable, and right that the short interest can hurt. Those are reasons to keep the bet small, not reasons to own the shares. {tape}

**Strategic Actions**: Reduce on strength instead of selling into weakness. Watch days of inventory at each result: a fall below 200 with gross margin stable would mean the clearance is working, and the position should then be rebuilt. A dividend cut would be the capitulation that often marks a low. Reassess then, not before.""",
    trader="""\
**Action**: Sell

**Reasoning**: Research expects earnings to fall further and the dividend to come under pressure. With 11.4% of the float short, the risk in selling is a sharp rally on thin news, so the order is worked into strength. {setup} At {vol} annual volatility an ordinary week is worth about {weekly_move} a share.

**Entry Price**: Sell between {close} and {exit_high}. Do not chase the price lower in a single session.

**Stop Loss**: A weekly close above {cover}, {stop_pct} above the close, says the market sees something we do not. Stop selling and review.

**Position Sizing**: {size_cap}.

FINAL TRANSACTION PROPOSAL: **SELL**""",
    aggressive=(
        "Selling a company at {pe} times depressed earnings with one share in nine sold short is how a "
        "desk gives away the recovery. The inventory that frightens everyone is 61% full-price product. "
        "Cut purchasing for two quarters and free cash flow returns without any help from the consumer. "
        "The shorts then have to buy 11.4% of the float from holders who have already sold. I would not "
        "sell. If the committee insists on reducing, keep at least half and write down now the level at "
        "which we buy back, because that rally will not offer a second entry."
    ),
    conservative=(
        "I would finish the sale and not wait for strength to do it. Guidance has been cut twice, orders "
        "are down 9%, costs are about to rise and the dividend exceeds free cash flow. Each of those is "
        "tolerable alone. Together they describe a company whose next announcement is more likely to be a "
        "third cut or a lower dividend than a recovery. The squeeze risk is real, and once we are out it "
        "is the buyer's risk, not ours."
    ),
    neutral=(
        "The conservative analyst is right about the direction of the next two quarters, and the "
        "aggressive analyst is right that the exit price matters when this many shares are short. The "
        "trader's plan to sell into strength handles both. I would add one thing: name the conditions for "
        "coming back. Days of inventory under 200 with stable gross margin, or a dividend cut that removes "
        "the last forced seller, would each change the picture. Sell, and keep the file open."
    ),
    decision="""\
**Executive Summary**: {rating} on {ticker}: {size}, working the order into strength between {close} and {exit_high}. Review if the shares close a week above {cover}.

**Investment Thesis**: Halden's brand is sound and its debt is manageable, but its earnings are still falling. Inventory takes 223 days to sell, wholesale orders are down 9%, cotton costs rise in two quarters and the dividend is not covered by free cash flow. The savings from closing 40 stores arrive later than those pressures. I take the aggressive analyst's warning seriously, since 11.4% of the float is short, which is why the selling is staged. {why_tier} I would rebuild the position if days of inventory fall below 200 with gross margin stable, or after a dividend cut.

**Price Target**: {target} ({downside} below the close), about {target_pe} times trailing earnings of $2.68.

**Time Horizon**: Two to three quarters, the time the clearance needs to show in the numbers.""",
)

_NEUTRAL = Stance(
    research="""\
**Recommendation**: Hold

**Rationale**: The two cases describe the same company at different dates. The bear owns the next two quarters: orders down 9%, markdowns continuing, cotton costs rising. The bull owns the period after that, when purchasing has been cut and 61% of the stock sells at full price. With 11.4% of the float short and the shares at {pe} times depressed earnings, much of the bear's story is in the price. Without evidence that inventory is falling, none of the bull's can be relied on. {setup}

**Strategic Actions**: Hold existing shares and do not add. Upgrade when days of inventory fall below 200 with gross margin stable. Downgrade if next season's wholesale orders are cut again or if the dividend is funded with new debt.""",
    trader="""\
**Action**: Hold

**Reasoning**: Research finds the bad news largely priced and the good news unproven. A crowded short makes selling here dangerous and falling earnings make buying premature. {setup} At {vol} annual volatility an ordinary week is worth about {weekly_move} a share.

**Entry Price**: No new purchases at {close}. Evidence first: days of inventory under 200.

**Stop Loss**: For existing holders, {stop}, {stop_pct} below the close.

**Position Sizing**: Keep existing holdings; no new money in either direction.

FINAL TRANSACTION PROPOSAL: **HOLD**""",
    aggressive=(
        "A hold on a stock with 11.4% of its float short and a recovery plan already in motion wastes the "
        "best part of the trade. Turnarounds pay most between 'still bad' and 'less bad', and that is "
        "where Halden is. Stores are closing, cost is coming out and a new operations chief owns the "
        "inventory. I would start a small position now, a third of full size, and add when days of "
        "inventory print under 200. Waiting for proof means paying for it."
    ),
    conservative=(
        "Hold is as far as I can go, and for anyone holding for income I would go further and reduce. The "
        "dividend costs $115M against $96M of free cash flow. Management has cut guidance twice, and its "
        "forecasts have not earned our trust. Net debt rose from $690M to $840M in a year in which "
        "nothing was acquired. Until inventory falls, we are being asked to carry a weakening balance "
        "sheet for a dividend yield of {dividend_yield} that may not survive."
    ),
    neutral=(
        "The disagreement is real, and the evidence that settles it arrives with the next result. If days "
        "of inventory fall and gross margin holds, the aggressive view was right and we will buy a little "
        "higher with much less risk. If orders are cut again, the conservative view was right and we "
        "still hold a manageable position. Paying a slightly worse price for much better information is a "
        "trade I would make every time. Hold, with the triggers research has set."
    ),
    decision="""\
**Executive Summary**: Hold {ticker}. Keep existing shares, add nothing, and let the next result decide between the two cases.

**Investment Thesis**: Earnings are falling, and the reasons are well understood by a market in which 11.4% of the float is already short. Selling at {close} is therefore a bet that things get worse than expected, and buying is a bet on a recovery that has not yet appeared in a single number. I am not willing to make either. {setup_brief} The decision turns on inventory: days of inventory below 200 with stable gross margin moves this to Overweight; a further cut in wholesale orders or a debt-funded dividend moves it to Underweight.

**Price Target**: {fair_low} to {fair_high}, a range around the current price; no directional target.

**Time Horizon**: One quarter, until the next inventory figure.""",
)

COMPANY = Company(
    ticker="HLX.DEMO",
    name="Halden Loomworks",
    lean=BEARISH,
    macro_indicator="inflation",
    ratios=_ratios,
    sentiment=_SENTIMENT,
    news=_NEWS,
    fundamentals=_FUNDAMENTALS,
    bull=_BULL,
    bear=_BEAR,
    stances={BEARISH: _BEARISH, NEUTRAL: _NEUTRAL},
    tool_results={
        "get_news": (
            "Sample headlines for {ticker}: (1) Halden Loomworks lowers full-year earnings range for the "
            "second time. (2) Wholesale orders for next season 9% below last year. (3) 40 of 380 stores "
            "to close; $120M of annual savings targeted. (4) New chief operating officer starts."
        ),
        "get_global_news": (
            "Sample economy: clothing sales +1.2% on the year against inflation of 2.9%. Cotton contract "
            "prices +14% on the year. Consumer confidence down for a third month."
        ),
        "get_macro_indicators": "inflation (sample economy): 2.9% on the year. Policy rate 4.25%, unchanged over the window.",
        "get_prediction_markets": "Sample market 'policy rate cut within twelve months': implied probability 58%.",
        "get_fundamentals": (
            "{ticker} (fictional), last twelve months: revenue $3,420M (-3.2%); gross margin 43.6%; "
            "operating margin 11.7%; EPS $2.68; dividend $1.20 a share; net debt $840M."
        ),
        "get_balance_sheet": (
            "Inventory $1,180M (+27% on the year; 223 days); cash $210M; debt $1,050M; net debt 1.5 times "
            "EBITDA (covenant 3.5 times)."
        ),
        "get_cashflow": "Operating cash flow $238M; capital expenditure $142M; free cash flow $96M; dividends paid $115M.",
        "get_income_statement": "Revenue $3,420M; gross profit $1,491M; operating income $401M; net income $257M.",
        "get_insider_transactions": "No open-market purchases by directors in the last six months; two routine sales to cover tax.",
    },
)
