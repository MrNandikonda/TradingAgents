#!/usr/bin/env python3
"""Build the Counterthesis marketing site: site/ -> docs/ (GitHub Pages).

    .venv/bin/python scripts/build_site.py           build docs/, then check it
    .venv/bin/python scripts/build_site.py --check   check only, write nothing

Sources
    site/site.json               product, vendor, pricing and legal settings
    site/layout.html             the shared head, header and footer
    site/disclaimer.txt          the footer disclaimer, one sentence per line
    site/lint_phrases.txt        wording that must not appear on any page
    site/pages/**/*.html         page templates  -> docs/<same path>
    site/content/<section>/*.md  articles        -> docs/<section>/<slug>.html
    site/assets/*                copied to docs/assets/
    counterthesis/web/           tokens.css, fonts, logo, favicon (read only)
    counterthesis/notices.py     the app's notice texts (read only)

Every source starts with front matter. ``{{ dotted.key }}`` is replaced from
site.json plus the values computed in ``context()``; everything that depends
on the pricing state is decided there, in Python. Every URL in the output is
relative to its page, so docs/ works from any base path. docs/demo/ belongs
to another script and is never written, checked or deleted here.

Needs only the standard library and markdown-it-py. site/README.md is the
guide for people; this file is the whole generator.
"""

from __future__ import annotations

import argparse
import copy
import csv
import html
import json
import posixpath
import re
import sys
import types
from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
OUT = ROOT / "docs"
APP = ROOT / "counterthesis"

# Folder under site/content/ -> (name, description of its index page).
SECTIONS = {
    "docs": ("Documentation", "Documentation for {{ product.name }}: installing it, running it and what each screen does."),
    "guides": ("Guides", "Guides to {{ product.name }}, to the method behind it and to the alternatives."),
    "legal": ("Legal", "The terms, privacy notice and licence documents for {{ product.name }}."),
}
NAV = (("Docs", "docs/index.html"), ("Guides", "guides/index.html"), ("Pricing", "pricing.html"), ("Demo", "demo/"))
FONTS = ("sans-latin-400-normal", "sans-latin-500-normal", "sans-latin-600-normal", "serif-latin-400-normal",
         "serif-latin-400-italic", "serif-latin-600-normal", "mono-latin-400-normal")  # preloaded on every page
SCRIPT = "assets/site.js"            # the one script a page may load
NOT_OURS = "demo/"                   # the static demo: another script puts it there
MAY_BE_MISSING = ("assets/og.png",)  # the share image: linked now, added later
ABSOLUTE = ("404.html",)             # GitHub Pages serves this page at any depth, so its URLs start with site_url
CURRENCY = {"USD": "$", "EUR": "\u20ac", "GBP": "\u00a3"}
TODO = '<mark class="todo">[{}. The seller must complete this before selling.]</mark>'
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class Html(str):
    """A value that is already HTML. Plain strings are escaped when inserted."""


@dataclass
class Page:
    url: str            # path under docs/, e.g. "guides/alternatives.html"
    src: str            # where it came from, for messages
    meta: dict          # front matter
    body: str           # template or Markdown source
    section: str = ""   # "docs", "guides", "legal", or "" for a page template
    kind: str = "page"  # "page", "article" or "index"


# ------------------------------------------------------------- small helpers

def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def money(amount: float, currency: str) -> str:
    text = f"{amount:,.2f}".rstrip("0").rstrip(".") if isinstance(amount, float) else f"{amount:,}"
    return f"{CURRENCY[currency]}{text}" if currency in CURRENCY else f"{text} {currency}"


def long_date(iso: object) -> str:
    day = date.fromisoformat(str(iso))
    return f"{day.day} {day.strftime('%B %Y')}"


def table(head: tuple, rows: list) -> Html:
    """A hairline table. The first cell of each row is its header."""
    out = ['<div class="table-scroll"><table class="table"><thead><tr>']
    out += [f'<th scope="col">{esc(cell)}</th>' for cell in head]
    out.append("</tr></thead><tbody>")
    for row in rows:
        cells = "".join(f"<td>{esc(cell)}</td>" for cell in row[1:])
        out.append(f'<tr><th scope="row">{esc(row[0])}</th>{cells}</tr>')
    out.append("</tbody></table></div>")
    return Html("".join(out))


def listed(value: object) -> list:
    """A front matter value that may be one item or a list of them."""
    return [value] if isinstance(value, str) and value else list(value or [])


