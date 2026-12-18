# Selling: the seller's manual

Nothing is on sale until you do what is in this file. The free core can launch without any of it.

Two gates stand between you and the first sale. Neither is a formality.

1. A written answer from Gumroad to the email in section 2.
2. One hour with a securities lawyer in your own country. See [REGULATORY.md](REGULATORY.md).

`SITE_URL` and `REPO_URL` mean `site_url` and `repo_url` in `site/site.json`. Bracketed numbers such as [G1] point to the source list at the end. Every source there was opened on 18 Dec 2026.

Contents: 1 money facts, 2 the email to Gumroad, 3 creating the products, 4 wiring the app and site, 5 offline keys, 6 Stripe as a fallback, 7 what a seller must not do, 8 updates and renewals, 9 questions for an accountant.

## 1. Money facts first

**No provider pays out within days.** On Gumroad:

- You need a payout method before you can publish. You do not need one to build, preview or test a product. [G2]
- "You need a minimum balance of $100 USD to receive a payout." [G1]
- A sale waits at least 7 days in your balance on the weekly, monthly and quarterly schedules. Payouts cover sales through the previous Friday (UTC). [G1]
- Your first payout waits for a review. "The review process can take 1-3 weeks depending on your sales and the data we can analyze. Typically, this means 3-4 sales with a balance over US$100". [G1]
- Payout days that pass during the review are skipped without an email. The balance is kept. [G3]
- After a passed review, the first payout follows "within seven days of your review as long as nothing else on the account needs attention". [G4]
- Gumroad says the one thing you can do while you wait is connect your largest social account in your settings. [G3]

Read together: first money arrives weeks after the first few sales.

**Fees on a direct sale.** "10% + $0.50" per transaction, plus card processing of 2.9% + $0.30. [G5]

- $149 sale: fees $20.02, you keep $128.98.
- $79 sale: fees $10.99, you keep $68.01.
- $399 sale: fees $52.27, you keep $346.73.
- A sale that comes through Gumroad's Discover marketplace costs a flat 30%: you keep $104.30 of $149. [G5]
- A refund returns Gumroad's fee but not the card-processing part, about $4.62 on a $149 sale. [G5]
- If you are paid through PayPal, the payout itself costs another 2%. [G1]

These figures are my arithmetic from the published rates. I did not confirm how fees are worked out on a price that includes tax.

**Never buy your own product with a real card.** "You cannot speed up the review process by purchasing your own product. Payment processors view purchasing your own products as fraudulent, and this can get you suspended or permanently banned." [G1] Use the free test purchase in section 3.

**Holds and reserves.**

- Refund rate above 15%: Gumroad may hold 25% of your funds in reserve for 90 days, rolling. Above 25%: the account may be suspended. [G6, section 11.3(b)] The terms name no minimum number of sales. With five sales, one refund is 20%.
- Chargebacks above 1.5% of sales volume over 365 days: 25% of the balance is held. [G3]
- More than 1% of customers disputing: Gumroad enforces a refund policy on the whole account. [G7]
- Gumroad may hold funds where it believes your products or marketing "are misleading, deceptive or otherwise create risk to Buyers, to Gumroad or to Gumroad's payment partners", and "no fixed or maximum hold period applies". [G6, section 11.3(c)]

**A yes from Gumroad support does not bind its payment processors.** A verified account is safe from suspension unless, among other things, "Stripe or PayPal (or our other banking partners) decide that you are in violation of their Terms of Service and prohibit us from working with you." [G4] Written clearance is necessary. It is not sufficient.

**How you get paid depends on where you are.** Gumroad pays to a local bank account in local currency in the countries it lists, and through PayPal, in USD, elsewhere. It does not pay through Payoneer, Wise or similar. [G1] The list has exceptions. One example, quoted in full:

