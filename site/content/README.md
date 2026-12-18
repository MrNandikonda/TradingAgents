# Articles

One Markdown file per page, in the folder of its section:

    docs/<slug>.md     ->  docs/docs/<slug>.html
    guides/<slug>.md   ->  docs/guides/<slug>.html
    legal/<slug>.md    ->  docs/legal/<slug>.html

Each section gets an index page built from its articles. An optional
`index.md` in the folder puts text above that list.

Every file starts with front matter:

    ---
    title: Refund policy
    description: How to ask for a refund within {{ pricing.refund_days }} days.
    order: 20
    ---

- `title` is the page's `h1`. Start the body at `##`.
- `title` and `description` are required. `order`, `nav_title`, `updated` and
  `lint_allow` are optional.
- Link to another article by its file name (`[keys](licence-keys.md)`), and
  write every other internal link relative to the page (`../pricing.html`,
  `../demo/`).
- Seller details, prices and dates come from `site/site.json` as variables:
  `{{ seller }}`, `{{ pricing.refund_days }}`, `{{ legal.governing_law_clause }}`.
  Never type a name, an email address or a country. The app's notice texts
  are variables too (`{{ notices.NO_TELEMETRY }}`,
  `{{ notices.data_sources_table }}`): use them instead of retyping.
- Write `\{{` for literal braces in a code sample.

Pages that are already linked from the landing page and the pricing page, and
that the check waits for: `docs/data-sources.md` and `legal/refunds.md`. The
landing page sends readers who want the free alternatives to the guides index,
where `guides/alternatives.md` belongs.

Build and check with `.venv/bin/python scripts/build_site.py`. The full guide,
with every front matter key, every variable and the lint file, is
`site/README.md`.
