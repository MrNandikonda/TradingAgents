# The Counterthesis site

The sources of the marketing site, the documentation, the guides and the legal
pages. `scripts/build_site.py` renders this folder into `docs/`, and GitHub
Pages serves `docs/`. Both are committed.

## Build

    .venv/bin/python scripts/build_site.py            # build docs/, then check it
    .venv/bin/python scripts/build_site.py --check    # check only, write nothing
    .venv/bin/python scripts/build_site.py --out DIR  # build somewhere else, to try a change

To look at the result, serve the folder and open the address it prints:

    .venv/bin/python -m http.server --directory docs 8000

The build needs only Python and `markdown-it-py`, and the project's `.venv`
has both. It exits with 0 when the site is fine, 1 when the check found
problems (the pages are written all the same, so you can look at them) and 2
when a source could not be rendered (nothing is written).

`docs/demo/` belongs to another script. The build links to it, never writes
into it and never deletes it.

## What is where

| Path | What it is |
| --- | --- |
| `site.json` | Product name and version, seller details, prices, the legal effective date |
| `layout.html` | The shared head, header and footer of every page |
| `disclaimer.txt` | The footer disclaimer, one sentence per line |
| `lint_phrases.txt` | Wording that must not appear on any page |
| `pages/**/*.html` | Page templates: `pages/pricing.html` becomes `docs/pricing.html` |
| `content/docs/*.md` | Documentation articles: `docs/<slug>.html`, listed on `docs/index.html` |
| `content/guides/*.md` | Guides: `guides/<slug>.html`, listed on `guides/index.html` |
| `content/legal/*.md` | Legal pages: `legal/<slug>.html`, listed on `legal/index.html` |
| `assets/` | `site.css` and `site.js`, copied to `docs/assets/` with anything else put here |

The design tokens, the fonts, the logo and the favicon are not kept here. The
build copies them from `counterthesis/web/`, so the site and the app cannot
drift apart. `assets/site.css` uses the token variables and no colours of its
own.

## Prices, sales and checkout links

Everything is in `site.json` under `pricing`. Change a value, build, commit.

- **Change a price:** edit `pricing.pro.price` or `pricing.team.price`.
  `pricing.currency` is `USD`, `EUR` or `GBP` (anything else is printed as a
  code after the amount).
- **Open sales:** set `pricing.on_sale` to `true` and put the checkout
  address in `pricing.pro.checkout_url` and `pricing.team.checkout_url`. A
  plan shows a buy button only when both are true for it. While either is
  missing, that plan says "Not on sale yet", its price is labelled "Planned
  price", and its button points at the built-in trial. With nothing on sale
  the pricing page opens with a notice that says so.
- **Founder price:** set `pricing.founder.enabled` to `true` and fill in
  `price`, `code` and `limit`. The page then states the price, the code and
  the limit exactly. The build refuses an enabled founder price without a
  code or a limit. There is no crossed-out price, on purpose.
- **Refund window and update period:** `pricing.refund_days` and
  `pricing.updates_months`. The pages take both numbers from here.
- The length of the trial is not in this file. It is read from
  `counterthesis/vendor.json` (`license.trial_days`), the setting the app
  itself uses, and is available as `{{ pricing.trial_days }}`.

## Seller details

`vendor.legal_name`, `vendor.country` and `vendor.governing_law` are `null`
until the seller fills them in.

- While `legal_name` is null, `{{ seller }}` prints "the maker of
  Counterthesis" (`{{ Seller }}` for the start of a sentence).
- While `country` or `governing_law` is null, `{{ vendor.country }}`,
  `{{ vendor.governing_law }}` and `{{ legal.governing_law_clause }}` print a
  highlighted note that the seller must complete them before selling. Search
  the built pages for `class="todo"` to find every one.
- Contact goes through `vendor.contact_url`. No page carries an email
  address, and the check refuses one.
- `site_url` is used for canonical links, Open Graph addresses, the
  structured data, `sitemap.xml`, `robots.txt` and the 404 page (see below).
  Every other URL is relative to its page, so the site works from any base
  path.

## Add a page

**An article.** Create `content/<section>/<slug>.md` with front matter and
Markdown. It is typeset like the memo, gets the section's list of pages beside
it and appears on the section's index page. The title in the front matter is
the page's `h1`, so start the body at `##`.

    ---
    title: Data sources
    description: Every outside service the app can contact, and when.
    order: 30
    ---

    ## What the app contacts

    {{ notices.NO_TELEMETRY }}

    {{ notices.data_sources_table }}

Tables are on, raw HTML is allowed, every heading gets an `id` made from its
words, and a link to another `.md` file is rewritten to its `.html` page. An
optional `content/<section>/index.md` puts text above the list on the
section's index page (its front matter may set `title` and `description`).

**A page template.** Create `pages/<name>.html` with front matter and the
HTML that goes inside `<main>`. Look at `pages/pricing.html` for the building
blocks: `.wrap`, a numbered `.part`, a `.ledger`, an `.exhibit`.

Write every internal link relative to the page. In templates use
`{{ root }}`, which is the way back to the top of the site from the page
(`{{ root }}pricing.html`). Link to the demo as `{{ root }}demo/`.

## Front matter