> Note: Bank payouts cannot be set up on India-based accounts created now, even though India appears in the table below. If bank payouts are not offered in your Payments settings, we cannot switch them on for you, and PayPal is how you get paid instead. India-based accounts that already get paid to a bank account keep that bank account. [G1]

Before anything else, open your own Payments settings and see what Gumroad offers you.

**Gumroad is the merchant of record.** It sells to the buyer, and in its words "we automatically handle all sales tax collection and remittance worldwide". [G8] Tax on your own income is still yours: section 9.

## 2. The email to Gumroad, before you publish

Send it on day 1. Use the "Contact support" button at the top of https://gumroad.com/help, or the support address printed on that page, from the address your Gumroad account uses. [G9] Gumroad says it answers every request within 24 hours. [G10]

It says the awkward parts first, on purpose. A yes to a vague description is worth nothing later. Fill in the square brackets and send it unchanged otherwise.

```text
Subject: Before I publish: licence key for self-hosted stock-research software

Hello,

I am about to publish two products and would like your answer in writing
first, because the software deals with financial markets.

What the product does
Counterthesis is software that a person installs and runs on their own
computer. The user types a stock ticker and a date. AI models, which the
user sets up with their own API key from their own AI provider, gather
public market data, argue a bull case against a bear case and write a
research memo. The main output is a verdict for that ticker on a five-step
scale that runs from Sell to Buy. By default the app words the five steps
as "Strong bear" to "Strong bull". A setting shows them as Sell,
Underweight, Hold, Overweight and Buy. The software can also be pointed at
crypto pairs such as BTC-USD. A paid feature keeps a record of past
verdicts and compares them with later prices; every figure in it is
labelled hypothetical.

What it does not do
It does not connect to any broker or exchange and cannot place an order.
It does not ask about anyone's holdings, goals, finances or risk tolerance,
so nothing it produces is personalised. It never holds or moves anyone's
money or crypto. There is no hosted service, no account and no telemetry:
I do not run it for buyers, I never see their analyses, and I send them no
output of any kind. I sell no advice, coaching, newsletter or managed
service. Every memo, export and notification carries a notice that begins
"AI-generated research, not investment advice", and the app asks for an
acknowledgement of that on first run.

What the buyer pays for and receives
The core application is free and open source (Apache-2.0) on GitHub. The
paid item is a licence key that turns on extra features in my own code:
the track record, watchlists and schedules, batch runs, an HTML export,
API tokens and webhooks. On Gumroad the buyer receives the licence key and
a short text file of instructions. The software itself is downloaded from
my public GitHub repository. The app checks the key against your licence
API about once a week and sends only the product id and the key.

Third-party code
The app runs on an open-source engine, TradingAgents v0.7.1 by Tauric
Research, used under the Apache License 2.0. It is a dependency of the
free core. I am not affiliated with Tauric Research and I am not reselling
their software: the paid features are my own code under my own licence.

Price and terms
One payment: [149] USD for one person, [399] USD for a team of five. A
perpetual licence with 12 months of updates. Refunds within 14 days.

Links
Site: [SITE_URL]
Pricing: [SITE_URL]pricing.html
Disclaimer shown to users: [SITE_URL]legal/disclaimer.html
Source code: [REPO_URL]

My questions
1. Is this product acceptable under your prohibited-products policy,
   including the entries on investment and crypto products? I read
   https://gumroad.com/prohibited on [date].
2. Is it acceptable that the software is downloaded from GitHub, while the
   licence key and the instructions file are delivered on Gumroad?
3. Do you know of anything about this product that your payment partners
   are likely to object to? If one part is the problem, for example the
   crypto pairs or the Sell-to-Buy wording, please tell me which. I would
   rather change it before publishing than after.

Nothing is published yet. I will wait for your reply.

Thank you,
[your name]
```

Check three things before sending: the prices match `site/site.json`, the links open, and every sentence is still true of the version you are about to release.

What to do with the answer:

