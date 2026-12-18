# Claims: what we say and what we never say

Read this before you publish anything: a post, a listing, a reply, an image.

The rule in one line: say what the software does and how it does it. Never say what it achieves.

Why this strict: the product puts a verdict next to a stock ticker. Advertising law, investment-advice rules and the checkout provider's terms all bite on claims about results. See [REGULATORY.md](REGULATORY.md) and section 7 of [SELLING.md](SELLING.md).

In this kit, `SITE_URL` and `REPO_URL` mean the values of `site_url` and `repo_url` in `site/site.json`.

## 1. What we say

These sentences are safe to paste. Change the order, not the meaning.

- Counterthesis is a self-hosted web app for multi-agent LLM stock research.
- It is built on the open-source TradingAgents v0.7.1 framework. (Then the not-affiliated sentence from section 4, on the same page.)
- You give it a ticker, a date and your own model. Analyst agents gather data, a bull and a bear argue, a risk team argues, and a final memo says which case survived, on a five-step scale.
- The output is a written memo and a model opinion.
- The app grades each past verdict against what the price did next and lists every call, misses included.
- Every figure in the track record is hypothetical. No trades are made.
- Output can be wrong or invented. Two runs on the same ticker can disagree.
- Nobody knows whether this kind of system has predictive skill, which is why the app keeps score.
- You bring your own model and your own API key. Local models through Ollama are supported.
- A run takes minutes and costs LLM tokens on your own provider account. The app shows an estimate before a run and the actual usage after, and has a per-run budget cap.
- The sample workspace opens every screen with no API key. It uses three fictional companies and simulated prices.
- The core is free and open source under Apache-2.0. Free alternatives exist, and we list them.
- Pro is a one-time payment: a perpetual licence with 12 months of updates. Covered versions keep working.
- No telemetry, no analytics, no account. (Then the list of what the app contacts, from section 7, on the same page.)

The longer description, from `counterthesis/__init__.py`, is also safe as it stands:

> A committee of AI analysts researches a stock, argues the bull case against the bear case, stress-tests the plan with a risk team and files a memo that says which case survived. Then it keeps score of its own past verdicts against what the market did next, misses included.

## 2. What we never say

1. **Results.** No returns, profit, hit-rate or accuracy figures, and no claim that it beats the market, outperforms, makes money or improves decisions. No performance numbers anywhere, not even from the sample workspace. The track record is a feature and a method, never a result.
2. **Advice words.** The output is never advice, a recommendation, signals, picks, tips, alerts to act on, or "what to buy". It is research software and the output is a model opinion.
3. **Borrowed status.** Never "AI hedge fund", "institutional-grade", "Wall Street-grade", "no look-ahead bias", "deterministic", "official", "trusted by", "used by N", "revolutionary", "game-changing", or anything like them.
4. **Invented proof.** No invented people, customers, user counts, testimonials, reviews, press quotes, awards, logos or case studies.
5. **Pressure.** No countdowns. No "limited spots" unless a real limit exists and is stated exactly. No crossed-out "was" price. Never the word "lifetime": say "perpetual licence with 12 months of updates".
6. **Other people's numbers.** Never quote the TradingAgents paper's returns, or any third party's performance figure, as evidence for this product.
7. **Their name as ours.** TradingAgents and Tauric appear only as description. Never in the product name, a logo, a domain or a headline that could read as coming from them. Never say upstream "stopped", was "abandoned" or "requires a Tauric key".
8. **Loose privacy claims.** Never "nothing leaves your machine", "fully private", "fully offline" or "fully local".
9. **Specifics we cannot stand behind.** No model named as "recommended". No dollar cost per run.
10. **Hype.** No "unlock", "supercharge", "seamless", "effortless", "leverage". No exclamation marks. No emoji. No sneering at other projects.

## 3. Good and bad sentences

- Bad: "Counterthesis finds winning stocks with AI."
  Good: "Counterthesis runs a bull-versus-bear debate between AI agents and files a memo that says which case survived."
- Bad: "Our track record proves it works."
  Good: "The track record lists every past verdict next to what the price did afterwards, misses included, and says when the sample is too small to mean anything."
- Bad: "Get AI buy and sell signals on your own server."
  Good: "A self-hosted research tool. The output is a written memo and a model opinion, not advice."
- Bad: "The official web UI for TradingAgents."
  Good: "A web UI built on the open-source TradingAgents v0.7.1 framework. Independent, and not affiliated with Tauric Research."
- Bad: "Nothing leaves your machine."
  Good: "No telemetry. The app contacts your LLM provider and the data sources listed under Settings, Data sources."
- Bad: "Lifetime licence, was $299, now $149."
  Good: "$149 once. A perpetual licence with 12 months of updates." (Use the price in `site/site.json`.)
- Bad: "Only a few spots left."
  Good, and only while it is true: "The founder code works for the first 100 Pro licences. After that the price is $149."
- Bad: "Trusted by investors everywhere."
  Good: say nothing about who uses it.
- Bad: "Upstream abandoned the Python version."
  Good: "Upstream's main branch has been a different product, a TypeScript terminal agent, since v1.0.0 on 24 Nov 2026. The Python line continues as the 0.7.x branch, which is what Counterthesis is built on."
- Bad: "Better than the other web UIs."
  Good: "Free alternatives exist. Here is what each one does, with a link and the date we checked."
- Bad: "A run costs about ten cents."
  Good: "Cost depends on the models you choose. The app shows an estimate before each run and the actual usage after."
- Bad: "Back-tested with no look-ahead bias."
  Good: "For past dates the models may already know what happened, so back-dated runs are kept out of the track record."

