# Regulatory risks, in plain language

**Read this first.** This file is research by an AI system. It is not legal advice, and nobody qualified has reviewed it. Laws were read by a research team and re-checked by a second team on 18 Dec 2026; I did not re-open the statutes myself. I did re-open the data-source terms in section 6 that day.

**The single most valuable next step:** one hour with a securities lawyer in your own country, before you take money. The questions to ask are in section 9. Book it on day 1.

## The problem in one paragraph

The main output of this product is a verdict on a named stock, on a scale that runs from Sell to Buy. Several countries regulate who may give such views, even when the view is not personal to anyone. The product's defences are real but untested: it is software the buyer runs with their own model and keys, no person at the seller writes or sees the output, it takes no personal information, and it says what it is on every page. No regulator or court has ruled on a tool of this kind, as far as the research found. A disclaimer changes the label. It does not change what the product does.

Each section below has three parts: the risk, what is already in the product, and what remains your decision.

## 1. United States

**The risk.** US law treats a person as an investment adviser if, for pay, they advise others on securities or issue "analyses or reports concerning securities" as a business. Publishers are excluded, but the exclusion has three conditions that must all hold: the publication is bona fide, it is impersonal, and it is "of general and regular circulation rather than issued from time to time in response to episodic market activity". A report produced on demand for one ticker fits the third condition badly. SEC staff have also asked, about software, whether information is "organized or presented in a manner that suggests the purchase, holding, or sale" of a security. A verdict on a Sell-to-Buy scale does that. State law adds its own layer with similar wording. A rule sometimes quoted as an exemption for internet tools (rule 203A-2(e)) is a way to register, not a way to avoid being an adviser.

The counter-argument is that you sell a tool, and the buyer's own model writes the text on the buyer's own machine. It is a reasonable argument. Nobody has tested it for a tool like this.

**In the product.** No intake of holdings, goals or risk tolerance. No broker connection and no orders. Default wording is "Bull case prevails" to "Bear case prevails", with Buy and Sell terms behind a setting. A first-run acknowledgement. A notice on every memo, export and notification. No hosted service: you never see or send anyone's output.

**Your decision.** Whether to sell to buyers in the US before a US securities lawyer has looked at it. Whether the analyst-terms setting should exist at all. Whether scheduled runs that push a verdict to a chat channel, a Pro feature, change the picture.

## 2. United Kingdom

**The risk.** In the UK, advising a person on the merits of buying or selling a particular investment is a regulated activity. Authorised firms get a narrower test built around "personal recommendation". A seller who is not authorised does not get that benefit: the full test applies. The regulator's guidance, which the fact-check team could corroborate only through a search result, says that software producing specific buy, sell or hold outputs is liable to be advice, and a financial promotion, by the software's provider, unless the user "is required to use enough control over the setting of parameters". Optional settings with defaults do not obviously meet that.

**In the product.** Nothing specific to the UK. London-listed tickers are not refused.

**Your decision.** Do not target UK buyers before you have UK advice. That means no UK forums or subreddits, no pound pricing, no claims about London-listed coverage. Whether to refuse UK purchases or `.L` tickers outright is a question for the lawyer.

## 3. India

**The risk.** India regulates research analysts, and the rules reach views that are not personal. The regulations, as amended to 10 Oct 2026, define a research analyst as a person who "for consideration, is engaged in the business of providing research services". Research services include "making buy/sell/hold recommendation" on securities listed, or to be listed, on a stock exchange, "to the clients or other persons or group of persons or general public". Trading calls include "any recommendation related to securities that are not personalized or investor specific". Acting as a research analyst needs registration. On its face that reaches a paid product whose output is a buy, sell or hold view on an Indian-listed stock.

**In the product.** Not blocked by default. Tickers ending `.NS` and `.BO` work today.

**The one-line change.** In `counterthesis/vendor.json`:

```json
"blocked_suffixes": ["=F", ".NS", ".BO"]
```