- **Yes.** Save the reply as a PDF outside the repository. Carry on to section 3.
- **Yes, if you change X.** Decide whether you can live with X. If so, change it, reply to confirm, save the thread.
- **No, or no clear answer after one follow-up.** Do not publish and hope. Do not open a second account to try again: the terms bar creating one "in order to evade any suspension, termination, enforcement action or limit applied to an Account". [G6] Use section 5 with another payment route, or keep the project free.

## 3. Creating the Gumroad products

About an hour. You can do all of it before Gumroad answers, because nothing here publishes anything.

**Account settings first**

1. Settings, Payments: add your payout method. Needed to publish. [G2]
2. Settings, Support, Email: enter a support address made for this project. It "is listed on the receipt of every sale". If you leave it blank, buyers get the address you sign in with. [G11] The terms also require "public-facing contact information" for every product. [G6, section 11.2(c)]

**Product 1: Pro**

1. Products, New product, type "Digital product". [G2]
2. Name: `Counterthesis Pro licence`. Price: the Pro price in `site/site.json` (149 USD when this was written).
3. Description: paste the text under "Product description" below.
4. Content tab: click Insert, then "License key". [G12] This is the switch that makes Gumroad issue a key with every sale.
5. Content tab: attach the short text file under "Instructions file" below. Attach nothing else. Never upload the app, the engine or any third-party software: Gumroad bars reselling products you did not create [G13], and the buyer gets the software from the repository.
6. Leave "Allow customers to choose number of seats per license purchased" off. [G12]
7. Product tab, Settings: turn on "Specify a refund policy for this product" and set 14 days, to match `refund_days` in `site/site.json`. [G14]
8. Share tab: leave the category empty. That keeps the product out of Discover. [G15] Reasons: Discover sales cost 30%, and products on Discover are opted into Gumroad's affiliate programme, which means strangers marketing your product in words you do not control.
9. Do not turn on "Automatically apply discount code". [G16]
10. Save. Do not publish.
11. Copy the `product_id` "shown in the License key block on your product's content page while editing". [G12] You need it in section 4.

**Product 2: Team**

Same steps, with name `Counterthesis Team licence (5 people)` and the Team price (399 USD when this was written).

Decision made for you, and why: the Team product is a flat price with the seats toggle off. Gumroad's multi-seat toggle multiplies the price by the number of seats [G12], so a five-seat price of 399 would let anyone buy a single seat for less than Pro. The cost of the flat product: the app reads a non-multi-seat key as one seat and allows ten activations per seat, so "five people" is a term of the licence, not a lock in the software. If you would rather have true per-seat pricing, the per-seat price must not be lower than Pro, and the pricing page has to change to match.

**Product description** (paste into both products; change "Pro" to "Team" and the feature line as needed)

```text
A licence key for Counterthesis Pro.

Counterthesis is a self-hosted web app for multi-agent LLM stock research.
You run it on your own machine with your own AI-provider key. The core is
free and open source; this key turns on the Pro features: the track
record, watchlists with schedules, batch runs, a self-contained HTML memo
export, API tokens and webhooks.

Try before you buy: every Pro feature runs as a 14-day trial inside the
app, with no sign-up and no card.

What you get: one licence key and a short instructions file. The software
itself is downloaded from the project's public repository.

Licence: a perpetual licence with 12 months of updates. It covers every
version released in the 12 months after purchase, and covered versions
keep working. Refunds within 14 days.

What it is not: it places no orders, connects to no broker and knows
nothing about your holdings or goals.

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

Add the site address on its own line if Gumroad's editor accepts links. The last two paragraphs are the exact texts from [CLAIMS.md](CLAIMS.md); do not reword them.

**Instructions file** (save as `READ-ME-FIRST.txt` and attach it)

```text
Counterthesis licence key: how to use it

1. Install Counterthesis from the project's repository if you have not
   already. The address is on your receipt and on the product page.
2. Open the app, go to Settings and find the licence section.
3. Paste the licence key from your Gumroad receipt and save.

