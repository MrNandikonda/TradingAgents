// Hand-written sample memo for ORB.DEMO, Orbis Freight (fictional).
// Every company and figure is invented.
"use strict";

const NAME = "Orbis Freight";

const market = (f) => `*Sample analysis. ${NAME} is a fictional company and every figure in this memo is simulated.*

## Price action

${f.ticker} closed at **${f.close}** on ${f.date}, ${f.chg1w} over the past five sessions and ${f.chg3m} over three months. The stock trades ${f.rel50} its 50-day average and ${f.rel200} its 200-day average.

| Indicator | Reading | What it says |
| --- | ---: | --- |
| Close | ${f.close} | Inside the 52-week range of ${f.lo52} to ${f.hi52} |
| 50-day average | ${f.sma50} | Price is ${f.rel50} it |
| 200-day average | ${f.sma200} | Price is ${f.rel200} it |
| RSI (14) | ${f.rsi} | ${f.rsiRead} |
| Average true range (14) | ${f.atr} | About ${f.atrPct} of price a day |

## Trend

The 50-day average (${f.sma50}) and the 200-day average (${f.sma200}) are close together and the stock has crossed both several times this quarter. That is a range, not a trend.

## Read

Neutral. A range rewards patience more than conviction. The edges, ${f.lo52} and ${f.hi52}, are where the next information will come from.`;

const sentiment = () => `**Overall Sentiment:** **Neutral** (Score: 5.1/10)
**Confidence:** High

## Source by source

- **News flow (33 articles, 30 days):** 11 positive, 14 neutral, 8 negative, mostly routine coverage of the wage agreement and the terminal programme.
- **Retail forums (sample feed, 142 posts):** income investors discussing the dividend. Little disagreement and little excitement.
- **Analyst commentary (sample feed):** no rating changes.

| Signal | Direction | Source | Evidence |
| --- | --- | --- | --- |
| Wage agreement | Mixed | News | Removes strike risk, adds cost |
| Dividend interest | Positive | Forums | 2.6% yield widely cited |
| Estimate revisions | Neutral | Analysts | No changes in 30 days |`;

const news = (f) => `## Company news

- **${f.d(-31)}: wage agreement.** Drivers ratified a three-year agreement with rises of 4% a year. It removes the risk of a strike and adds about 30 million of annual cost.
- **${f.d(-18)}: terminal programme.** Two new terminals opened on schedule. Management expects better trailer loading on the lanes they serve.
- **${f.d(-7)}: fuel surcharge.** The surcharge table was updated, as it is every quarter.

## Macro backdrop

The sample macro feed shows industrial production flat and freight tonnage down 1.2% on the year. Pricing across the sector has held up better than volume.

## What to watch next

| Event | When | Why it matters |
| --- | --- | --- |
| Contract renewals | First quarter | Whether prices cover the wage rises |
| Tonnage report | Monthly | Volume is the weak part of the story |`;

const fundamentals = (f) => `## Snapshot

| Measure | Trailing 12 months | A year earlier |
| --- | ---: | ---: |
| Revenue | 2,050 m | 1,990 m |
| Revenue growth | 3.0% | 5.4% |
| Operating ratio | 91.4% | 90.8% |
| Free cash flow | 88 m | 104 m |
| Net debt to EBITDA | 1.2x | 1.1x |
| Dividend yield | 2.6% | 2.4% |

## Reading the numbers

The operating ratio, costs as a share of revenue, moved the wrong way by 60 basis points as volume softened. Prices rose 4.1%, enough to cover wages this year. The balance sheet is sound and the dividend is covered twice by free cash flow.

## Valuation

At ${f.close} the shares trade on about 15 times earnings, in line with their five-year average.`;

const bull = () => [
  `Orbis has held prices through a soft patch, which is the hard part of this business. The new terminals improve trailer loading on its densest lanes, the wage agreement removes strike risk for three years and the dividend is covered twice. When volume turns, the operating ratio improves quickly because the network is already paid for.`,
];

const bear = () => [
  `Nothing here is broken and nothing is improving. Tonnage is falling, the wage agreement adds 30 million of cost a year, and the operating ratio has worsened for three quarters. At 15 times earnings the shares are priced for the recovery the bull describes and offer no discount for waiting. There are better uses of the same capital until volume turns.`,
];

