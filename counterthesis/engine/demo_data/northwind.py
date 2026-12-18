"""Northwind Robotics (NWR.DEMO): a fictional warehouse-automation company.

The flagship sample. Every figure, customer and event below is invented.
"""

from __future__ import annotations

from typing import Dict

from counterthesis.engine.demo_data.model import (
    BULLISH,
    NEUTRAL,
    Company,
    Stance,
    percent,
    times,
    usd_millions,
)

_SHARES_M = 47.4
_EPS = 3.40
_EPS_NEXT_YEAR = 4.30
_SALES_M = 1284.0
_NET_CASH_M = 362.0
_FREE_CASH_FLOW_M = 128.0


def _ratios(close: float, target: float) -> Dict[str, str]:
    market_cap = close * _SHARES_M
    return {
        "market_cap": usd_millions(market_cap),
        "pe": f"{close / _EPS:.0f}",
        "forward_pe": f"{close / _EPS_NEXT_YEAR:.0f}",
        "ev_sales": times((market_cap - _NET_CASH_M) / _SALES_M),
        "fcf_yield": percent(_FREE_CASH_FLOW_M / market_cap),
        "target_pe": f"{target / _EPS_NEXT_YEAR:.0f}",
    }


_SENTIMENT = """\
**Overall Sentiment:** **Bullish** (Score: 6.8/10)
**Confidence:** Medium

### What the crowd is saying
Retail discussion of {ticker} is busy and mostly constructive. Over the past week the sampled investor forums carried 1,940 posts that mention the company, 38% more than the week before, and posts tagged bullish outnumbered bearish ones by 2.4 to 1. The dominant thread is the grocery-chain contract: posters read it as proof that Northwind can sell outside its original logistics customers. The second most common theme is less comfortable. It asks whether the largest customer's decision to spread deliveries over two more quarters is a one-off or the first sign of a spending pause.

### Positioning
Short interest stands at 6.8% of the free float, down from 8.1% a month earlier, so part of the recent strength is short covering and not new buying. Options activity leans the same way as the forums: the ten-day put/call ratio is 0.71 against a one-year average of 0.93. Of the fourteen brokers that publish on the company, nine rate it a buy, four a hold and one a sell. Two raised their revenue estimates after the contract news and none cut.

### Where sentiment and evidence part company
The crowd is pricing the contract as if the revenue were already recurring. It is not: revenue is recognised as sites go live, and the first of the six sites is scheduled two quarters out. Enthusiasm is also concentrated in a small group of very active accounts. The twenty busiest posters wrote 31% of the bullish posts. Optimism of that kind reverses quickly on a delivery slip.

| Signal | Reading | Direction |
|---|---|---|
| Forum mentions, week on week | +38% | Rising attention |
| Bullish to bearish posts | 2.4 : 1 | Positive |
| Short interest, % of float | 6.8% (was 8.1%) | Shorts covering |
| Put/call ratio, 10-day | 0.71 (1-year average 0.93) | Call-heavy |
| Broker ratings | 9 buy / 4 hold / 1 sell | Positive, crowded |

**Read:** positive but crowded. Sentiment supports the shares in the short run and adds to the downside if a delivery date slips."""

