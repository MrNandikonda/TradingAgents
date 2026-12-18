// Hand-written sample memo for NWR.DEMO, Northwind Robotics (fictional).
// Every company, customer and figure is invented. `f` carries figures computed
// from the simulated price series so the prose agrees with the chart.
"use strict";

const NAME = "Northwind Robotics";

const market = (f) => `*Sample analysis. ${NAME} is a fictional company and every figure in this memo is simulated.*

## Price action

${f.ticker} closed at **${f.close}** on ${f.date}, ${f.chg1w} over the past five sessions and ${f.chg3m} over three months. The stock trades ${f.rel50} its 50-day average and ${f.rel200} its 200-day average.

| Indicator | Reading | What it says |
| --- | ---: | --- |
| Close | ${f.close} | ${f.cap(f.fromHigh)} the 52-week high of ${f.hi52} |
| 50-day average | ${f.sma50} | Price is ${f.rel50} it |
| 200-day average | ${f.sma200} | Price is ${f.rel200} it |
| RSI (14) | ${f.rsi} | ${f.rsiRead} |
| Average true range (14) | ${f.atr} | About ${f.atrPct} of price a day |
| 52-week range | ${f.lo52} to ${f.hi52} | Price sits in the ${f.rangeThird} third |

## Trend and momentum

${f.trendSentence} Volume on up days has run ahead of volume on down days since the third-quarter results, which is what accumulation looks like. The last two pushes toward the high were made on lighter volume than the one before.

## Levels to watch

- **Support:** ${f.supports}.
- **Resistance:** ${f.hi52}, the 52-week high.

## Read

Constructive, with momentum that is no longer accelerating. A daily close below ${f.floor} would undo the autumn breakout and is the point where this read is wrong.`;

const sentiment = () => `**Overall Sentiment:** **Mildly Bullish** (Score: 6.2/10)
**Confidence:** Medium

## Source by source

- **News flow (41 articles, 30 days):** 23 positive, 12 neutral, 6 negative. The positive pieces cluster around the grocery contract. The negative ones are almost all about the gripper retrofit.
- **Retail forums (sample feed, 318 posts):** a bullish-to-bearish ratio of 1.8 to 1, down from 2.6 to 1 a month ago. Enthusiasm is cooling as the price nears its high.
- **Analyst commentary (sample feed):** two estimate increases and one downgrade on valuation since the results.

## Where the sources disagree

Professional commentary is more cautious than the forums. The downgrade does not dispute the growth; it argues the price already pays for it. Forum posts barely mention the competitor's price cut, which the trade press treats as the main story of the month.

## Themes

1. The backlog and the grocery contract as proof that demand is broadening beyond parcel carriers.
2. Whether recurring software revenue deserves a higher multiple than hardware.
3. The retrofit, read by sceptics as a first sign of quality slipping under delivery pressure.

| Signal | Direction | Source | Evidence |
| --- | --- | --- | --- |
| Contract coverage | Positive | News | 23 of 41 articles favourable |
| Retail enthusiasm | Positive, fading | Forums | Ratio 1.8 to 1, was 2.6 to 1 |
| Valuation worry | Negative | Analysts | One downgrade citing price |
| Retrofit coverage | Negative | News | 5 of 6 negative articles |`;

const news = (f) => `## Company news

- **${f.d(-42)}: third-quarter results.** Revenue rose 18% year on year to 371 million. Recurring software and service revenue reached 31% of the total, up from 26%. Management raised the low end of its full-year range.
- **${f.d(-23)}: grocery contract.** Harbor & Vine Grocers (fictional) signed a five-year agreement to automate 14 distribution centres. The company put the value at more than 400 million over the life of the contract.
- **${f.d(-16)}: gripper retrofit.** A voluntary retrofit of an older picking-arm gripper after two reported jams. The cost is estimated at 18 million and is already provisioned.
- **${f.d(-9)}: finance chief to leave.** The chief financial officer will step down in March. A search is under way and the controller will act in the interim.
- **${f.d(-6)}: competitor pricing.** Tessellate Automation (fictional) cut list prices on its mid-range mobile robot by 8%.

## Macro backdrop

The sample macro feed shows policy rates on hold for a third meeting, a manufacturing survey at 51.8 (expanding, but more slowly) and warehouse vacancy edging up from a low base. Capital spending intentions among logistics operators rose for the second quarter in a row.

## What to watch next

| Event | When | Why it matters |
| --- | --- | --- |
| Fourth-quarter results | Early February | First read on pricing after the competitor's cut |
| Retrofit completion | End of January | Closes the quality question or widens it |
| New finance chief named | Before March | Continuity of the margin targets |

The news is net positive on demand and net negative on pricing and execution. Nothing published so far settles either.`;