def unquote(value: str) -> str:
    value = value.strip()
    return value[1:-1] if len(value) > 1 and value[0] == value[-1] and value[0] in "'\"" else value


def front_matter(text: str, where: str, errors: list) -> tuple:
    """Split the ``---`` block at the top of a source from its body.

    Lines are ``key: value``. A value may be quoted, a ``[a, b]`` list, or
    empty and followed by ``- item`` lines.
    """
    if not text.startswith("---"):
        return {}, text
    head, closed, body = text[3:].partition("\n---")
    if not closed:
        errors.append(f"{where}: the front matter is not closed with a --- line")
        return {}, text
    meta, key = {}, None
    for line in head.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.lstrip().startswith("- ") and key is not None:
            meta[key] = (meta[key] if isinstance(meta[key], list) else []) + [unquote(line.lstrip()[2:])]
            continue
        key, colon, value = line.partition(":")
        if not colon:
            errors.append(f"{where}: front matter line without a colon: {line.strip()!r}")
            continue
        key, value = key.strip(), value.strip()
        if value.startswith("[") and value.endswith("]"):
            meta[key] = [unquote(v) for v in next(csv.reader([value[1:-1]], skipinitialspace=True), []) if v.strip()]
        else:
            meta[key] = unquote(value)
    return meta, body.partition("\n")[2]


VARIABLE = re.compile(r"(?<!\\)\{\{\s*([A-Za-z]\w*(?:\.\w+)*)\s*\}\}")


def fill(text: str, ctx: dict, where: str, errors: list, escape=esc) -> str:
    """Replace every ``{{ dotted.key }}``. Write ``\\{{`` for a literal brace pair."""
    def swap(match: re.Match) -> str:
        value = ctx
        for part in match.group(1).split("."):
            value = value.get(part) if isinstance(value, dict) else None
        if value is None or isinstance(value, (dict, list)):
            errors.append(f"{where}: {{{{ {match.group(1)} }}}} has no value")
            return ""
        return fill(value, ctx, where, errors, escape) if isinstance(value, Html) else escape(value)
    return VARIABLE.sub(swap, text).replace("\\{{", "{{")


def markdown(text: str) -> str:
    """Markdown to HTML: tables on, raw HTML allowed, an id on every heading,
    and links to another ``.md`` file pointed at its ``.html`` page."""
    md = MarkdownIt("commonmark", {"html": True}).enable("table")
    tokens, seen = md.parse(text), {}
    for index, token in enumerate(tokens):
        if token.type == "heading_open":
            words = "".join(t.content for t in tokens[index + 1].children or [] if t.type in ("text", "code_inline"))
            slug = re.sub(r"[^a-z0-9]+", "-", words.lower()).strip("-") or "section"
            seen[slug] = seen.get(slug, 0) + 1
            token.attrSet("id", slug if seen[slug] == 1 else f"{slug}-{seen[slug]}")
        for child in token.children or []:
            href = str(child.attrGet("href") or "") if child.type == "link_open" else ""
            if href and not urlsplit(href).scheme and re.search(r"\.md(#|$)", href):
                child.attrSet("href", re.sub(r"\.md(?=#|$)", ".html", href))
    out = md.renderer.render(tokens, md.options, {})
    return out.replace("<table>", '<div class="table-scroll"><table>').replace("</table>", "</table></div>")


# ---------------------------------------------------- site.json and context

def notices() -> dict:
    """The app's own notice texts, so pages reuse them word for word."""
    source = APP / "notices.py"  # run from its text, so that nothing is written beside the app's code
    module = types.ModuleType("counterthesis_notices")
    exec(compile(source.read_text("utf-8"), str(source), "exec"), vars(module))
    out = {k: v for k, v in vars(module).items() if k.isupper() and not k.startswith("_") and isinstance(v, str)}
    rows = module.DATA_SOURCES
    out["contacts_table"] = table(("Service", "When the app contacts it"), [(r["name"], r["when"]) for r in rows])
    out["data_sources_table"] = table(
        ("Service", "Used for", "When", "Key", "Terms"),
        [(r["name"], r["used_for"], r["when"], r["key"], r["terms_note"]) for r in rows],
    )
    points = "".join(f"<li>{esc(point)}</li>" for point in module.ACKNOWLEDGEMENT_POINTS)
    out["acknowledgement_list"] = Html(f"<ol>{points}</ol>")
    return out