The app checks the key with Gumroad when you enter it and about once a
week after that. It sends the product id and the key, nothing else.

Your licence covers every version released in the 12 months after your
purchase. Those versions keep working after the 12 months.

Lost the key? Gumroad's licence key lookup page will send it again.
Questions: use the contact link on the project site.
```

Check step 2 against the real Settings screen before you upload. The licence section did not exist yet when this was written.

**The founder discount, and what it really means**

A founder price is real only if a real code with a real limit exists. Create it only when you are ready to honour it.

1. Checkout, Discounts, "New discount". [G16]
2. Code: letters and numbers only, for example `FOUNDER`. [G16]
3. Products: the Pro product only. Not "All products".
4. Amount: a fixed amount that takes Pro to the founder price in `site/site.json` (70, to reach 79, when this was written).
5. "Limit quantity": 100. "Each item a customer buys counts as one use". [G16]
6. No validity period, unless you truly mean to end it on that date.
7. Checkout form tab: set the discount-code box to "Only if a discount is available", so that buyers can type the code. [G16]

Three rules:

- The site shows the founder price only after the code exists. Section 4 has the switch.
- Never use "Automatically apply discount code": Gumroad says "the product page shows the original price crossed out". [G16] Do not hand out the discount link either; tell people to type the code. What Gumroad's checkout displays after a buyer types a code is not yours to control. Your own pages and links are.
- When the 100 uses are gone, switch the founder note off on the site the same day. Never create a second founder code.

Leave purchasing-power-parity pricing off unless you want it: when it gives the larger discount, Gumroad applies it instead of the code. [G16]

**The free test purchase**

1. Stay signed in to Gumroad.
2. Products: click the link under the product name.
3. Click "I want this!", then "Pay". No card is asked for. [G17]
4. You receive a receipt with a real-looking key. Paste it into your own install.

This works "before you publish your product, and before you connect a payout method". [G17] The app is designed to accept a test-purchase key and label it as one; confirm that on your own install.

Why not just buy it once with your own card: Gumroad's words are that it "appears exactly the same as money laundering to our security systems, and your account may be automatically suspended as a result". Such sales are refunded and never paid out. [G17] [G3]

**Publish** only when both gates at the top of this file are passed. Then press Publish on each product and go to section 4.

## 4. Wiring the app and the site

**The app: `counterthesis/vendor.json`**

This file ships inside the app. A change reaches users only in a new release, so do this before you tag the first one.

Change three values inside `"license"` and leave everything else as it is:

- `license.signed.public_keys`: `["<the public key line from section 5>"]`
- `license.gumroad.pro_product_ids`: `["<the Pro product id>"]`
- `license.gumroad.team_product_ids`: `["<the Team product id>"]`

Notes:

- Product ids of unpublished products are harmless. With the lists empty, the app refuses every Gumroad key.
- If you tag v0.1.0 without them, you need a v0.1.1 before you can sell. That is allowed. Just know it.
- Also set `pricing_url` to `SITE_URL` followed by `pricing.html`, and `support_url` to your contact page. Leave `checkout.pro_url` and `checkout.team_url` as `null` until the products are published; a link to an unpublished product is a dead link.
- Public values only. No private key and no API secret goes in this file, ever.
- Check that the file is still valid JSON: `.venv/bin/python -m json.tool counterthesis/vendor.json`

**The site: `site/site.json`**

Before going on sale, fill in what only you know: `vendor.legal_name`, `vendor.country` and `vendor.governing_law`. Until you do, the legal pages show a visible "The seller must complete this before selling" marker. Take the wording from your lawyer, not from this kit.

On the day both gates are passed and the products are published, change three values and leave everything else as it is:

- `pricing.on_sale`: `true`
- `pricing.pro.checkout_url`: `"<the Pro product link>"`
- `pricing.team.checkout_url`: `"<the Team product link>"`

Only if the founder code exists, also set `pricing.founder.enabled` to `true` and `pricing.founder.code` to your code. `price` and `limit` there must match the code you created (79 and 100 when this was written). The site then prints the founder price, the limit and the code. When the code is used up, set `enabled` back to `false` and rebuild.

Then rebuild and check:

```text
.venv/bin/python scripts/build_site.py
```

It writes `docs/` and ends with `check: ok`. If it prints `check: FAILED`, fix what it lists before you push. Commit `site/` and `docs/` together and push; GitHub Pages serves `docs/`.

After the push, open `SITE_URL` followed by `pricing.html` on a phone. Press each Buy button. Each must land on the right Gumroad product at the right price.

## 5. Offline signed keys: the fallback that needs no provider

The app also accepts a key that it checks by itself, with no network. You sign such a key with a private key that only you hold. Use it when Gumroad says no, when a buyer pays by another route, or to replace or extend a licence.

The commands below are the planned interface. The licensing module was not in the tree when this was written, so run `python -m counterthesis.ee.keytool --help` first and trust what it prints.

**Make the key pair, once**

```text
python -m counterthesis.ee.keytool keygen --out ~/counterthesis-keys
```

It writes `private.key` and prints one public key line.

- Paste the public key line into `license.signed.public_keys` in `counterthesis/vendor.json` (section 4). It is public; committing it is correct.
- Keep `private.key` outside every git checkout. Copy it into a password manager and on to one offline medium that you keep somewhere else.
- Never in the repository. Never in a chat, an issue, an email or an AI assistant. Anyone who has it can mint valid keys.

**Mint a key for a buyer who paid another way**

```text
python -m counterthesis.ee.keytool mint --private-key ~/counterthesis-keys/private.key \
  --tier pro --holder "Buyer or company name" --updates-until 2027-12-18