Then release. Two things to know. The refusal message the app shows was written for futures, so ask for it to be reworded if you add these. And the block states your intent; it is not a lock, because the core is open source.

**Your decision.** Whether to make that change before the first release. If you live in India or expect buyers there, make this the first question for your lawyer, and make the change first: it is reversible. Either way, do not market Indian-market coverage before you have advice.

## 4. European Union

**AI Act transparency.** Since 2 Aug 2026, providers of AI systems that generate text must make sure outputs are "marked in a machine-readable format and detectable as artificially generated". The duty applies to providers outside the EU, and the open-source exemption does not cover it. *In the product:* every memo, export, API answer and webhook carries an AI-generated marker (a JSON field, an HTML meta tag, a Markdown comment), and every screen says the text is model-written. *Your decision:* keep the marker switched on and never add a way to remove it. Whether you count as the "provider" is a lawyer's question; the research team thought it likely.

**Market abuse rules.** EU law sets duties for anyone who produces or spreads "investment recommendations" to the public: fair presentation and disclosure of interests. *In the product:* every sample uses fictional companies. *Your decision:* never publish a verdict or a memo about a real ticker, on the site, in a post or in a screenshot. Buyers who publish their own memos take that on themselves.

**Advice.** The EU test for investment advice turns on a personal recommendation, which the product does not give. That is better ground than the UK or India. It is not a clearance.

**Consumer law and VAT.** With a merchant of record, the merchant sells to the buyer, charges VAT and handles the 14-day withdrawal right. Gumroad says it honours that right for EU consumers whatever the seller's policy (https://gumroad.com/help/article/51-what-is-gumroads-refund-policy, checked 18 Dec 2026). *Your decision:* keep the refund policy at 14 days. If you ever sell directly, VAT is yours from the first EU sale: [SELLING.md](SELLING.md), section 6.

**Personal data.** You will receive buyers' email addresses from the checkout provider. EU data-protection law can apply to a seller outside the EU who offers goods to people in it, with duties to inform them and, in some cases, to appoint a representative. *In the product:* no analytics, no account, no telemetry. *Your decision:* ask the lawyer what you owe for a customer list.

## 5. Commodity interests, currencies and crypto

**The risk.** US commodity rules cover advice on futures and other commodity interests. They prescribe an exact warning for any hypothetical performance, and that rule binds even advisers who are exempt from registration. A track record on a futures symbol would fall straight into it.

**In the product.** Symbols ending `=F` are refused by default, for that reason. The app's own comment in `vendor.json` says so.

**Your decision.** Currency pairs (symbols ending `=X`) and crypto pairs (such as BTC-USD) are not refused. Whether they should be is an open question for the lawyer. Each can be refused the same way as futures, by adding a suffix to `blocked_suffixes`; test the exact suffixes before a release. The email to Gumroad in [SELLING.md](SELLING.md) tells them about crypto pairs for the same reason: it is the part most likely to draw an objection.

## 6. Data-source terms

The app fetches data from each user's own machine. You do not redistribute data. That helps, but you are still selling software whose default path depends on sources with restrictive terms. I opened each of these on 18 Dec 2026.