const fundamentals = (f) => `## Snapshot

| Measure | Trailing 12 months | A year earlier |
| --- | ---: | ---: |
| Revenue | 1,420 m | 1,203 m |
| Revenue growth | 18.0% | 14.2% |
| Recurring share of revenue | 31% | 26% |
| Gross margin | 41.2% | 39.5% |
| Operating margin | 9.8% | 7.9% |
| Free cash flow | 96 m | 61 m |
| Net cash | 210 m | 164 m |
| Order backlog | 1,900 m | 1,532 m |

## Quality of the growth

Growth is led by orders already in the backlog, which covers about 16 months of revenue. Recurring software and service revenue grew 40% and carries a gross margin near 68%, against 29% for hardware. That shift in mix explains most of the margin gain.

## Balance sheet and cash

No financial debt, 210 million of net cash and capital spending at 3.1% of revenue. Working capital absorbed 38 million as inventory was built ahead of the grocery roll-out.

## Valuation

At ${f.close} the shares trade on roughly 34 times forward earnings and 3.6 times enterprise value to sales, a premium of about 30% to the sample peer group.

## Concerns

- The three largest customers account for 46% of revenue.
- Hardware gross margin fell 110 basis points in the latest quarter.
- The sample insider feed shows two sales by directors after the results and no purchases.`;

const bull = (f) => [
  `The case rests on visibility. A backlog of 1.9 billion covers sixteen months of revenue, the grocery contract takes Northwind outside parcel carriers for the first time, and recurring revenue is growing at 40% with margins more than twice those of hardware. This is a business whose mix improves while it grows.

The chart agrees. The stock is ${f.rel50} its 50-day average and buyers have defended every pullback since the results. I would rather own it here than wait for a discount the market has not offered in two months.`,
  `My colleague leans on concentration and on a competitor's price cut. Concentration is falling, not rising: the grocery contract alone takes the top-three share below 40% once it ramps. On pricing, Tessellate cut the mid-range robot, where Northwind earns the least. Northwind's margin gain comes from software attached to an installed base, which a competitor cannot discount away.

The retrofit cost 18 million, was provisioned at once and concerned an older gripper. That is how a careful company behaves.`,
  `On valuation: 34 times earnings is a full price for a hardware company and a fair one for a company whose recurring share rises five points a year. If recurring revenue reaches 40% of sales by 2028, the peer comparison changes.

I accept the point about fading momentum and would size the position for it instead of arguing the price cannot fall. The thesis is wrong if hardware margin keeps sliding next quarter. Until then the evidence favours owning the shares.`,
];

const bear = (f) => [
  `Visibility is not the same as value. The backlog was just as visible three months ago, and the shares have moved ${f.chg3m} since. At 34 times forward earnings the price already assumes the mix keeps shifting without interruption.

Meanwhile 46% of revenue comes from three customers, a competitor has just cut prices by 8%, the company is retrofitting a product in the field and the finance chief is leaving. Any one of these is manageable. All four, at a 30% premium to peers, is a thin margin of safety.`,
  `The grocery contract reduces concentration only after it ramps, and it ramps over five years. Until then the top three customers still decide the year. On pricing, hardware gross margin already fell 110 basis points last quarter, before Tessellate's cut took effect. Software cannot be attached to robots that are not sold.

And directors sold shares after the results. The people who know the order book best were sellers below today's price.`,
  `I am not arguing the business is poor. I am arguing the price leaves no room for an ordinary disappointment. The last two attempts on the high came on lighter volume, and the next hard information, fourth-quarter pricing, is seven weeks away.

A smaller position with a stop under ${f.floor} respects both cases. A full position here pays for the bull case in advance.`,
];

const aggressive = (f) => [
  `Two thirds of a standard position is timid for a company with sixteen months of revenue already ordered. The plan's own stop limits the loss to about ${f.stopPct}. With risk that well defined I would take the full allocation now and let the stop do its job.`,
  `The conservative view treats a provisioned 18 million retrofit and a planned finance handover as if they broke the thesis. They do not. Waiting for fourth-quarter margins means buying after the information is public, at whatever price it produces. The tranches are fine. Shrinking them is not.`,
  `I will concede staging. I will not concede size: if the committee believes Overweight, 3% is the least that expresses it. Keep the stop where it is and do not tighten it into ordinary volatility of ${f.atrPct} a day.`,
];

