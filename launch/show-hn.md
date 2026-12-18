# Show HN: rules, facts and an outline

**There is no draft post in this file, and no draft comment or title. That is deliberate.** Hacker News bans generated and AI-edited text. This kit was written by an AI system. So: copy no sentence from this kit into HN. Use the facts. Write every word yourself.

`SITE_URL` and `REPO_URL` mean `site_url` and `repo_url` in `site/site.json`.

## 1. Should you post at all?

Be honest with yourself here. Two HN rules cut close:

- "The project must be something you've worked on personally and which you're around to discuss."
- "The project should be non-trivial. Don't post quickly-generated one-offs; anybody can do that now." [1]

Most of this codebase was written by AI coding agents working to your brief. That is a fact about the project, and readers will ask. Post only when all of these are true:

1. You have run it yourself, on real tickers with your own key, for at least a week.
2. You have read enough of the code to explain how a run works and how a verdict is graded, without notes.
3. You have fixed or changed something in it with your own hands.
4. You are willing to say plainly how it was built. If you would rather not say, do not post.
5. A stranger can start it from the front page and reach the sample workspace with no key. You watched one do it.
6. You can stay in the thread for several hours after posting.

Some readers will dismiss the project because of point 4. That is a cost of telling the truth. Hiding it would cost more.

If these are not all true by day 10, wait. Nothing expires.

## 2. The rules that matter

From the Show HN guidelines [1]:

- "Show HN is for something you've made that other people can play with."
- "Please make it easy for users to try your thing out, ideally without barriers such as signups or emails."
- "Don't post landing pages or fundraisers."
- "To post, submit a story whose title begins with" the words Show HN.
- "New features and upgrades ... generally aren't substantive enough to be Show HNs."
- "Please don't ask friends to upvote or comment. That's not ok on HN."

From the site guidelines [2]:

- "Please don't put generated text in HN posts." And in comments: "Don't post generated text or AI-edited text."
- "Please don't do things to make titles stand out, like using uppercase or exclamation points, or saying how great an article is."
- "Please don't use HN primarily for promotion."
- "Please don't delete and repost."
- "Don't solicit upvotes, comments, or submissions."

From the FAQ [3]:

- A text post cannot contain links: "just submit the link, then add a regular comment."
- "Green indicates a new account." Readers see it.
- "If a story has not had significant attention in the last year or so, a small number of reposts is ok."
- Asking for upvotes: "We penalize or ban submissions, accounts, and sites that break this rule".

From the moderators' advice for Show HN posts, updated 28 Mar 2026 [4]:

- "Write your text by hand. Don't use an LLM to generate any of it (not even a tiny bit, including to edit or spruce it up)."
- Give "the backstory of how you came to work on this" and explain "what's different about it".
- "Include a clear statement of what your project is or does."
- "Include links to any previous HN threads that are relevant."
- "Drop any language that sounds like marketing or sales."
- It cannot be "a landing page or market test".
- "Don't have your username be that of your company or project."
- Friends and users must not add booster comments.

## 3. Before you post

- **Link:** `REPO_URL`. Not the pricing page. Not the site's home page.
- **Account:** your own, with a personal username. If it is new it will show green; that is fine, and it is another reason to be plain.
- **Profile:** the moderators suggest putting a contact address in your profile so that they can reach you. Your choice.
- **Front page:** a visitor sees what it is, the one command, the limits and the not-affiliated statement without scrolling far.
- **Try path:** the sample workspace opens with no key and no sign-up.
- **Demo:** `SITE_URL` followed by `demo/` loads on a phone.
- **Issues:** switched on, so people can report what breaks.

## 4. Title constraints

No draft, only constraints:

- It begins with "Show HN" and then says what the thing is, in plain words.
- No capitals for emphasis, no exclamation mark, no adjectives of praise.
- If it names TradingAgents, it must read as someone else's framework that you built on, not as their product. Lead with your own project's name.
- No claim about results, and none of the words in [CLAIMS.md](CLAIMS.md), section 2.
- I did not confirm the title length limit. The form will tell you.

## 5. Fact sheet

Facts you may want. Put them in your own words. All are true of v0.1.0 as specified; check each against the version you are posting.

**What it is**