def pricing_state(site: dict, errors: list, warnings: list) -> dict:
    """Everything on the site that depends on whether licences are on sale."""
    pricing = site["pricing"]
    show = lambda plan: money(pricing[plan]["price"], pricing["currency"])
    trial = json.loads((APP / "vendor.json").read_text("utf-8"))["license"]["trial_days"]  # the app's own setting
    out = {"status": Html(""), "founder_note": Html(""), "live": {}, "trial_days": trial}
    for plan, label in (("pro", "Pro"), ("team", "Team")):
        url = pricing[plan].get("checkout_url")
        live = out["live"][plan] = bool(pricing["on_sale"] and url)
        if pricing["on_sale"] and not url:
            warnings.append(f"site.json: pricing.on_sale is true but pricing.{plan}.checkout_url is not set, "
                            f"so {label} is shown as not on sale yet")
        if live:
            action = f'<a class="button button-primary" href="{esc(url)}">Buy {label} for {show(plan)}</a>'
        else:
            action = ('<a class="button" href="{{ root }}docs/index.html">Use the built-in trial</a>'
                      '<span class="plan-wait">Not on sale yet</span>')
        out[plan] = {**pricing[plan], "display": show(plan), "action": Html(action),
                     "price_label": "Price" if live else "Planned price"}
    seats = pricing["team"]["seats"]
    if not any(out["live"].values()):
        out["status"] = Html(
            '<div class="notice" role="note"><p class="notice-title">Licences are not on sale yet.</p>'
            "<p>The prices on this page are planned prices and can change before sales open. Nothing here can be "
            f"bought today. In the meantime the free core has no time limit, and everything in Pro runs as a {trial}-day "
            "trial that is built into the app, with no sign-up and no card.</p></div>"
        )
        out["summary"] = Html(f"Licences are not on sale yet. The planned prices are {show('pro')} for Pro and "
                              f"{show('team')} for a team of {seats}, each a single payment.")
    else:
        out["summary"] = Html(f"Pro is {show('pro')} and Team, for {seats} people, is {show('team')}. "
                              "Each is a single payment.")
    # The free core's button is the page's main action until something can be bought.
    primary = "" if any(out["live"].values()) else " button-primary"
    out["free"] = {"action": Html(f'<a class="button{primary}" href="{{{{ root }}}}docs/index.html">Run it yourself</a>')}
    founder = pricing["founder"]
    out["founder"] = {**founder, "display": money(founder["price"], pricing["currency"])}
    if founder["enabled"]:
        if not founder.get("code") or not founder.get("limit"):
            errors.append("site.json: pricing.founder.enabled is true, so pricing.founder.code and "
                          "pricing.founder.limit must both be set")
        else:
            lead = "Founder price" if out["live"]["pro"] else "Planned founder price"
            out["founder_note"] = Html(
                f'<p class="founder-note"><strong>{lead}: {out["founder"]["display"]}</strong> for the first '
                f'{founder["limit"]:,} Pro licences sold, with the code <code>{esc(founder["code"])}</code> at '
                f"checkout. After those are sold the price is {show('pro')}.</p>"
            )
    return out


def software_jsonld(site: dict, live: dict, description: str) -> str:
    """schema.org SoftwareApplication for the landing page. No ratings, no reviews."""
    product, pricing = site["product"], site["pricing"]
    offers = [{"@type": "Offer", "name": "Free core", "price": "0", "priceCurrency": pricing["currency"],
               "description": "The core application, under the Apache License 2.0."}]
    for plan, label in (("pro", "Pro"), ("team", "Team")):
        if live[plan]:
            offers.append({"@type": "Offer", "name": label, "price": str(pricing[plan]["price"]),
                           "priceCurrency": pricing["currency"], "url": pricing[plan]["checkout_url"]})
    data = {
        "@context": "https://schema.org",
        "@type": "SoftwareApplication",
        "name": product["name"],
        "description": description,
        "url": site["site_url"],
        "softwareVersion": product["version"],
        "applicationCategory": "FinanceApplication",
        "operatingSystem": "Docker, or Python 3.11 or later",
        "license": "https://www.apache.org/licenses/LICENSE-2.0",
        "isAccessibleForFree": True,
        "offers": offers,
        "sameAs": [site["repo_url"]],
        "isBasedOn": {"@type": "SoftwareSourceCode", "name": "TradingAgents", "version": "0.7.1",
                      "license": "https://www.apache.org/licenses/LICENSE-2.0",
                      "codeRepository": "https://github.com/TauricResearch/TradingAgents"},
    }
    text = json.dumps(data, indent=2, ensure_ascii=False).replace("</", "<\\/").replace("{{", "{ {")
    return f'<script type="application/ld+json">\n{text}\n</script>'


