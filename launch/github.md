# GitHub: settings only you can change

About 45 minutes on day 1, plus 20 minutes for the release on day 2. Do the steps in this order.

`SITE_URL` and `REPO_URL` mean `site_url` and `repo_url` in `site/site.json`.

**Check first.** Open `REPO_URL` in a private browser window. Skip any step that is already done.

What I found on 18 Dec 2026, through GitHub's API: the repository is a fork of the upstream project. Its default branch `main` still shows upstream's old front page. The description and website are upstream's. No topics. Issues are switched off. Pages is off. No releases. No stars, no forks.

## Two decisions before anything else

### A. Leave the fork network (my advice: yes, first)

Why:

- "By default, forks are not shown in search results." [1] People searching GitHub will not find a fork.
- "You cannot change the visibility of a fork by itself." [2]
- A fork is labelled as one, and a pull request opened from it can end up aimed at upstream.

What it costs: "The new repository will not retain any of its issues, pull requests, wikis, stars, watchers, comments, child forks, or other metadata". Today that is nothing, unless a pull request is open on the repository: merge or close it first. "All git commit metadata will be preserved." It "is permanent". [3]

This does not hide where the code came from, and it must not. The history, the NOTICE file, the front page and the About line all keep saying it.

It is allowed only for a fork that is public, under 1 GB and has no child forks. [3] All three held when I checked.

Steps [3]:

1. Settings (the General page opens).
2. Scroll to "Danger Zone". Click "Leave fork network".
3. Read the warnings. Click "I have read and understand these effects".
4. Type the repository name. Click "Leave fork network".

### B. Rename the repository (your call: today, or never)

Why: the copy rules keep "TradingAgents" out of this product's name and address. The repository is still called `TradingAgents`, and the site address contains it.

What it costs: web and git addresses redirect, "with the exception of project site URLs". [4] The site address changes and the old one stops working. So afterwards you must:

1. In `site/site.json`, change `site_url`, `repo_url` and `vendor.contact_url` to the new addresses.
2. In `counterthesis/vendor.json`, change any address you set there.
3. Run `.venv/bin/python scripts/build_site.py`, commit `site/` and `docs/`, push.

Steps: Settings, then in the "Repository Name" field type `counterthesis` and click Rename. [4] Never create a new repository under the old name later: GitHub says redirects then stop working. [4]

If you do not have 20 quiet minutes for this, leave the name alone and decide before day 4, when the first outside links are made. After that, do not rename.

## 1. Switch Issues on

Settings, General, "Features": tick Issues. [5]

Why: the site's contact link points at `REPO_URL/issues`, and the checkout provider's terms require a public contact route.

Optional tidy-up in the same list: untick Wikis. An empty wiki is clutter.

## 2. Put the launch work on the front page

The front page shows the default branch. The launch work is on another branch (`claude/lucid-curie-813pjk` when this was written; check the branch list). It was 379 commits ahead of `main` and none behind, so it merges cleanly.

Easiest, after decision A:

1. Pull requests, "New pull request".
2. Base: `main`. Compare: the launch branch.
3. If you did not leave the fork network, look at "base repository". It must be your repository, not upstream's. Stop if it is not.
4. Create the pull request. Merge it.

Alternative: Settings, "Default branch", click the switch icon, pick the launch branch, "Update", then "I understand, update the default branch". [6]

Check: `REPO_URL` now opens on the Counterthesis front page.

## 3. About: description, website, topics

On the repository's main page, click the gear icon to the right of "About". [7]

**Description** (216 characters; paste):

```text
Self-hosted web app for multi-agent LLM stock research, built on the open-source TradingAgents v0.7.1 framework. Independent project, not affiliated with Tauric Research. Research software, not an investment adviser.
```

**Website:** `SITE_URL`

**Topics** (20, which is the maximum; lowercase letters, numbers and hyphens, 50 characters or fewer each) [7]:

```text
stock-research stock-analysis investment-research equity-research llm multi-agent ai-agents llm-agents langgraph tradingagents self-hosted fastapi python docker sqlite ollama local-llm web-ui open-core finance
```

Type them one at a time. Leave out anything about bots, prediction, backtesting or automated trading: the app is none of those. `tradingagents` is there as description, so that people looking for tools around that framework can find this one. Drop it if you would rather not use the name at all.

I could not find the length limit for the description in GitHub's documentation. If the box refuses the text, cut the last sentence.

## 4. Pages

1. Settings, then "Pages" in the sidebar.
2. Under "Build and deployment", under "Source", select "Deploy from a branch".
3. In the branch menu pick the default branch. In the folder menu pick `/docs`. Save. [8]