- **Yahoo Finance, through yfinance.** Yahoo's terms bar access by "automated means" without permission and bar commercial use unless stated (https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html). The yfinance project says it is "not affiliated, endorsed, or vetted by Yahoo" and that the API "is intended for personal use only" (https://github.com/ranaroussi/yfinance). *In the product:* the data-source list says access is unofficial and limited to personal use. *Your decision:* this is the default source for prices, so it is the largest exposure here. Never publish Yahoo-derived data yourself. Tell commercial buyers plainly that the default source is for personal use and that they need their own licensed data.
- **SEC EDGAR.** Fair access is "no more than 10 requests per second" and the SEC asks clients to "declare your user agent in request headers" (https://www.sec.gov/about/developer-resources, https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data). *In the product:* a contact string under Settings. *Your decision:* make the docs tell users to set it. The engine falls back to a placeholder when they do not.
- **FRED.** The terms require this notice, placed prominently: "This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis." (https://fred.stlouisfed.org/docs/api/terms_of_use.html). *In the product:* shown in the data-source list. *Your decision:* keep it on the site's data-sources page as well.
- **Reddit.** The user agreement bars collecting data "by any means (automated or otherwise)" except as its terms allow or under a signed agreement (https://redditinc.com/policies/user-agreement). *In the product:* used only by the Sentiment analyst, which is off by default. *Your decision:* leave it off by default, and do not advertise Reddit sentiment as a feature.
- **StockTwits.** Terms last revised 10 Jul 2026, section 5: no scraping or automated extraction "except as expressly authorized by us in writing or through an approved API" (https://stocktwits.com/about/legal/terms/). Same treatment as Reddit.
- **Alpha Vantage.** Free keys are "for personal, non-commercial use, unless you and Alpha Vantage have agreed otherwise in writing" (https://www.alphavantage.co/terms_of_service/). *In the product:* off unless the user selects it and adds a key.
- **Polymarket.** Terms effective 11 Aug 2026 bar scraping with "data mining tools, robots, crawlers", and bar use of its data by a list of professional capital-markets entities that includes "financial technology companies" (https://polymarket.com/tos). *In the product:* read on any run that includes the News analyst, which is on by default. *Your decision:* ask whether this should be on by default. Until you know, do not present it as a selling point.

## 7. Marketing law

**The risk.** In the US, a seller needs proof for a claim before making it, and "your results may vary" does not rescue a claim that lacks proof. A rule in force since 21 Oct 2024 (16 CFR Part 465) bans fake reviews and testimonials, reviews bought on condition that they are positive, undisclosed reviews by insiders, and bought followers or other fake signs of popularity. It treats a one-person seller as a business. A trading-education company paid about $3 million to settle a case over earnings claims. Hypothetical performance is the most restricted kind of claim in financial marketing: the rules that bind registered advisers and commodity advisers show where regulators draw lines, even where they do not bind you. Commercial email sent to people who did not ask for it carries its own penalties.

**In the product.** A phrase list that fails the site build on banned claims. No testimonials on the site. The hypothetical-results text beside every scorecard figure. Back-dated runs kept out of the track record, because a model may already know what happened next.

**Your decision.** Everything you write yourself. [CLAIMS.md](CLAIMS.md) is the working rule. Never post your own scorecard as proof of anything. Never use a profit or performance testimonial. Never buy or swap stars, followers, upvotes or reviews. Never email people who did not ask.

## 8. Names and upstream

**The risk.** "TradingAgents" is the name of someone else's project, and since November 2026 also of a commercial product from the same organisation. A search of the US trade mark register on 18 Dec 2026 found no record for it, for the organisation's name or for COUNTERTHESIS. That was a quick search, not a clearance, and unregistered rights can exist. Their terms of service, effective 11 Nov 2026, bar building a competing product with their hosted services.

**In the product.** The engine is their Apache-2.0 code at v0.7.1. The app does not use their hosted services. The not-affiliated sentence is on every page of the site.

**Your decision.** The repository's own name still contains "TradingAgents", and so does the site address. Renaming is in [github.md](github.md); do it before anything links to the old address. Never route the product through their hosted services. If they ask you to change something about the name, change it promptly and politely.

## 9. Questions for the lawyer

Send these in advance and ask for a fixed fee for the hour. Bring the pricing page, the disclaimer page, the terms, and a memo from the sample workspace.

1. I sell a licence key for software that buyers run on their own computers with their own AI-provider keys. For a ticker the buyer types, it writes a research memo and gives a five-step verdict, worded by default as "Strong bear" to "Strong bull". I never see or send the output. Does selling this, here, require me to be registered or authorised as an investment adviser, a research analyst or anything similar?
2. Does your answer change because of any of these: a setting that words the verdict as Buy, Overweight, Hold, Underweight, Sell; a paid feature that runs analyses on a schedule and posts the verdict to the buyer's own chat channel; a paid feature that scores past verdicts against later prices and shows a hypothetical hit rate?
3. Buyers can be anywhere, through a merchant of record. Which countries should I refuse, or not market to? Is a statement in the terms enough, or do I need to block purchases?
4. Should the default build refuse tickers listed on exchanges in this country, or in the countries from question 3? I can do that with one configuration line.
5. The software refuses futures symbols. It can analyse currency pairs and crypto pairs. Should it refuse those too?
6. I plan to publish examples only for fictional companies with simulated prices. Is there anything about real tickers that I may publish on my site or my social accounts?
7. Are my disclaimers, the first-run acknowledgement and my terms of sale adequate? What would you change?
8. Do I need a registered business to sell this? Does selling through a merchant of record change my regulatory position?
9. The software has each user fetch market data from third parties under those parties' terms, one of them through an unofficial library. What is my exposure as the author if the terms forbid that use?
10. If a regulator, a payment platform or a rights holder writes to me, what do I do in the first day, and what must I never do?
11. What records should I keep from the first day?

## 10. Until you have that advice

- Launch the free core. Keep licences off sale.
- Do not target UK buyers. Do not market Indian-market coverage.
- Publish nothing about real tickers.
- Offer no hosted version, and never run it on someone else's behalf.
- Add no broker connection, no order placement, no position sizing, no questions about a user's finances.
- Say "research software" and "model opinion". Never "advice".

## Sources

Read by the research and fact-check teams on 18 Dec 2026, not re-opened for this file:

- US adviser definition and publisher exclusion: 15 U.S.C. 80b-2(a)(11), https://www.law.cornell.edu/uscode/text/15/80b-2; the Supreme Court's 1985 decision on the exclusion, 472 U.S. 181, https://www.law.cornell.edu/supremecourt/text/472/181; SEC Release IA-6050, https://www.govinfo.gov/content/pkg/FR-2022-06-22/html/2022-13307.htm; Uniform Securities Act 2002, https://www.nasaa.org/wp-content/uploads/2021/09/2002-Uniform-Securities-Act.pdf; rule 203A-2, https://www.law.cornell.edu/cfr/text/17/275.203A-2
- UK: Regulated Activities Order, article 53, https://www.legislation.gov.uk/uksi/2001/544/article/53; FCA guidance PERG 8.30, corroborated through a search result only
- India: SEBI (Research Analysts) Regulations 2014, amended to 10 Oct 2026, https://www.sebi.gov.in/sebi_data/attachdocs/oct-2026/1792127227860.pdf
- EU: AI Act article 50, through two law-firm summaries, https://www.goodwinlaw.com/en/insights/publications/2026/08/alerts-technology-dpc-eu-ai-act-transparency-obligations-now-in-force and https://www.morganlewis.com/blogs/sourcingatmorganlewis/2026/08/eu-ai-acts-transparency-rules-what-went-into-effect-on-2-august; Market Abuse Regulation articles 3 and 20; Delegated Regulation 2017/565 article 9; GDPR articles 3, 13 and 27
- US commodity rules: 17 CFR 4.14 and 4.41, https://www.law.cornell.edu/cfr/text/17/4.41
- US marketing: 16 CFR Part 465 and 16 CFR 255; the FTC's advertising FAQs and CAN-SPAM guide; the FTC's April 2022 consumer alert on Warrior Trading
- Upstream terms: https://tauric.ai/terms

Opened by me on 18 Dec 2026: the data-source terms in section 6 and the Gumroad pages cited above.

Counterthesis is an independent project built on the open-source TradingAgents v0.7.1 Python framework, used under the Apache License 2.0. It is not affiliated with, sponsored by or endorsed by Tauric Research.