def context(site: dict, errors: list, warnings: list) -> dict:
    """site.json plus every derived value a template can use."""
    ctx = copy.deepcopy(site)
    start, _, last_word = ctx["product"]["tagline"].rpartition(" ")  # the last word takes the accent in the hero
    ctx["product"]["tagline_marked"] = Html(f'{esc(start)} <span class="hero-accent">{esc(last_word)}</span>')
    vendor = ctx["vendor"]
    seller = vendor["legal_name"] or f"the maker of {ctx['product']['name']}"
    ctx["seller"], ctx["Seller"] = seller, seller[:1].upper() + seller[1:]
    vendor["legal_name"] = seller
    vendor["country"] = vendor["country"] or Html(TODO.format("Seller's country: not completed"))
    law = vendor["governing_law"]
    vendor["governing_law"] = law or Html(TODO.format("Governing law: not completed"))
    ctx["legal"]["governing_law_clause"] = (
        f"These terms are governed by the laws of {law}." if law else Html(TODO.format("Governing law: not completed"))
    )
    ctx["legal"]["effective_date_long"] = long_date(ctx["legal"]["effective_date"])
    lines = [line.strip() for line in (SITE / "disclaimer.txt").read_text("utf-8").splitlines() if line.strip()]
    ctx["disclaimer"] = {"lead": Html(" ".join(lines[:2])), "rest": Html(" ".join(lines[2:])), "full": Html(" ".join(lines))}
    ctx["notices"] = notices()
    ctx["pricing"].update(pricing_state(site, errors, warnings))
    return ctx


# ------------------------------------------------------------------- pages

def collect(errors: list) -> list:
    """Every page of the site, unrendered: templates, articles and section indexes."""
    pages = []
    for path in sorted((SITE / "pages").rglob("*.html")):
        meta, body = front_matter(path.read_text("utf-8"), rel(path), errors)
        pages.append(Page(path.relative_to(SITE / "pages").as_posix(), rel(path), meta, body))
    for section, (name, description) in SECTIONS.items():
        articles, intro = [], {}
        for path in sorted((SITE / "content" / section).glob("*.md")):
            if path.name == "README.md":
                continue
            meta, body = front_matter(path.read_text("utf-8"), rel(path), errors)
            try:
                meta["order"] = float(meta.get("order") or 1000)
                meta["updated"] = date.fromisoformat(meta["updated"]).isoformat() if meta.get("updated") else ""
            except (TypeError, ValueError):
                errors.append(f"{rel(path)}: order must be a number and updated a date written as 2026-12-18")
                continue
            if path.stem == "index":  # optional: its text goes above the list on the section's index page
                intro = {**meta, "intro": body}
            else:
                articles.append(Page(f"{section}/{path.stem}.html", rel(path), meta, body, section, "article"))
        articles.sort(key=lambda page: (page.meta["order"], page.meta.get("title", "")))
        meta = {"title": name, "description": description, **intro}
        pages += articles + [Page(f"{section}/index.html", f"site/content/{section}/", meta, "", section, "index")]
    return pages


def body_of(page: Page, pages: list, ctx: dict, errors: list) -> str:
    """The HTML that goes inside <main>."""
    if page.kind == "page":
        return fill(page.body, ctx, page.src, errors)
    name = SECTIONS[page.section][0]
    siblings = [p for p in pages if p.section == page.section and p.kind == "article"]
    if page.kind == "index":
        rows = []
        for number, other in enumerate(siblings, 1):
            rows.append(
                f'<li><span class="index-no mono" aria-hidden="true">{number:02d}</span>'
                f'<a class="index-title" href="{posixpath.basename(other.url)}">{esc(other.meta.get("title", other.url))}</a>'
                f'<span class="index-note">{fill(other.meta.get("description", ""), ctx, other.src, errors)}</span></li>'
            )
        listing = f'<ol class="index-list">{"".join(rows)}</ol>' if rows else '<p class="index-empty">No pages here yet.</p>'
        intro = markdown(fill(page.meta.get("intro", ""), ctx, page.src, errors))
        return (f'<div class="wrap article-wrap"><header class="article-head"><h1>{esc(page.meta["title"])}</h1></header>'
                f'<div class="prose index-intro">{intro}</div>{listing}</div>')
    items = []
    for other in siblings:
        current = ' aria-current="page"' if other is page else ""
        label = other.meta.get("nav_title") or other.meta.get("title") or other.url
        items.append(f'<li><a href="{posixpath.basename(other.url)}"{current}>{esc(label)}</a></li>')
    stamp = ""
    if page.section == "legal":
        stamp = f'<p class="article-meta">Effective {ctx["legal"]["effective_date_long"]}</p>'
    elif page.meta.get("updated"):
        stamp = f'<p class="article-meta">Updated {long_date(page.meta["updated"])}</p>'
    return (
        f'<div class="wrap article-wrap has-nav"><nav class="section-nav" aria-label="{name}">'
        f'<p class="label"><a href="index.html">{name}</a></p><ol>{"".join(items)}</ol></nav>'
        f'<article class="article"><header class="article-head"><p class="label"><a href="index.html">{name}</a></p>'
        f'<h1>{esc(page.meta.get("title", ""))}</h1>{stamp}</header>'
        f'<div class="prose">{markdown(fill(page.body, ctx, page.src, errors))}</div></article></div>'
    )