Wait a few minutes. Then:

- Open `SITE_URL`. It must be exactly the address GitHub shows on the Pages screen. If it differs, fix `site_url` in `site/site.json`, rebuild and push. The search-engine links, the sitemap and the not-found page are built from that value.
- Open `SITE_URL` followed by `demo/` on a phone. That is the live demo.

If `docs/` is not in the default branch yet, there is nothing to serve. Run the site build first.

## 5. Private vulnerability reporting

Settings, then "Advanced Security" in the "Security and quality" section of the sidebar. To the right of "Private vulnerability reporting", click Enable. [9]

Why: people can then report a security problem without posting it in public.

## 6. Social preview image

Settings, then under "Social preview" click Edit, then "Upload an image". [10]

- The image: the share image in `launch/assets/` (that folder did not exist yet when this was written).
- GitHub's rule: "PNG, JPG, or GIF file under 1 MB", at least 640 by 320 pixels, and 1280 by 640 for the best display. [10]
- It must follow the screenshot rules in [CLAIMS.md](CLAIMS.md): sample companies only, and no scorecard figure.

## 7. The first release (day 2)

Before you tag, four checks:

1. `counterthesis/vendor.json` holds your public key and the two Gumroad product ids. See [SELLING.md](SELLING.md), section 4. If it does not, this release cannot accept licence keys, and you will need a second release before you sell.
2. `__release_date__` in `counterthesis/__init__.py` is the day you publish. Licences are measured against it.
3. `product.version` in `site/site.json` matches the version.
4. The command on the front page starts the app on a clean machine and lands on the sample workspace with no API key.

Steps [11]:

1. On the main page, click "Releases", then "Draft a new release".
2. "Choose a tag": type `v0.1.0`, click "Create new tag".
3. "Target": the default branch.
4. "Release title": `Counterthesis 0.1.0`
5. Description: paste the text below.
6. Click "Publish release".

```text
First public release.

Counterthesis is a self-hosted web app for multi-agent LLM stock research.
You give it a ticker, a date and your own model. Analyst agents gather
data, a bull and a bear argue, a risk team argues, and a final memo says
which case survived, on a five-step scale.

Start with the sample workspace: three fictional companies, simulated
prices, no API key needed. Install instructions are on the front page of
this repository.

The core is free and open source under Apache-2.0. Pro features run as a
14-day trial inside the app, with no sign-up and no card.

Limits, stated plainly: output can be wrong or invented, two runs on the
same ticker can disagree, and nobody knows whether this kind of system has
predictive skill. That is why the app keeps score of its own past verdicts.

Counterthesis is research software, not an investment adviser. Reports are
generated by AI models you configure and can be wrong or incomplete.
Nothing here is investment advice or a recommendation to buy, sell or hold
any security, and nothing is tailored to your circumstances. You are solely
responsible for your decisions. Investing involves risk, including loss of
principal.

Counterthesis is an independent project built on the open-source
TradingAgents v0.7.1 Python framework, used under the Apache License 2.0.
It is not affiliated with, sponsored by or endorsed by Tauric Research.
```

The release date also starts a clock: one self-hosting list accepts a project only four months after its first release. See [directories.md](directories.md).

## 8. Afterwards

In a private window:

- `REPO_URL` shows the Counterthesis front page, the description, the topics and a release.
- `REPO_URL/issues` opens, and "New issue" works.
- `SITE_URL` loads. The demo link works on a phone.
- Security tab, Advisories: a "Report a vulnerability" button is there.
- A link pasted into a chat app shows your image.

## Sources

GitHub Docs, all opened on 18 Dec 2026.

1. https://docs.github.com/en/search-github/searching-on-github/searching-in-forks
2. https://docs.github.com/en/pull-requests/reference/forks
3. https://docs.github.com/en/pull-requests/how-tos/work-with-forks/detaching-a-fork
4. https://docs.github.com/en/repositories/creating-and-managing-repositories/renaming-a-repository
5. https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/disabling-issues
6. https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-branches-in-your-repository/changing-the-default-branch
7. https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/classifying-your-repository-with-topics
8. https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site
9. https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/configure-vulnerability-reporting/configure-for-a-repository
10. https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/customizing-your-repositorys-social-media-preview
11. https://docs.github.com/en/repositories/releasing-projects-on-github/managing-releases-in-a-repository

Not confirmed: the description length limit, and whether a pull request opened on a fork defaults to the fork or to upstream as its base. Hence the check in step 2.
