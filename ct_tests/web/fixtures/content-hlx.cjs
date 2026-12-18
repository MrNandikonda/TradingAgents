// Hand-written sample memo for HLX.DEMO, Helix Biologics (fictional).
// Every company, customer and figure is invented.
"use strict";

const NAME = "Helix Biologics";

const market = (f) => `*Sample analysis. ${NAME} is a fictional company and every figure in this memo is simulated.*

## Price action

${f.ticker} closed at **${f.close}** on ${f.date}, ${f.chg1w} over the past five sessions and ${f.chg3m} over three months. The stock trades ${f.rel50} its 50-day average and ${f.rel200} its 200-day average.

| Indicator | Reading | What it says |
| --- | ---: | --- |
| Close | ${f.close} | ${f.cap(f.fromLow)} the 52-week low of ${f.lo52} |
| 50-day average | ${f.sma50} | Price is ${f.rel50} it |
| 200-day average | ${f.sma200} | Price is ${f.rel200} it |
| RSI (14) | ${f.rsi} | ${f.rsiRead} |
| Average true range (14) | ${f.atr} | About ${f.atrPct} of price a day |

## Trend

${f.trendSentence} Rallies since the summer have stalled near the 50-day average, and the latest one lasted two sessions.

## Read

Weak. The burden of proof is on buyers: a close above ${f.sma50} would be the first evidence that the selling is spent.`;

const sentiment = () => `**Overall Sentiment:** **Mildly Bearish** (Score: 3.9/10)
**Confidence:** Medium

## Source by source

- **News flow (27 articles, 30 days):** 5 positive, 9 neutral, 13 negative. The lost customer programme and the plant delay account for most of the negative count.
- **Retail forums (sample feed, 96 posts):** thin and split. Most bullish posts argue the shares are "too cheap to sell".
- **Analyst commentary (sample feed):** three estimate cuts, no upgrades.

## Themes

1. Whether the new chief executive's cost programme arrives before the covenant test.
2. Customers moving late-stage work in-house.

| Signal | Direction | Source | Evidence |
| --- | --- | --- | --- |
| Estimate revisions | Negative | Analysts | Three cuts in 30 days |
| Cost programme | Positive | News | 45 million of savings announced |
| Retail interest | Neutral | Forums | 96 posts, no clear lean |`;

const news = (f) => `## Company news

- **${f.d(-38)}: customer programme lost.** Calder Therapeutics (fictional) will move a late-stage programme to its own plant. It was about 9% of Helix's revenue.
- **${f.d(-27)}: plant delay.** The new fill-finish line will open two quarters later than planned because of a validation finding.
- **${f.d(-14)}: cost programme.** The chief executive, in the job since October, announced 45 million of annual savings and a review of the site network.

## Macro backdrop

The sample macro feed shows biotech funding flat on the quarter and policy rates on hold. Neither helps demand for outsourced manufacturing in the near term.

## What to watch next

| Event | When | Why it matters |
| --- | --- | --- |
| Covenant test | Second quarter | Net debt is 3.4 times earnings against a 4.0 limit |
| Fill-finish validation | By mid-year | Capacity customers have asked for |`;

const fundamentals = (f) => `## Snapshot

| Measure | Trailing 12 months | A year earlier |
| --- | ---: | ---: |
| Revenue | 612 m | 651 m |
| Revenue growth | -6.0% | 4.1% |
| Plant utilisation | 61% | 74% |
| Gross margin | 24.8% | 31.0% |
| Free cash flow | -42 m | 12 m |
| Net debt | 340 m | 281 m |
| Net debt to EBITDA | 3.4x | 2.3x |

## Reading the numbers

Fixed plant costs fall on fewer batches, so each point of lost utilisation costs roughly half a point of gross margin. Cash is leaving the business while the new line is unfinished.

## Valuation

At ${f.close} the shares trade at 0.9 times book value. That is cheap only if the assets earn their cost of capital again.`;

const bull = () => [
  `The price already assumes a great deal goes wrong. At 0.9 times book the market values the plants at less than they cost to build. A cost programme worth 45 million a year is equal to more than half of last year's operating profit, the fill-finish line adds capacity that customers have asked for, and utilisation at 61% leaves room to recover without new investment. It does not take good news to lift a stock priced like this, only less bad news.`,
];

const bear = () => [
  `Cheap against book is no protection when earnings are falling toward a covenant. Net debt is 3.4 times earnings against a limit of 4.0, cash flow is negative and the line that was meant to help is two quarters late. A customer worth 9% of revenue has just shown that programmes can leave. The savings are a plan. The debt is a fact.`,
];

const aggressive = () => [
  `If the committee is negative it should say so with size. The covenant test is a dated event and the trend is down. Stand well below benchmark weight until the test has passed.`,
];

const conservative = () => [
  `I agree on direction and would add one caution: a stock at 0.9 times book can jump on any refinancing headline. Keep whatever is held small enough that such a jump does not matter.`,
];

const neutral = () => [
  `Hold less than the benchmark and review at the covenant test. Lifting the rating before that date needs evidence of utilisation above 65%, not a plan to reach it.`,
];

const decisions = {
  UNDERWEIGHT: (f) => ({
    research: `**Recommendation**: Underweight

**Rationale**: The bull is right that the price is low and wrong about why that matters. Value needs time, and the covenant test in the second quarter may not grant it. The bear's facts, leverage, cash burn and a departing customer, are on the balance sheet today. The savings and the new line are still promises.

**Strategic Actions**: Hold less than a benchmark weight. Revisit after the covenant test or on evidence that utilisation has turned.`,
    trader: `**Action**: Sell

**Reasoning**: Reduce toward the research plan's underweight. The trend is down and rallies have stalled at the 50-day average, so strength near ${f.sma50} is the place to sell.

**Entry Price**: not provided

**Stop Loss**: not provided

**Position Sizing**: Reduce to half of benchmark weight

FINAL TRANSACTION PROPOSAL: **SELL**`,
    final: `**Rating**: Underweight

**Executive Summary**: Hold half of a benchmark weight. Use rallies toward ${f.sma50} to reduce. Revisit at the covenant test in the second quarter.

**Investment Thesis**: Leverage of 3.4 times earnings against a 4.0 limit, negative free cash flow and a delayed plant leave little room for error. The low valuation is real but does not pay the interest. The cost programme could change the picture, and the committee will look again when there is evidence in the numbers.

**Price Target**: ${f.target}

**Time Horizon**: 3-6 months`,
  }),
  SELL: (f) => ({
    research: `**Recommendation**: Sell

**Rationale**: The loss of the Calder programme takes utilisation below the level at which the covenant holds on the company's own guidance. The bull offered valuation and no catalyst.

**Strategic Actions**: Exit the position. Do not re-enter before the covenant test.`,
    trader: `**Action**: Sell

**Reasoning**: The research plan is an exit. Sell into any strength over the coming week.

**Entry Price**: not provided

**Stop Loss**: not provided

**Position Sizing**: Sell the full position

FINAL TRANSACTION PROPOSAL: **SELL**`,
    final: `**Rating**: Sell

**Executive Summary**: Exit. The risk of a covenant breach in the second quarter is not paid for at ${f.close}.

**Investment Thesis**: With the Calder programme gone, earnings cover of the debt falls toward the limit before the savings arrive. The committee prefers to watch from outside until the test has passed.

**Price Target**: ${f.target}

**Time Horizon**: 3-6 months`,
  }),
};

module.exports = { name: NAME, market, sentiment, news, fundamentals, bull, bear, aggressive, conservative, neutral, decisions };