def head_tags(page: Page, ctx: dict, site: dict, description: str) -> str:
    """Canonical link, Open Graph and Twitter tags, font preloads, structured data."""
    title, product = esc(page.meta.get("title", "")), ctx["product"]
    canonical = esc(ctx["site_url"] + re.sub(r"(^|/)index\.html$", r"\1", page.url))
    image = esc(ctx["site_url"] + MAY_BE_MISSING[0])
    tags = ['<meta name="robots" content="noindex">' if page.url in ABSOLUTE else f'<link rel="canonical" href="{canonical}">']
    tags += [
        f'<meta property="og:type" content="{"article" if page.kind == "article" else "website"}">',
        f'<meta property="og:site_name" content="{esc(product["name"])}">',
        f'<meta property="og:title" content="{title}">',
        f'<meta property="og:description" content="{esc(description)}">',
        f'<meta property="og:url" content="{canonical}">',
        f'<meta property="og:image" content="{image}">',
        f'<meta property="og:image:alt" content="{esc(product["name"])}: {esc(product["tagline"])}">',
        '<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="twitter:title" content="{title}">',
        f'<meta name="twitter:description" content="{esc(description)}">',
        f'<meta name="twitter:image" content="{image}">',
    ]
    tags += [f'<link rel="preload" href="{{{{ root }}}}assets/fonts/ibm-plex-{esc(font)}.woff2" as="font" type="font/woff2" crossorigin>'
             for font in FONTS + tuple(listed(page.meta.get("fonts")))]
    if page.meta.get("jsonld") == "software":
        tags.append(software_jsonld(site, ctx["pricing"]["live"], description))
    return "\n".join(tags)