- A self-hosted web app: Python server, browser UI, SQLite on disk, a Docker image.
- It puts a browser front end, history and automation on the open-source TradingAgents v0.7.1 Python framework, which is Apache-2.0.
- Independent: not affiliated with, sponsored by or endorsed by Tauric Research. Say so in your own words.

**Upstream, stated fairly**

- Upstream's main branch has been a different product, a TypeScript terminal agent, since v1.0.0 on 24 Nov 2026.
- The Python line continues as the 0.7.x branch.
- Never say upstream stopped, abandoned anything or requires its own key.

**A run**

- Input: a ticker, an analysis date, your models.
- Analysts work in parallel: market and technicals, news and macro, fundamentals from filings. A sentiment analyst that reads public Reddit and StockTwits posts is optional and off by default.
- A bull and a bear researcher argue for a set number of rounds. A research manager rules. A trader drafts a plan. Three risk analysts argue. A portfolio manager files the memo, with a verdict on a five-step scale.
- It takes minutes and costs tokens on your own provider account. The app shows an estimate before and the actual usage after, and has a per-run budget cap.

**The track record, as a method**

- Entry is the first close after the analysis date. Exit is 1, 5, 20 or 60 trading sessions later.
- Each call is compared with a benchmark: SPY for US tickers, a local index for suffixed tickers.
- A bull verdict counts as a hit if the stock did better than the benchmark, a bear verdict if it did worse. An even verdict is neutral. Runs without a verdict are left out.
- Every call is listed, misses included.
- The hit rate comes with a 95% Wilson interval, is withheld below 10 scored directional calls, and is compared with a coin flip. If the interval contains 50%, the app says the record cannot be told apart from chance.
- Back-dated runs are kept out, because a model may already know what happened next.
- Every figure is hypothetical. No trades are made.

**Free and paid**

- Free core, Apache-2.0: everything except the Pro items.
- Pro: track record, watchlists with schedules, batch runs, a self-contained HTML memo export, API tokens, signed webhooks.
- A 14-day trial of everything is built in, with no sign-up and no card.
- One payment for a perpetual licence with 12 months of updates. If licences are not on sale yet, say that.

**Privacy, exactly**

- No telemetry, no analytics, no account.
- It does contact: your LLM provider; Yahoo Finance through yfinance; SEC EDGAR; Polymarket public data; FRED with your own key; Reddit and StockTwits only with the sentiment analyst; Alpha Vantage only if selected; Gumroad only to verify a Gumroad licence key; webhooks you create.

**Limits**

- Output can be wrong or invented. Two runs can disagree.
- Data is delayed, and filings coverage is US-centric.
- Not real time. Not a trading bot. No broker connection, no orders.
- Nobody knows whether this kind of system has predictive skill.

**Earlier threads** (the moderators ask for these)

- https://news.ycombinator.com/item?id=49605822 : the upstream framework, 8 Sep 2026, 120 points and 81 comments when checked on 18 Dec 2026 through the Algolia API.
- https://news.ycombinator.com/item?id=47987347 : a Show HN about running the framework inside a coding agent, 2 May 2026, 1 point.

## 6. Questions you will get

Have an honest answer ready for each. These are the facts to build your answers from, not answers to paste.

**Does it work?**