```

- `--tier team --seats 5` for a team.
- `--updates-until` is the last release date the licence covers. Leave it out for today plus 12 months.
- `--email` is optional. The key's contents are only encoded, not encrypted, so leave the buyer's address out unless they want it there.
- Check the result with `python -m counterthesis.ee.keytool inspect <key>` before you send it.
- Send the key through the channel the buyer paid through. Keep a ledger outside the repository: date, buyer, tier, amount, `updates_until`.

**If the private key is lost:** make a new pair, add the second public key to the list, release. Keys signed with the old one keep working while the old public key stays in the list.

**If it leaks:** make a new pair, remove the old public key in the next release and send every real buyer a new key. Installed older versions keep accepting old keys; you cannot change that.

One limit from Gumroad's terms: you may not move a Gumroad buyer off the platform to avoid the fee. [G6, section 11.2(d)] Offline keys are for buyers who never came through Gumroad, and for replacements.

## 6. Stripe as a fallback, with its real limits

Facts with sources, not advice.

**Stripe Managed Payments** makes Stripe the merchant of record.

- Open to businesses in 37 locations when checked: the United States, Canada, the 27 EU member states, the United Kingdom, Switzerland, Norway, Liechtenstein, Australia, Hong Kong, Japan and Singapore. If yours is not listed, this route is closed. [S1]
- There is an eligibility review, and the product must be "a fully automated digital product". [S1]
- It "adds 3.5% per successful transaction to your standard Stripe processing fees". [S2]
- The buyer sees Stripe's Link as the seller. Stripe may refund a buyer without your approval if you do not answer within 48 hours. [S3]
- Stripe's restricted-business list requires prior approval for "Financial products and services", which includes "Investment and brokerage services" and "Other financial services". [S4] Whether a research tool falls there is Stripe's decision. Ask before you build on it.
- It does not hand out licence keys. Lemon Squeezy's migration page puts it this way: "Managed Payments doesn't deliver files, links, or license keys." [S5] Stripe's own page says fulfilment after a payment link is done by you, through a partner or the API. [S6] So each sale would mean minting an offline key by hand (section 5).

**Plain Stripe, without Managed Payments.** You are the merchant of record. You charge, report and pay the taxes on every sale yourself. For EU consumers: the EU's page on the scheme states the EUR 10,000 threshold only for a supplier established in one member state, and states none for a supplier outside the EU. [S7] Read that as VAT from the first EU sale, and confirm it with an accountant.

**Other merchants of record.** The research team read their policies on 18 Dec 2026; I did not re-open them. Polar, Paddle and Dodo Payments each name trading or financial-advice products as not accepted. Lemon Squeezy has taken no new sellers since 16 Nov 2026 and stops processing on 31 Mar 2027. [S5] FastSpring's policy was not found.

Plain summary: Gumroad, with written pre-clearance, is the only route this kit could confirm end to end. If it closes, the honest options are offline keys with a payment route you arrange yourself, with the tax work that brings, or a free project.

## 7. What a seller must not do

The copy rules in [CLAIMS.md](CLAIMS.md) are not only taste. Gumroad's terms make most of them conditions of selling, and they reach beyond Gumroad: they cover conduct "on any other website, landing page, funnel, advertisement, email, messaging channel or social media account that Supplier owns or controls, whether or not that page or channel is hosted by Gumroad". [G6, section 14 (xviii)]

You agree not to do anything that:

- "fabricates, simulates or misrepresents social proof or demand for a Product, including by publishing reviews, ratings, testimonials or endorsements that are invented ... or that fail to disclose that they were purchased or incentivized; ... or misstating the number of Buyers, sales or units available" (xiv);
- "makes false or unsubstantiated claims about a Product or its outcomes, including earnings, income, health, performance or results claims that Supplier cannot substantiate; ... misrepresents an affiliation with, or endorsement by, any person, brand or organization" (xv);
- "uses false urgency or scarcity in offering a Product, including countdown timers, expiring prices, or limited-availability claims that do not correspond to a real deadline or limit, or advertises reference or 'compare-at' prices at which a Product was not genuinely offered" (xvi);
- "materially obscures or misstates the price ... the terms of any trial, or the steps required to cancel" (xvii).

In practice:

- No invented testimonials and no buyer counts. Not on the site, not in a post.
- No claim about results. You cannot substantiate one, and nobody can.
- The founder limit is exactly what the code enforces, and the regular price has really been charged before it is ever shown as a comparison. Simplest: never show a comparison.
- Say "not affiliated with Tauric Research" wherever you name them.
- Keep a working contact route public. The site's contact link points at the repository's issues, so Issues must be switched on: [github.md](github.md).
- Answer refund requests inside the 14 days without argument. A dispute costs far more than a refund.
- Do not buy stars, followers, upvotes or reviews.

## 8. Updates and renewals

**How the 12 months are enforced.** The app does it, not Gumroad.

- Each release carries a date: `__release_date__` in `counterthesis/__init__.py`.
- A Gumroad licence covers every version released up to 12 months after the sale date that Gumroad reports. An offline key carries its own `updates_until` date.
- A covered version never switches off. A newer version that is not covered runs as the free core and says why.
- Your one job at each release: set `__release_date__` to the real release day. A wrong date gives buyers too little or too much.

**Refunds.** A refunded, charged-back or disputed Gumroad purchase stops validating at the app's next weekly check. Gumroad removes the buyer's access to the content page on a full refund. [G18]

**A buyer who reinstalls often** can hit the activation allowance. Open the sale in the Sales dashboard and use Reset on the Uses row of the License key section. [G12]

**The simplest renewal design.** No second product.

- To renew, the buyer buys the same product again. The new sale date starts a new 12 months.
- If you want a lower renewal price, create a discount code limited to existing customers: open the discount, Settings, "Limit to existing customers", and under "Must have purchased" pick the product. [G16]
- For anyone outside Gumroad, mint an offline key with a later `--updates-until`.
- Nobody reaches month 12 before December 2027. Do not promise a renewal price now. Say only what the pricing page and the licence terms say.

## 9. Taxes and business registration: questions for an accountant

This kit assumes no country. Take these to an accountant where you live, before the first sale.

1. Do I need to register a business or a trade before I take the first payment, or can I sell as an individual up to some level?
2. Gumroad is the merchant of record: it sells to the buyer and pays me the proceeds less its fees. How is that income classed for me (sales, royalties, something else), and what records do I need?
3. Do I have to register for VAT, GST or sales tax here if all my sales go through a merchant of record that collects those taxes from buyers?
4. I will be paid from abroad, in USD or in local currency, possibly through PayPal. Are there foreign-income, currency or reporting rules I must follow?
5. Gumroad will ask for tax and identity information. Which tax form or number applies to me, and is tax withheld at source?
6. If I ever sell outside a merchant of record, to a buyer who pays me directly: what do I owe, where, from which amount? In particular for buyers in the EU and the UK.
7. Which costs can I set against this income (API usage, hosting, legal fees)?
8. What invoice or receipt, if any, must I issue myself? Gumroad's terms say I must not invoice a buyer for a sale it has completed. [G6, section 6.1]

## Sources

All opened on 18 Dec 2026.

- [G1] Getting paid: https://gumroad.com/help/article/13-getting-paid
- [G2] Adding a product: https://gumroad.com/help/article/149-adding-a-product
- [G3] Payout delays: https://gumroad.com/help/article/281-payout-delays
- [G4] Account suspension FAQ: https://gumroad.com/help/article/160-suspension
- [G5] Gumroad's fees: https://gumroad.com/help/article/66-gumroads-fees
- [G6] Terms of Service, last updated 15 Dec 2026: https://gumroad.com/terms
- [G7] Gumroad's refund policy: https://gumroad.com/help/article/51-what-is-gumroads-refund-policy
- [G8] Sales tax on Gumroad: https://gumroad.com/help/article/121-sales-tax-on-gumroad
- [G9] Contact Gumroad: https://gumroad.com/help/article/20-how-do-i-contact-gumroad
- [G10] Support response times: https://gumroad.com/help/article/348-support-response-times
- [G11] Supporting your customers: https://gumroad.com/help/article/352-supporting-your-customers
- [G12] License keys: https://gumroad.com/help/article/76-license-keys
- [G13] Things you can't sell: https://gumroad.com/help/article/155-things-you-cant-sell-on-gumroad and the prohibited list, last revised 16 Sep 2026: https://gumroad.com/prohibited
- [G14] Custom refund policy: https://gumroad.com/help/article/335-custom-refund-policy
- [G15] Gumroad Discover: https://gumroad.com/help/article/79-gumroad-discover
- [G16] Discount codes: https://gumroad.com/help/article/128-discount-codes
- [G17] Testing a purchase: https://gumroad.com/help/article/62-testing-a-purchase
- [G18] Issuing a refund: https://gumroad.com/help/article/47-how-to-refund-a-customer
- [S1] Stripe Managed Payments eligibility: https://docs.stripe.com/payments/managed-payments/eligibility
- [S2] Stripe Managed Payments pricing: https://stripe.com/managed-payments
- [S3] How Managed Payments works: https://docs.stripe.com/payments/managed-payments/how-it-works
- [S4] Stripe restricted businesses, last updated 22 Sep 2026: https://stripe.com/legal/restricted-businesses
- [S5] Lemon Squeezy migration page: https://docs.lemonsqueezy.com/migration
- [S6] Stripe, after a payment link is paid: https://docs.stripe.com/payment-links/post-payment
- [S7] EU One Stop Shop: https://vat-one-stop-shop.ec.europa.eu/one-stop-shop_en

Not confirmed: Gumroad's API reference page could not be read (it is built by script); the licence-key article [G12] documents the same three verification fields. The licensing module and the Settings licence screen were not in the tree when this was written, so sections 3, 5 and 8 describe the planned behaviour.