| Key | Used for |
| --- | --- |
| `title` | Required. The `<title>` (the product name is added when it is missing) and an article's `h1` |
| `description` | Required. The meta description and the line on the index page. May use variables |
| `order` | Articles: position in the section, lowest first. Unset sorts last, then by title |
| `nav_title` | Articles: a shorter name for the section's list of pages |
| `updated` | Articles: a date such as `2026-12-18`, shown under the title and put in the sitemap. Legal pages show the effective date from `site.json` instead |
| `lint_allow` | A list of lint phrases this page may use, such as `[guaranteed]` on a page that explains what is not guaranteed |
| `fonts` | Extra font files to preload, by the part of the file name after `ibm-plex-` |
| `jsonld` | `software` adds the SoftwareApplication block. Only the landing page uses it |
| `layout` | `none` uses the page itself as the whole document |

A value is plain text, a quoted string, or a list written `[a, b]`.

## Variables

`{{ dotted.key }}` is replaced in templates, articles, descriptions and the
layout. A key with no value stops the build, so a typing mistake cannot ship.
Write `\{{` for a literal pair of braces, in a code sample for example.

- Everything in `site.json`: `{{ product.name }}`, `{{ product.version }}`,
  `{{ repo_url }}`, `{{ pricing.refund_days }}`, `{{ vendor.contact_url }}`.
- `{{ root }}`, `{{ seller }}`, `{{ Seller }}`.
- `{{ pricing.pro.display }}` and `{{ pricing.team.display }}` (the price with
  its currency sign), `{{ pricing.trial_days }}`, `{{ pricing.summary }}` (one
  sentence that is right whether or not sales are open).
- `{{ legal.effective_date_long }}` and `{{ legal.governing_law_clause }}`.
- `{{ disclaimer.lead }}` (the first two sentences of the footer disclaimer),
  `{{ disclaimer.rest }}` and `{{ disclaimer.full }}`.
- The app's own notice texts from `counterthesis/notices.py`, word for word:
  `{{ notices.NO_TELEMETRY }}`, `{{ notices.NOT_AFFILIATED }}`,
  `{{ notices.DISCLAIMER_SHORT }}`, `{{ notices.FRED_NOTICE }}` and the other
  constants there, plus three ready-made blocks built from the same file:
  `{{ notices.contacts_table }}` (service, when it is contacted),
  `{{ notices.data_sources_table }}` (the full table) and
  `{{ notices.acknowledgement_list }}`. Use these instead of retyping a
  notice: a retyped notice goes stale.

What depends on the pricing state (buttons, "planned price", the founder
note) is decided in `pricing_state()` in the build script, not in a template.

## The check

It runs at the end of every build, and alone with `--check`. It fails, with a
list, when:

- an internal link, an asset or an `#anchor` does not resolve. `demo/` is
  exempt, and so is `assets/og.png` until the file exists;
- a page loads anything from another origin: a font, a script, a style sheet,
  an image, a frame. Ordinary links to other sites are fine;
- a page has no title or no description, or does not have exactly one `h1`;
- a page carries a script other than `assets/site.js`, an inline script or an
  inline event handler, a `mailto:` link, a `<base>` element, an image without
  alt text, or a URL that starts with `/`;
- a page contains a phrase from `lint_phrases.txt`;
- with `--check`: a file in `docs/` is missing or out of date, or a page in
  `docs/` no longer has a source.

A link to an article that is not written yet fails the check and names the
source file it expects. That is deliberate: the landing page links to
`docs/data-sources.html` and the pricing page to `legal/refunds.html`, so the
check stays red until both exist.

## The lint file

`lint_phrases.txt` holds the wording the site must never use: claims about
returns or accuracy, the output described as advice, invented social proof,
urgency, "lifetime". One entry per line, each with its reason:

    win rate  # rule 1: no win rates; the app's own term is "hit rate"
    /\b\d+\s?% off\b/  # rule 3: no "was" prices

A plain phrase matches whole words, in any letter case, with a hyphen or a
space between the words. `/.../` is a regular expression. The lint reads a
page's text, its title and description, alt text and labels, and its
structured data.

Two ways to permit a use, both narrow:

- `lint_allow: [phrase]` in a page's front matter, for a page that has to use
  the words in a denial or a definition. Give the entry as it is written in
  the lint file, or the exact words the check reported.
- An `allow:` line in the lint file, for one exact sentence that appears on
  every page. There is one: the footer's sentence that denies the claims. If
  you reword that sentence in `disclaimer.txt`, reword the `allow:` line with
  it.

## Fixed points

- **The script.** `assets/site.js` is the theme toggle and the mobile menu,
  nothing else, and every page reads and works without it. The check refuses
  any other script.
- **The share image.** Every page points its Open Graph and Twitter image at
  `assets/og.png`. Put a 1200 by 630 PNG at `site/assets/og.png` and build.
- **The 404 page.** GitHub Pages serves `404.html` for any missing address at
  any depth, so relative links cannot work there. That one page uses
  `site_url` for its links and assets. If the site moves, change `site_url`.
- **The theme.** The site follows the system setting until the reader uses
  the toggle, then stores the choice under the key the app uses (`ct.theme`),
  so a page of the app served from the same address picks it up.