_NEWS = """\
### Company news
- **Grocery contract.** Northwind signed a five-year agreement worth about $140 million to automate six distribution centres for a national grocery chain. It is the company's first large order outside third-party logistics, and it includes a software subscription for every robot deployed.
- **Deliveries re-phased.** The largest customer, which accounts for 21% of revenue, told suppliers it will spread this year's warehouse spending over two additional quarters. Management put the revenue moved out of the coming quarter at roughly $45 million and kept its full-year range.
- **Price competition.** A larger industrial-automation rival cut list prices on its entry-level mobile robots by about 8%. Northwind does not sell at that end of the range, but the cut narrows the gap to its mid-range model.

### Economy and sector
- The central bank of the sample economy left its policy rate unchanged at 4.25% and repeated that its next move depends on wage data. Equipment financing costs for Northwind's customers are therefore flat, not falling.
- Warehouse wages rose 5.1% from a year earlier, against 3.4% for the wider economy. On management's figures that shortens the payback on a typical installation from 2.6 to 2.3 years.
- The manufacturing survey printed 51.3, a third month above 50, with the new-orders component at 52.8.
- Warehouse vacancy rose to 6.9% from 5.8% a year ago. Operators with spare space have less reason to squeeze more throughput out of the sites they have, which is the best macro argument against the shares.
- Contract prices for battery cells fell 9% over the quarter, a tailwind worth roughly 40 basis points of hardware gross margin.

### What matters for the next quarter
The contract raises the ceiling and the re-phasing lowers the floor for the coming quarter. The next results will show which is bigger. The number to watch is backlog conversion, not headline orders.

| Item | Effect on the thesis | Horizon |
|---|---|---|
| Grocery contract, about $140M | Positive: new end market, recurring software | 2 to 8 quarters |
| Largest customer re-phasing, about $45M | Negative for next quarter, neutral for the year | 1 to 2 quarters |
| Rival's 8% price cut | Mild negative: pricing pressure in mid-range | Ongoing |
| Warehouse wages up 5.1% | Positive: shorter payback for customers | Ongoing |
| Warehouse vacancy 6.9% | Negative: less urgency to automate | 2 to 4 quarters |"""

_FUNDAMENTALS = """\
### Business
Northwind builds autonomous mobile robots for warehouses and sells the software that runs them as a fleet. Hardware is 69% of revenue. Software subscriptions and service contracts are 31%, renew at 96% and are growing faster than hardware.

### Last twelve months
| Measure | Value | Change on prior year |
|---|---|---|
| Revenue | $1,284M | +24% |
| Recurring software and service revenue | $398M | +38% |
| Gross margin | 41.5% | +120 bp |
| Operating income | $190M (14.8% margin) | +31% |
| Net income | $161M | +29% |
| Earnings per share | $3.40 | +27% |
| Free cash flow | $128M | +9% |
| Order backlog | $1,460M | +31% |

### Balance sheet
Cash and short-term investments are $612M against $250M of convertible notes due in four years, so net cash is $362M, about $7.60 a share. Inventory rose 34%, faster than sales, because robots are built ahead of scheduled installations. That is why free cash flow grew 9% while earnings grew 29%. Receivables stand at 71 days of sales, up from 64.

### Quality of earnings
Two things deserve attention. The first is concentration: the three largest customers are 44% of revenue and the largest alone is 21%, down from 27% two years ago. The second is cash conversion: free cash flow was 80% of net income, down from 94%, and will stay low while the backlog is being built. Neither is a red flag by itself. Together they mean one customer's timing can move a quarter. Insider dealing was unremarkable: the finance chief sold 12,000 shares under a trading plan filed last year and a non-executive director bought 3,500.

### Valuation at the close of {close}
| Multiple | Value |
|---|---|
| Market value | {market_cap} |
| Price to earnings, trailing | {pe} |
| Price to earnings, next year's estimate | {forward_pe} |
| Enterprise value to sales | {ev_sales} |
| Free cash flow yield | {fcf_yield} |

Management guides to revenue growth of 20% to 23% next year with an operating margin of 15% to 16%. At the midpoint, earnings would be about $4.30 a share.

**Read:** a growing, cash-generative business with net cash. At {pe} times trailing earnings the price depends on that growth continuing, so backlog conversion and receivable days are the numbers to check each quarter."""