## 4. Exact disclaimer texts

Copied from `counterthesis/notices.py` on 18 Dec 2026 (`NOTICES_VERSION` 2026-12-18). Paste them unchanged. Do not write shorter or friendlier variants. If that file has changed since, the file wins.

**Not affiliated.** Goes on every page, listing or post that names TradingAgents or Tauric.

> Counterthesis is an independent project built on the open-source TradingAgents v0.7.1 Python framework, used under the Apache License 2.0. It is not affiliated with, sponsored by or endorsed by Tauric Research.

**Short disclaimer.** Goes in the Gumroad product description, the Product Hunt first comment, long posts and any listing with room for it.

> Counterthesis is research software, not an investment adviser. Reports are generated by AI models you configure and can be wrong or incomplete. Nothing here is investment advice or a recommendation to buy, sell or hold any security, and nothing is tailored to your circumstances. You are solely responsible for your decisions. Investing involves risk, including loss of principal.

**Footer disclaimer** (183 characters). For short listings, and as the last line or first reply of a short post.

> Research software, not an investment adviser. AI-generated reports can be wrong or incomplete. Nothing here is investment advice or a recommendation to buy, sell or hold any security.

**One line** (131 characters). For any post or image caption that shows a memo or a verdict.

> AI-generated research from software you run yourself. Not investment advice and not a recommendation to buy, sell or hold anything.

**No telemetry.** Use it only together with the list in section 7.

> Counterthesis has no usage analytics and no telemetry. It contacts only the services listed under Data sources, and nothing is sent to the people who make it. The one request related to licensing is the Gumroad licence check described there, which happens only if you enter a Gumroad licence key.

**FRED notice.** Wherever FRED is named as a data source.

> This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis.

**Hypothetical results.** The app prints this beside every scorecard figure. If any image of yours shows part of the Track record screen, this text must be readable in the same image. The app fills in the last clause with the number of calls.

> Hypothetical results. This scorecard compares past model verdicts with later market prices. No trades were actually made. Hypothetical results have inherent limitations: they are prepared with the benefit of hindsight, ignore commissions, slippage, taxes and liquidity, and here rest on [the number of calls]. No representation is made that any account will or is likely to achieve profits or losses similar to those shown. Past results do not predict future results.

**Report disclaimer.** The app prints a long notice on every memo, export, API answer and webhook. It begins "Important: AI-generated research, not investment advice." Never crop it out of a memo image, and never remove the AI-generated marker from an export.

## 5. Screenshots

1. Sample workspace only: the three fictional companies with `.DEMO` tickers and the fictional benchmark `MKT.DEMO`. Never a real ticker.
2. Say so in the caption every time: "Sample workspace: fictional companies, simulated prices."
3. Never quote a scorecard figure in copy, a caption, alt text or a headline, even one from the sample workspace.
4. A Track record image is allowed only if the hypothetical-results text is readable in it and the image is not cropped to a number. Prefer the list of calls with the misses visible. If in doubt, show the Run or Memo screen instead.
5. A memo image keeps its notice and its AI-generated marker.
6. Only real screens from the released version. No mock-ups, no "before and after", no "it called this one" images.

## 6. Testimonials and reviews

- None at launch. There are no users to quote.
- Never a performance or profit testimonial, from anyone, ever. If someone writes "it made me money", do not repost it, quote it or thank them for it in public.
- Never paid, swapped or AI-written reviews. Never review your own product. Never ask friends or family to.
- Never offer anything in exchange for a rating, a star, an upvote or a review.
- Later, if a stranger writes publicly about the software itself (the install, the screens, how they use it for research), you may link to their post with their permission, unedited.
- Gumroad may show buyer ratings and send buyers its own review reminder. Leave that alone. Do not ask anyone for a good one.

Sources: Gumroad Terms of Service, section 14 (xiv), which bars invented or undisclosed incentivised reviews and applies to any site or account you control (https://gumroad.com/terms, checked 18 Dec 2026). The US rule on fake reviews, 16 CFR Part 465, was read by the research team on 18 Dec 2026; see [REGULATORY.md](REGULATORY.md).

## 7. Privacy claims

"No telemetry" is always followed, on the same page, by what the app does contact:

- your LLM provider, on every run;
- Yahoo Finance, through the yfinance library;
- SEC EDGAR;
- Polymarket public data;
- FRED, only with your own free key;
- Reddit and StockTwits, only when you add the Sentiment analyst, which is off by default;
- Alpha Vantage, only if you select it and add your own key;
- Gumroad, only to verify a Gumroad licence key, about once a week;
- webhooks you create yourself.

The full list is `DATA_SOURCES` in `counterthesis/notices.py`, and in the app under Settings, Data sources.

## 8. Comparisons

- Only facts, each with a source link and the date you checked it.
- Fair, and without sneering. Link to the other project.
- Say plainly that free alternatives exist.
- No prices of other products unless you loaded their own pricing page that day.

## 9. Before you press publish

1. Does it state or hint at a result? Cut it.
2. Does it call the output anything other than research, a memo, a verdict or a model opinion? Fix it.
3. Does it name TradingAgents or Tauric? Then the not-affiliated sentence is on the same page.
4. Does it say "no telemetry"? Then the list from section 7 is on the same page.
5. Any user count, any quote from a person, any "was" price, any deadline? Cut it unless it is real and exact.
6. Any image? Sample companies, caption says so, no scorecard figure quoted.
7. Any comparison? Link, date, fair.
8. Any email address, personal name or country? Remove it.
9. Read it aloud. If it sounds like an advert, write it plainer.