def render(site: dict, errors: list, warnings: list) -> tuple:
    """The whole site in memory: ({path under docs/: bytes}, its pages)."""
    ctx = context(site, errors, warnings)
    layout = (SITE / "layout.html").read_text("utf-8")
    pages = collect(errors)
    legal = [p for p in pages if p.section == "legal" and p.kind == "article"]
    name = ctx["product"]["name"]
    outputs = {}
    for page in pages:
        root = ctx["site_url"] if page.url in ABSOLUTE else "../" * page.url.count("/")
        local = {**ctx, "root": root}
        title = page.meta.get("title", "")
        description = fill(page.meta.get("description", ""), local, page.src, errors, escape=str)
        nav = []
        for label, target in NAV + (("GitHub", ctx["repo_url"]),):
            here = target == page.url or bool(page.section and target.startswith(page.section + "/"))
            current = ' aria-current="page"' if here else ""
            nav.append(f'<li><a class="nav-link" href="{esc(target if "://" in target else root + target)}"{current}>{label}</a></li>')
        links = "".join(f'<li><a href="{root}{p.url}">{esc(p.meta.get("nav_title") or p.meta.get("title", p.url))}</a></li>'
                        for p in legal)
        local["page"] = {
            "title": title and (title if name in title else f"{title} \u00b7 {name}"),
            "description": description,
            "body_class": f"page-{posixpath.basename(page.url)[:-5]} kind-{page.kind} section-{page.section or 'none'}",
            "nav": Html("".join(nav)),
            "legal_links": Html(f'<div><h2 class="label">Legal</h2><ul>{links}</ul></div>' if links else ""),
            "head": Html(head_tags(page, ctx, site, description)),
        }
        if page.meta.get("layout") == "none":
            template = page.body
        else:  # the body is final HTML: keep its braces out of the second pass
            template = layout
            local["page"]["body"] = Html(body_of(page, pages, local, errors).replace("{{", "\\{{"))
        outputs[page.url] = fill(template, local, page.src, errors).encode("utf-8")

    web = APP / "web"
    for source, target in ((web / "tokens.css", "assets/tokens.css"), (web / "logo.svg", "assets/logo.svg"),
                           (web / "favicon.svg", "assets/favicon.svg")):
        outputs[target] = source.read_bytes()
    for path in sorted(web.joinpath("fonts").iterdir()):
        outputs[f"assets/fonts/{path.name}"] = path.read_bytes()
    for path in sorted(p for p in (SITE / "assets").rglob("*") if p.is_file()):
        outputs[f"assets/{path.relative_to(SITE / 'assets').as_posix()}"] = path.read_bytes()

    urls = [(ctx["site_url"] + re.sub(r"(^|/)index\.html$", r"\1", p.url), p.meta.get("updated") if p.kind == "article" else "")
            for p in pages if p.url not in ABSOLUTE]
    if (OUT / NOT_OURS / "index.html").exists():
        urls.append((ctx["site_url"] + NOT_OURS, None))
    entries = "".join(f"  <url><loc>{esc(loc)}</loc>{'<lastmod>' + esc(day) + '</lastmod>' if day else ''}</url>\n"
                      for loc, day in urls)
    outputs["sitemap.xml"] = ('<?xml version="1.0" encoding="UTF-8"?>\n'
                              '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                              f"{entries}</urlset>\n").encode("utf-8")
    outputs["robots.txt"] = f"User-agent: *\nAllow: /\n\nSitemap: {ctx['site_url']}sitemap.xml\n".encode("utf-8")
    outputs[".nojekyll"] = b""
    return outputs, pages


def write(outputs: dict) -> None:
    """Write docs/. Pages that no longer have a source are removed; nothing else is."""
    for name, data in outputs.items():
        target = OUT / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists() or target.read_bytes() != data:
            target.write_bytes(data)
    for old in sorted(OUT.rglob("*.html")):
        name = old.relative_to(OUT).as_posix()
        if name not in outputs and not name.startswith(NOT_OURS):
            old.unlink()
            print(f"removed {name} (it no longer has a source)")


# ------------------------------------------------------------------- check

LOADS = {"script": ("src",), "img": ("src", "srcset"), "source": ("src", "srcset"), "video": ("src", "poster"),
         "audio": ("src",), "iframe": ("src",), "embed": ("src",), "track": ("src",), "object": ("data",), "input": ("src",)}
RELS_THAT_DO_NOT_LOAD = {"canonical", "alternate", "author", "license", "help", "next", "prev", "me"}
READ_ALOUD = ("alt", "title", "aria-label", "placeholder")
META_WORDS = ("description", "og:title", "og:description", "og:image:alt", "twitter:title", "twitter:description")
CSS_URL = re.compile(r"""url\(\s*['"]?([^'")]+)['"]?\s*\)|@import\s+['"]([^'"]+)['"]""")


class Scan(HTMLParser):
    """What the check needs from one page: references, ids, words and counts."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.refs, self.ids, self.words, self.problems = [], set(), [], []
        self.title, self.description, self.h1, self.inside = "", "", 0, []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        a = {key: value or "" for key, value in attrs}
        if tag not in VOID:
            self.inside.append((tag, a.get("type", "").lower()))
        if a.get("id"):
            self.ids.add(a["id"])
        self.words += [a[name] for name in READ_ALOUD if a.get(name)]
        self.problems += [f"inline event handler ({name}=)" for name in a if name.startswith("on")]
        self.refs += [("load", first or second) for first, second in CSS_URL.findall(a.get("style", ""))]
        if tag == "h1":
            self.h1 += 1
        elif tag in ("a", "area") and "href" in a:
            self.refs.append(("link", a["href"]))
        elif tag == "form" and "action" in a:
            self.refs.append(("link", a["action"]))
        elif tag == "base":
            self.problems.append("a <base> element changes where relative URLs point")
        elif tag == "img" and "alt" not in a:
            self.problems.append(f"image without alt text ({a.get('src', '')})")
        elif tag == "link" and "href" in a:
            loads = not set(a.get("rel", "").lower().split()) <= RELS_THAT_DO_NOT_LOAD
            self.refs.append(("load" if loads else "link", a["href"]))
        elif tag == "meta":
            key = (a.get("name") or a.get("property") or "").lower()
            if key == "description":
                self.description = a.get("content", "")
            if key in META_WORDS:
                self.words.append(a.get("content", ""))
            if key in ("og:image", "og:url", "twitter:image"):
                self.refs.append(("link", a.get("content", "")))
        elif tag == "script" and "src" not in a and a.get("type", "").lower() != "application/ld+json":
            self.problems.append(f"inline <script> (the only script allowed is {SCRIPT})")
        for name in LOADS.get(tag, ()):
            for part in a.get(name, "").split(","):
                if part.strip():
                    self.refs.append(("script" if tag == "script" else "load", part.strip().split(" ")[0]))

    def handle_endtag(self, tag: str) -> None:
        names = [name for name, _ in self.inside]
        if tag in names:
            del self.inside[len(names) - 1 - names[::-1].index(tag):]

    def handle_data(self, data: str) -> None:
        names = [name for name, _ in self.inside]
        tag, kind = self.inside[-1] if self.inside else ("", "")
        if tag == "style":
            self.refs += [("load", first or second) for first, second in CSS_URL.findall(data)]
        elif tag != "script" or kind == "application/ld+json":
            self.words.append(data)
            if tag == "title" and "svg" not in names:
                self.title += data


def plain(text: str) -> str:
    """Text as the lint reads it: one line, plain quotes and hyphens."""
    for odd, simple in (("\u2018", "'"), ("\u2019", "'"), ("\u201c", '"'), ("\u201d", '"'), ("\u2010", "-"),
                        ("\u2011", "-"), ("\u2013", "-"), ("\u2014", "-"), ("\u00a0", " "), ("\u00ad", "")):
        text = text.replace(odd, simple)
    return " ".join(text.split())


def lint_rules(site: dict, errors: list) -> tuple:
    """site/lint_phrases.txt -> ([(as written, pattern, reason)], [exact sentences that are allowed])."""
    rules, allowed = [], []
    for number, raw in enumerate((SITE / "lint_phrases.txt").read_text("utf-8").splitlines(), 1):
        line, _, reason = raw.partition("  #")
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.lower().startswith("allow:"):
            allowed.append(plain(fill(line[6:], site, f"site/lint_phrases.txt line {number}", errors, escape=str)))
            continue
        if len(line) > 2 and line.startswith("/") and line.endswith("/"):
            source = line[1:-1]
        else:  # a phrase: whole words, any spacing, a hyphen or a space between words
            source = r"(?<!\w)" + r"[\s-]+".join(re.escape(word) for word in re.split(r"[\s-]+", line)) + r"(?!\w)"
        try:
            rules.append((line, re.compile(source, re.IGNORECASE), reason.strip()))
        except re.error as exc:
            errors.append(f"site/lint_phrases.txt line {number}: not a valid pattern ({exc})")
    return rules, allowed


def check(outputs: dict, pages: list, site: dict, errors: list) -> tuple:
    """Every problem a reader or a reviewer would hit: (problems, notes)."""
    problems, notes = [], set()
    rules, allowed = lint_rules(site, errors)
    site_url = site["site_url"]
    scans = {}
    for page in pages:
        scans[page.url] = Scan()
        scans[page.url].feed(outputs[page.url].decode("utf-8"))

    def resolve(owner: str, kind: str, url: str) -> None:
        """Report ``url``, found in the file ``owner``, if it does not hold up."""
        url = url.strip()
        parts = urlsplit(url)
        if url in ("", "#", "#top") or parts.scheme == "data":
            return
        if parts.scheme in ("mailto", "tel", "javascript"):
            problems.append(f"{owner}: {url} is a {parts.scheme}: link; contact goes through vendor.contact_url, "
                            "and links carry no script")
            return
        if url.startswith(site_url):  # our own origin, written out in full
            target = urlsplit(url[len(site_url):]).path
        elif parts.scheme or parts.netloc:
            if kind != "link":
                problems.append(f"{owner}: loads {url} from another origin")
            return
        elif parts.path.startswith("/"):
            problems.append(f"{owner}: {url} starts with a slash; write it relative to the page")
            return
        elif parts.path and owner in ABSOLUTE:
            problems.append(f"{owner}: {url} is relative, but this page is served at any depth; "
                            "start it with {{ root }}")
            return
        else:
            target = posixpath.normpath(posixpath.join(posixpath.dirname(owner), parts.path)) if parts.path else owner
            target += "/" if parts.path.endswith("/") else ""
        target = "" if target in (".", "./") else target
        if target.startswith(".."):
            problems.append(f"{owner}: {url} points outside the site")
            return
        if (target + "/").startswith(NOT_OURS):
            if not (OUT / NOT_OURS).is_dir():
                notes.add(f"{NOT_OURS} is linked but does not exist yet (another script adds the demo)")
            return
        if target == "" or target.endswith("/") or any(name.startswith(target + "/") for name in outputs):
            target = posixpath.join(target, "index.html")
        if kind == "script" and target != SCRIPT:
            problems.append(f"{owner}: loads the script {url}; the only script allowed is {SCRIPT}")
        if target not in outputs and not (OUT / target).is_file():
            if target in MAY_BE_MISSING:
                notes.add(f"{target} is referenced but does not exist yet (it is added later)")
                return
            article = re.fullmatch(r"(%s)/([^/]+)\.html" % "|".join(SECTIONS), target)
            hint = f" (expected source: site/content/{article.group(1)}/{article.group(2)}.md)" if article else ""
            problems.append(f"{owner}: {url} does not resolve{hint}")
        elif parts.fragment and target in scans and parts.fragment not in scans[target].ids:
            problems.append(f"{owner}: {url} points at an id that {target} does not have")

    for page in pages:
        scan, where = scans[page.url], page.url
        for kind, url in scan.refs:
            resolve(where, kind, url)
        problems += [f"{where}: {problem}" for problem in scan.problems]
        if not scan.title.strip():
            problems.append(f"{where}: no title (set title in the front matter of {page.src})")
        if not scan.description.strip():
            problems.append(f"{where}: no description (set description in the front matter of {page.src})")
        if scan.h1 != 1:
            why = " (an article's title is its h1: start the body at ##)" if page.kind == "article" else ""
            problems.append(f"{where}: {scan.h1} h1 headings; a page has exactly one{why}")
        text = plain(" ".join(scan.words))
        for sentence in allowed:
            text = text.replace(sentence, " ")
        permitted = {plain(str(item)).lower() for item in listed(page.meta.get("lint_allow"))}
        for written, pattern, reason in rules:
            for match in pattern.finditer(text):
                if written.lower() in permitted or match.group(0).lower() in permitted:
                    continue
                around = text[max(0, match.start() - 40):match.end() + 40]
                problems.append(f'{where}: "{match.group(0)}" is on the lint list ({reason or written}): "...{around}..."')
                break
    for name, data in outputs.items():
        if name.endswith(".css"):
            for first, second in CSS_URL.findall(data.decode("utf-8")):
                resolve(name, "load", first or second)
    return problems, sorted(notes)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the marketing site into docs/, then check it.")
    parser.add_argument("--check", action="store_true", help="check the site and docs/ without writing anything")
    parser.add_argument("--out", type=Path, help="write somewhere other than docs/ (for trying things out)")
    args = parser.parse_args()
    global OUT
    OUT = (args.out or OUT).resolve()

    errors, warnings = [], []
    try:
        site = json.loads((SITE / "site.json").read_text("utf-8"))
        outputs, pages = render(site, errors, warnings)
        problems, notes = check(outputs, pages, site, errors)
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"{type(exc).__name__}: {exc}")
    except KeyError as exc:
        errors.append(f"site/site.json has no key {exc}")
    if errors:
        print("build failed:\n" + "\n".join(f"  {line}" for line in dict.fromkeys(errors)), file=sys.stderr)
        return 2

    if args.check:
        for name, data in outputs.items():
            if not (OUT / name).is_file():
                problems.append(f"{name}: missing from {OUT.name}/ (run the build)")
            elif (OUT / name).read_bytes() != data:
                problems.append(f"{name}: {OUT.name}/ is out of date (run the build)")
        for old in sorted(OUT.rglob("*.html")):
            name = old.relative_to(OUT).as_posix()
            if name not in outputs and not name.startswith(NOT_OURS):
                problems.append(f"{name}: has no source any more (run the build to remove it)")
    else:
        write(outputs)
        print(f"built {len(pages)} pages and {len(outputs) - len(pages)} other files into {OUT}")

    for line in warnings:
        print(f"warning: {line}")
    for line in notes:
        print(f"note: {line}")
    problems = list(dict.fromkeys(problems))
    if problems:
        print(f"check: FAILED, {len(problems)} problem{'s' if len(problems) != 1 else ''}")
        for line in problems:
            print(f"  {line}")
        return 1
    print(f"check: ok ({len(pages)} pages)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