_BULL = (
    "The bear case treats one customer's calendar as a verdict on the business. Look at what the evidence "
    "says. Backlog is $1,460M, up 31%, which is more than a year of revenue already ordered. Recurring "
    "software and service revenue grew 38% and is now 31% of sales, and every robot shipped adds a "
    "subscription that renews at 96%. The grocery contract matters less for its $140M than for what it "
    "proves: Northwind can win outside logistics operators, which roughly doubles the market it can sell "
    "to. Meanwhile warehouse wages are rising 5.1% a year and the payback on an installation has shortened "
    "to 2.3 years. Customers do not cancel a project that pays for itself in under three years. They "
    "reschedule it. With $362M of net cash, the company can fund the working capital that growth needs "
    "without asking shareholders for anything.",
    "Take the bear's three points in turn. Concentration is falling, not rising: the largest customer was "
    "27% of revenue two years ago and is 21% now, and the grocery contract lowers it again. The cash-flow "
    "gap is inventory built against signed orders, not unsold stock. It reverses as the six grocery sites "
    "go live, and management has told us when. As for the price cut, the rival cut where Northwind does "
    "not compete, and Northwind's gross margin rose 120 basis points over the same year because software "
    "is a growing share of the mix. The bear is right that timing belongs to the customer. That is an "
    "argument about one quarter. Over the eight quarters in which the backlog converts, the direction is "
    "not in doubt.",
)

_BEAR = (
    "The bull is describing a good company. I am asked whether it is a good holding at {close}, which is "
    "{pe} times trailing earnings. Three facts argue for caution. One customer is 21% of revenue and has "
    "just shown that it sets the timetable: $45M left a single quarter because that customer changed its "
    "schedule. Free cash flow grew 9% while reported earnings grew 29%, because inventory is up 34% and "
    "receivables have stretched from 64 to 71 days. Growth is being bought with the balance sheet. And a "
    "larger rival has cut prices 8% at the bottom of the range, which is how margin erosion starts in "
    "hardware. The backlog the bull leans on is not revenue. It converts on the customers' schedule, and "
    "warehouse vacancy at 6.9% says those customers are in no hurry.",
    "One quarter is exactly the window in which this position will be judged, so I will not concede it. "
    "Sentiment is already where the bull wants it: nine of fourteen brokers say buy, forum posts run 2.4 "
    "to 1 bullish and the shorts have been covering. When everyone agrees, a delivery slip is not "
    "forgiven. It is punished. I accept that the inventory is built to order and that concentration is "
    "drifting down. What I do not accept is paying {pe} times earnings just before a quarter that "
    "management has already said will be $45M light. My position is not that Northwind is a bad "
    "business. It is that the next piece of news is more likely to disappoint than to surprise, and the "
    "price does not pay for that risk.",
)