- Nobody knows, and you say so first.
- The research team listed critical papers on LLM trading agents, including arXiv 2505.07078, 2510.02209, 2510.07920 and 2504.14765. I did not open them. Read them before you cite them.
- The closest hosted rival removed its follow-up performance scores on 9 Nov 2026, saying such checks "do not represent investment success rates" (https://www.tradingagentsreport.com/en/changelog, read by the research team on 18 Dec 2026).
- Your answer is the method in section 5. Never your own scorecard figures, and never the paper's returns.

**Why not just use the CLI?**

- The upstream 0.7.x CLI is free. It already logs decisions and settles them against a benchmark. Say so.
- What this adds: a browser UI, a live run screen, searchable history with notes, a cost estimate and budget cap, a sample workspace that needs no key, exports. In Pro: the track record screen with the interval, and schedules.
- If the CLI is enough for someone, it is enough.

**What about the other web UIs?**

Free alternatives exist. Checked by the research team on 18 Dec 2026:

- https://github.com/dttxorg/TradingAgents-WebUI : Apache-2.0, Docker, report history, a "Backtest watch" tab. Last commit 8 Jun 2026.
- https://pypi.org/project/tradingagents-webui/ : a small web UI package, released May 2026.
- https://github.com/hsliuping/TradingAgents-CN : a large Chinese-market edition with its own paid tier.
- https://github.com/TradingGoose/TradingGoose.github.io : AGPL-3.0, with paper and live trading.
- https://github.com/virattt/ai-hedge-fund : a separate MIT project with a terminal app.

Link to them. Do not rank them.

**Why charge?**

- The core is free and stays Apache-2.0.
- Pro is the automation and scoring layer. One payment, no subscription, a trial with no card.
- The honest part: you do not know whether anyone wants to pay for this. The research found no evidence that anyone pays for a self-hosted UI of this kind. The price is a test.

**What is the legal position?**

- It is research software. No personalised input, no orders, a notice on every memo.
- This area is untested for tools like this one. Say what you have done: for example, that you have taken legal advice, if you have.
- Never say it is "compliant" or "legal everywhere".

**How was it built?**

- Tell the truth, including the part AI agents played and what you did yourself.

**What about look-ahead?**

- For past dates the model may already know what happened. That is why back-dated runs are excluded from the track record and why only forward runs count.

**What does a run cost?**

- It depends on the models. The app shows an estimate first and the real usage after. Give no figure.

**What about the data sources' terms?**

- Yahoo access is through an unofficial library and Yahoo's terms limit it to personal use. The app says so in its data-source list. Do not argue the point.

## 7. Outline for your text

Write it yourself. One possible order:

1. What it is, in one or two sentences.
2. Why you made it.
3. What is different from the upstream CLI and from the other web UIs.
4. How the track record is graded, briefly.
5. What it cannot do, and what nobody knows.
6. How it was built.
7. What is free, what is paid.
8. That it is independent of Tauric Research.
9. Links to the earlier threads.

If your text does not appear at the top of the submission, add it as the first comment. [4]

## 8. Timing

- A third-party analysis of 188,085 Show HN posts from 2012 to April 2026 found a median of 2 points. Fifty points put a post in the top 6%. [5]
- By its count the best slot was Monday 00:00 UTC, where 10.8% of posts reached 50 points, and the worst was Thursday 06:00 UTC, at 2.6%. [5] These are one author's figures, and even the best slot fails nine times in ten.
- The same analysis put the half-life of the effect on GitHub stars at 24 hours. [5]
- What matters more: choose a time when you can answer for several hours. The last week of December is quiet, in my judgment. If day 10 falls there, wait for January.

## 9. On the day

1. Submit the link. Check that your text shows; if not, add it as a comment.
2. Stay. Answer every question plainly and briefly.
3. Thank people who find faults. Fix small ones while the thread is live, and say so.
4. When someone says it cannot work, agree that nobody knows, and describe the method.
5. Tell nobody to go and vote or comment. Not friends, not a group chat, not social media.

## 10. Never

- Ask for votes or comments, anywhere, from anyone.
- Post from an account named after the project, or in a marketing voice.
- Paste text from this kit or from any AI tool, in the post or in replies.
- Reply defensively, or argue about whether it works.
- Quote a scorecard figure, a return or a cost per run.
- Delete and repost.
- Post the checkout or pricing page.

## 11. Reading the result

- A handful of points is the normal outcome. It says little about the product.
- What counts: did strangers run it, and what did they say broke or was missing? Put that in the day-14 review in [README.md](README.md).
- One repost later is allowed if the first drew no attention. [3] Change what the comments told you to change first.

## Sources

Opened on 18 Dec 2026.

1. Show HN guidelines: https://news.ycombinator.com/showhn.html
2. Hacker News guidelines: https://news.ycombinator.com/newsguidelines.html
3. Hacker News FAQ: https://news.ycombinator.com/newsfaq.html
4. Moderators' advice for Show HN posts: https://news.ycombinator.com/item?id=22336638 (read through https://hn.algolia.com/api/v1/items/22336638)
5. Third-party analysis, not from HN itself: https://danfking.github.io/blog/2026/04/23/show-hn-by-the-numbers/

Not confirmed: the title length limit.