const conservative = (f) => [
  `The premium to peers is 30% and insiders have been sellers. Half the proposed size, entered only on a pullback toward ${f.sma50}, keeps the idea alive without paying today's price for it. A stop ${f.stopPct} away is little comfort if the stock gaps through it on a margin miss.`,
  `Gap risk is the point the aggressive case skips. Results arrive in early February, between the two tranches. I would hold the second tranche until after that report, whatever the price, and cap the total at 2% until hardware margin is known.`,
  `If the committee keeps 3%, make the second tranche conditional on the margin print and write the condition down now. A rule agreed in advance is worth more than a judgement made on the day.`,
];

const neutral = () => [
  `Both colleagues are describing the same trade with different tolerances. The plan as written, 3% in two tranches with a stop under last month's low, already sits between them. The open question is the timing of the second tranche.`,
  `I side with the conservative view on one thing: the second tranche should wait for fourth-quarter results. I side with the aggressive view on another: the first tranche should not wait for a pullback that may not come.`,
  `Proposal: 1.5% now, 1.5% after results if hardware gross margin is flat or better, stop unchanged. That keeps the upside the bull identified and turns the bear's main risk into a condition instead of a surprise.`,
];

const decisions = {
  OVERWEIGHT: (f) => ({
    research: `**Recommendation**: Overweight

**Rationale**: Both sides agree on the facts and disagree on the price. The bull case is the better supported of the two: the backlog, the shift toward recurring revenue and the balance sheet are documented, while the bear's strongest points, pricing pressure and execution, are risks that have not yet shown in the numbers beyond one quarter of hardware margin. The bear is right that the valuation leaves little room for error and that momentum has stopped accelerating. That is why this is Overweight and not Buy.

**Strategic Actions**: Build a position below a standard allocation, about two thirds of it, in two tranches. Add the remainder only if fourth-quarter hardware margin holds. Treat a close below ${f.floor} as the point to step aside.`,
    trader: `**Action**: Buy

**Reasoning**: The research plan calls for a measured long. The stock is above both moving averages, with support defined by the 50-day average and last month's low, so risk can be set precisely. Entering in two tranches respects the fading momentum the bear identified.

**Entry Price**: ${f.entry}

**Stop Loss**: ${f.stop}

**Position Sizing**: 3% of portfolio in two tranches of 1.5%

FINAL TRANSACTION PROPOSAL: **BUY**`,
    final: `**Rating**: Overweight

**Executive Summary**: Own a position below standard size. Buy 1.5% now near ${f.entry} and a further 1.5% after fourth-quarter results if hardware gross margin is flat or better. Exit on a daily close below ${f.stop}. Review in six to nine months or on the results, whichever comes first.

**Investment Thesis**: The evidence for the business is stronger than the evidence against it: a backlog covering sixteen months of revenue, recurring revenue growing at 40% with roughly twice the margin of hardware, no debt and rising free cash flow. The evidence against the price is also real: 34 times forward earnings, three customers at 46% of revenue, one quarter of falling hardware margin, a competitor's price cut and director sales.

The debate did not resolve the pricing question and nothing published before February will. The risk desk's compromise turns that open question into a condition for the second tranche, which is the right way to hold a good company at a full price.

**Price Target**: ${f.target}

**Time Horizon**: 6-9 months`,
  }),
  BUY: (f) => ({
    research: `**Recommendation**: Buy

**Rationale**: The bear case depends on pricing pressure that has not appeared in the order book, while the bull case rests on a backlog and a mix shift that are already reported. With the stock ${f.fromHigh} its high after a quiet week, the price asks less of the thesis than it did a month ago.

**Strategic Actions**: Take a standard allocation in one purchase. Review at fourth-quarter results.`,
    trader: `**Action**: Buy

**Reasoning**: The plan is a standard long with support close by at the 50-day average. One purchase is simpler than staging while the stock is consolidating.

**Entry Price**: ${f.entry}

**Stop Loss**: ${f.stop}

**Position Sizing**: 4% of portfolio

FINAL TRANSACTION PROPOSAL: **BUY**`,
    final: `**Rating**: Buy

**Executive Summary**: Take a standard position near ${f.entry} with a stop on a daily close below ${f.stop}. Review at fourth-quarter results.

**Investment Thesis**: Backlog cover of sixteen months, recurring revenue growing at 40% and a debt-free balance sheet outweigh a valuation that is full but not extreme for this growth. The risk desk asked for a smaller size; the committee judged the stop close enough to carry a standard one.

**Price Target**: ${f.target}

**Time Horizon**: 6-9 months`,
  }),
};

module.exports = { name: NAME, market, sentiment, news, fundamentals, bull, bear, aggressive, conservative, neutral, decisions };