_BULLISH = Stance(
    research="""\
**Recommendation**: {rating}

**Rationale**: The bull has the stronger evidence and the bear has the better sense of timing. Backlog up 31%, recurring revenue up 38% and net cash of $362M are facts about the business. The re-phased deliveries are a fact about one quarter. I give the bear two points in full: sentiment is crowded, and cash conversion has to improve as the grocery sites go live. Neither changes the direction of the next two years. {tape}

**Strategic Actions**: Build the position in two steps, not one, so that a weak quarter becomes a chance to add. Track backlog conversion and receivable days at each result. If receivables pass 80 days or the grocery go-live slips by more than a quarter, the thesis is damaged and the position should be cut, whatever the share price is doing.""",
    trader="""\
**Action**: Buy

**Reasoning**: The research plan favours owning {ticker}, and the risk is concentrated in the next result. That argues for owning less than a full position before the result and more after it. {setup} Recent volatility of {vol} a year means an ordinary week moves the shares about {weekly_move}, so the stop has to sit outside that noise.

**Entry Price**: Buy the first tranche between {entry_low} and {close}. Add the second only after the next quarterly result.

**Stop Loss**: {stop}, {stop_pct} below the close. A weekly close below that level ends the trade.

**Position Sizing**: {size_cap}, half now and half after the result.

FINAL TRANSACTION PROPOSAL: **BUY**""",
    aggressive=(
        "Half now and half later is how a desk ends up owning half a position in the stock that works. The "
        "asymmetry is plain: $1,460M of backlog against a quarter that management has already told the "
        "market will be $45M light. That shortfall is in the price. The grocery sites going live are not. "
        "If the result is merely in line, the shorts who remain, still 6.8% of the float, have to buy. I "
        "would take the whole position before the result and use the stop the trader has set. A stop "
        "exists so that we can afford to be early."
    ),
    conservative=(
        "The trader's plan is sensible and I would make it smaller. One customer is a fifth of revenue and "
        "has already moved its orders once this year. Nine of fourteen brokers say buy, so there is nobody "
        "left to upgrade and plenty of people to disappoint. At {pe} times earnings a guidance cut would "
        "cost far more than an ordinary bad day: these shares moved {max_move} in a single session within "
        "the last sixty. I would open with a quarter of the intended position, keep the stop where it is, "
        "and require the result to show receivables at or below 71 days before adding anything."
    ),
    neutral=(
        "You are both arguing about the same event from opposite ends. The aggressive case is right that "
        "the bad news about next quarter is public. The conservative case is right that a crowded stock "
        "punishes even a small miss. The trader's staging already splits that difference and I would keep "
        "it. The one change I would make is to define the second purchase: it happens only if backlog "
        "conversion is on schedule and the shares are above {stop}. That turns 'add after the result' "
        "from a hope into a rule."
    ),
    decision="""\
**Executive Summary**: {rating} on {ticker} with {size}, built in two tranches around the next quarterly result. Stop at {stop}; first objective {target}.

**Investment Thesis**: Northwind has more than a year of revenue in backlog, a subscription business growing 38% and net cash on the balance sheet. The bear's objections are about timing and crowding, and both are real: the next quarter will be about $45M light and nine of fourteen brokers are already positive. I am handling that with position size and staging, not by standing aside. {why_tier} The conservative analyst's condition is adopted: no second tranche unless receivable days are at or below 71 at the next result. A second re-phasing by the largest customer, or a slip of more than one quarter in the grocery go-live, would change my mind.

**Price Target**: {target} ({upside} above the close), which assumes the shares trade at {target_pe} times next year's earnings of about $4.30.

**Time Horizon**: Six to nine months, reviewed at each quarterly result.""",
)