const aggressive = () => [
  `A range-bound stock with a covered dividend is a reasonable place to wait, but waiting is all it is. I would hold the existing weight and not add until tonnage turns positive.`,
];

const conservative = () => [
  `Agreed on holding. The balance sheet gives no cause to sell and the wage agreement gives no cause to buy.`,
];

const neutral = (f) => [
  `Hold at benchmark weight. Add above ${f.hi52} on rising volume. Reduce if the operating ratio passes 92%.`,
];

const decisions = {
  HOLD: (f) => ({
    research: `**Recommendation**: Hold

**Rationale**: The two cases are evenly matched and both analysts know it. Pricing discipline and a sound balance sheet on one side, falling volume and rising wages on the other. The evidence is balanced after weighing, which is the one situation in which Hold is the right call.

**Strategic Actions**: Keep the existing weight. Set alerts at ${f.lo52} and ${f.hi52}.`,
    trader: `**Action**: Hold

**Reasoning**: No transaction is proposed. The stock sits in the middle of a range and the research plan sees no edge in either direction.

**Entry Price**: not provided

**Stop Loss**: not provided

**Position Sizing**: Unchanged

FINAL TRANSACTION PROPOSAL: **HOLD**`,
    final: `**Rating**: Hold

**Executive Summary**: Keep the current weight and collect the dividend. Look again when tonnage turns, or if the price leaves the range between ${f.lo52} and ${f.hi52}.

**Investment Thesis**: Prices are holding and the balance sheet is sound, but volume is falling and wages are rising. With the shares at their average valuation, neither side of the debate has the stronger evidence.

**Price Target**: not provided

**Time Horizon**: 6-12 months`,
  }),
  OVERWEIGHT: (f) => ({
    research: `**Recommendation**: Overweight

**Rationale**: At ${f.close} the shares sit near the bottom of their range with the wage dispute still open. The bull's argument that a settlement removes the largest risk carried more weight than the bear's volume worry.

**Strategic Actions**: Add a quarter of a standard allocation to the existing weight. Review when the wage vote is in.`,
    trader: `**Action**: Buy

**Reasoning**: A modest addition near the bottom of the range, with the range low as the reference point for risk.

**Entry Price**: ${f.entry}

**Stop Loss**: ${f.stop}

**Position Sizing**: Add 1% of portfolio

FINAL TRANSACTION PROPOSAL: **BUY**`,
    final: `**Rating**: Overweight

**Executive Summary**: Add 1% near ${f.entry}. Exit the addition on a daily close below ${f.stop}.

**Investment Thesis**: The price is near the low of its range while the main uncertainty, the wage vote, has a date. A covered dividend pays for the wait.

**Price Target**: ${f.target}

**Time Horizon**: 3-6 months`,
  }),
  // The Portfolio Manager declined to commit: a completed run with no rating.
  NONE: () => ({
    research: `**Recommendation**: Hold

**Rationale**: The debate was even, and one input could not be checked: the fundamentals feed returned figures that do not match the period in the news report. A recommendation built on unverified margins is worth little.

**Strategic Actions**: Keep the existing weight until the figures are confirmed.`,
    trader: `**Action**: Hold

**Reasoning**: No transaction while the margin figures are in question.

**Entry Price**: not provided

**Stop Loss**: not provided

**Position Sizing**: Unchanged

FINAL TRANSACTION PROPOSAL: **HOLD**`,
    final: `**Decision**: No call this time.

**Executive Summary**: The committee is not committing to a position on this evidence. The operating ratio in the fundamentals report (91.4%) and the one implied by the news report (about 93%) cannot both be right, and the difference decides the case.

**What would settle it**: Run the analysis again once the quarterly filing is available, or with a second fundamentals source configured. If the lower figure is confirmed the debate favours holding; if the higher one is, it favours reducing.

**Time Horizon**: not provided`,
  }),
};

module.exports = { name: NAME, market, sentiment, news, fundamentals, bull, bear, aggressive, conservative, neutral, decisions };