_NEUTRAL = Stance(
    research="""\
**Recommendation**: Hold

**Rationale**: I accept the bull's description of the business and the bear's description of the next quarter, and at this price the two cancel out. Backlog and recurring revenue say the company will be larger in two years. The re-phased deliveries, the stretched receivables and a shareholder base that is already uniformly positive say the next piece of news is as likely to hurt as to help. {setup} That combination offers no margin of safety, and it gives no reason to sell a growing, cash-rich company either.

**Strategic Actions**: Keep what is owned and add nothing before the next result. Two things would move this to Overweight: receivable days back at or below 64, or the first grocery site going live on schedule. A second re-phasing by the largest customer would move it to Underweight.""",
    trader="""\
**Action**: Hold

**Reasoning**: Research sees the business and the timing pulling in opposite directions, and the price action gives no reason to overrule that. {setup} Recent volatility of {vol} a year means an ordinary week moves the shares about {weekly_move}, so there is no edge in trading the range ahead of the result.

**Entry Price**: No new purchases at {close}. A pullback to {buy_below} would be worth a fresh look.

**Stop Loss**: For existing holders, {stop}, {stop_pct} below the close.

**Position Sizing**: Keep existing holdings at their current weight; no new money.

FINAL TRANSACTION PROPOSAL: **HOLD**""",
    aggressive=(
        "Hold is the most expensive word on this desk. Here is a company growing 24% with $1,460M of "
        "orders in hand, and the plan is to watch. The quarter everyone fears has been announced in "
        "advance. That is when to buy, because the disappointment is already paid for. If the committee "
        "will not take a full position, take a third of one now with the trader's stop. Waiting for "
        "receivables to improve means buying after the share price has told everyone the news."
    ),
    conservative=(
        "I am comfortable with Hold, and for anyone above their intended weight I would go a step further "
        "and trim back to it. These shares moved {max_move} in one session within the last sixty, one "
        "customer is a fifth of revenue, and sentiment has no room left to improve. Nothing in the reports "
        "says the business is breaking. Nothing says we are paid to carry event risk into the result "
        "either. Patience costs us nothing here."
    ),
    neutral=(
        "The aggressive view treats the announced shortfall as fully priced. The conservative view worries "
        "about the part that has not been announced. Neither can be shown from the reports, which is what "
        "a Hold means. I would keep the plan and make the triggers explicit so that the next decision is "
        "quick: add on receivable days at or below 64 or an on-time first go-live, reduce on a second "
        "re-phasing. Until one of those happens the position should neither grow nor shrink."
    ),
    decision="""\
**Executive Summary**: Hold {ticker}. Keep existing shares at their current weight, add nothing before the next quarterly result, and act on the triggers below.

**Investment Thesis**: The debate produced agreement on the facts and disagreement only on timing. The business is growing and funded. The next quarter is known to be about $45M light. Positioning is crowded. At {close}, {pe} times trailing earnings, I do not see a price that pays for the event risk, and I do not see a reason to sell a company with this backlog. {setup_brief} I adopt the neutral analyst's triggers: upgrade on receivable days at or below 64 or an on-time first grocery go-live; downgrade on a second re-phasing by the largest customer.

**Price Target**: {fair_low} to {fair_high}, a range around the current price; no directional target.

**Time Horizon**: Until the next quarterly result, then reassess.""",
)

COMPANY = Company(
    ticker="NWR.DEMO",
    name="Northwind Robotics",
    lean=BULLISH,
    macro_indicator="policy_rate",
    ratios=_ratios,
    sentiment=_SENTIMENT,
    news=_NEWS,
    fundamentals=_FUNDAMENTALS,
    bull=_BULL,
    bear=_BEAR,
    stances={BULLISH: _BULLISH, NEUTRAL: _NEUTRAL},
    tool_results={
        "get_news": (
            "Sample headlines for {ticker}: (1) Northwind Robotics signs five-year, $140M automation "
            "contract with a national grocery chain. (2) Largest customer to spread warehouse spending "
            "over two more quarters; about $45M of deliveries move out of the coming quarter. (3) Larger "
            "rival cuts entry-level mobile robot prices by 8%."
        ),
        "get_global_news": (
            "Sample economy: policy rate held at 4.25%. Manufacturing survey 51.3 (new orders 52.8). "
            "Warehouse wages +5.1% on the year. Warehouse vacancy 6.9% (5.8% a year ago). Battery-cell "
            "contract prices -9% over the quarter."
        ),
        "get_macro_indicators": "policy_rate (sample economy): 4.25%, unchanged over the window. Wage growth 3.4% on the year.",
        "get_prediction_markets": "Sample market 'policy rate cut within twelve months': implied probability 58%.",
        "get_fundamentals": (
            "{ticker} (fictional), last twelve months: revenue $1,284M (+24%); gross margin 41.5%; "
            "operating margin 14.8%; EPS $3.40; order backlog $1,460M; net cash $362M."
        ),
        "get_balance_sheet": (
            "Cash and short-term investments $612M; convertible notes $250M; inventory +34% on the year; "
            "receivables 71 days of sales (64 a year ago)."
        ),
        "get_cashflow": "Operating cash flow $186M; capital expenditure $58M; free cash flow $128M (80% of net income).",
        "get_income_statement": "Revenue $1,284M; gross profit $533M; operating income $190M; net income $161M.",
        "get_insider_transactions": (
            "Finance chief sold 12,000 shares under a pre-arranged trading plan; a non-executive director "
            "bought 3,500 shares in the open market."
        ),
    },
)
