// Markdown rendering for agent and news text. That text is UNTRUSTED: a model
// can be talked into writing anything, and news comes from the open web.
//
// The pipeline, in order:
//   1. marked turns markdown into an HTML string. Raw HTML in the source is
//      shown as literal text (a handful of bare formatting tags pass).
//   2. DOMPurify reduces that string to a short allow-list of tags and
//      attributes. No style attributes, no classes or ids, no forms, no
//      scripts, no embedded documents.
//   3. The result is post-processed as DOM: links open in a new tab with
//      rel="noopener noreferrer nofollow" and only http(s) and mailto links
//      survive; images survive only as inline data: bitmaps (nothing is ever
//      fetched from another origin); tables get their own scroll container;
//      headings are shifted so the page outline stays in order.
//
// Nothing here uses innerHTML on the live page: the sanitised fragment is
// attached with replaceChildren().
import { Marked } from "../vendor/marked.esm.js";
import DOMPurify from "../vendor/purify.es.mjs";
import { cx, html, useLayoutEffect, useRef } from "./html.js";

const BARE_FORMATTING_TAG = /^<\/?(?:br|sub|sup|b|i|em|strong|code|kbd|mark|small|del|ins|u|s)\s*\/?>$/i;
const SAFE_LINK = /^(?:https?:\/\/|mailto:)/i;
const SAFE_IMAGE = /^data:image\/(?:png|jpeg|gif|webp);base64,[a-z0-9+/=\s]+$/i;
const NUMERIC_CELL = /^[\s(]*[+\-\u2212]?[$\u20ac\u00a3\u00a5]?\s?\d[\d,.\s]*\s?(?:%|x|bps|bp|[kmb]n?|[kmbt])?[\s)]*$/i;

const ALLOWED_TAGS = [
  "a", "b", "blockquote", "br", "code", "del", "em", "h1", "h2", "h3", "h4", "h5", "h6", "hr", "i",
  "img", "ins", "kbd", "li", "mark", "ol", "p", "pre", "s", "small", "strong", "sub", "sup",
  "table", "tbody", "td", "th", "thead", "tr", "u", "ul",
];
const ALLOWED_ATTR = ["href", "title", "alt", "src", "align", "colspan", "rowspan", "start"];

function escapeHtml(text) {
  return String(text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

const marked = new Marked({ gfm: true, breaks: false, async: false });
marked.use({
  renderer: {
    // Raw HTML is content to show, not markup to run.
    html(token) {
      const raw = String((token && (token.raw ?? token.text)) ?? "");
      return BARE_FORMATTING_TAG.test(raw.trim()) ? raw : escapeHtml(raw);
    },
    // Task-list boxes would be form controls; print them as text.
    checkbox(token) {
      return token && token.checked ? "[x] " : "[ ] ";
    },
  },
});

// A private DOMPurify instance, so nothing else on the page can change it.
const purifier = DOMPurify(window);
const PURIFY_CONFIG = {
  ALLOWED_TAGS,
  ALLOWED_ATTR,
  ALLOW_DATA_ATTR: false,
  ALLOW_ARIA_ATTR: false,
  ALLOWED_URI_REGEXP: SAFE_LINK,
  FORBID_TAGS: ["style", "script", "form", "input", "button", "select", "textarea", "iframe", "object", "embed", "svg", "math", "link", "meta", "base"],
  FORBID_ATTR: ["style", "class", "id", "name", "srcset", "target"],
  RETURN_DOM_FRAGMENT: true,
};

function unwrap(node) {
  node.replaceWith(...node.childNodes);
}

function fixLinks(root) {
  for (const link of root.querySelectorAll("a")) {
    const target = link.getAttribute("href") || "";
    if (!SAFE_LINK.test(target)) {
      unwrap(link);
      continue;
    }
    link.setAttribute("target", "_blank");
    link.setAttribute("rel", "noopener noreferrer nofollow");
    const hint = document.createElement("span");
    hint.className = "visually-hidden";
    hint.textContent = " (opens in a new tab)";
    link.append(hint);
  }
}

function fixImages(root) {
  for (const image of root.querySelectorAll("img")) {
    const source = image.getAttribute("src") || "";
    if (SAFE_IMAGE.test(source)) {
      if (!image.hasAttribute("alt")) image.setAttribute("alt", "");
      image.setAttribute("loading", "lazy");
      image.setAttribute("decoding", "async");
      continue;
    }
    const alt = (image.getAttribute("alt") || "").trim();
    const note = document.createElement("span");
    note.className = "prose-omitted";
    note.textContent = alt ? `[Image not shown: ${alt}]` : "[Image not shown]";
    image.replaceWith(note);
  }
}

// A column that is mostly figures is set as figures: right-aligned in the
// tape face, its head and its odd text cell ("n/a", a range) included. The
// first column names the rows and stays as text.
function fixTables(root) {
  for (const table of root.querySelectorAll("table")) {
    const tally = new Map(); // column -> [numeric cells, filled cells]
    for (const row of table.querySelectorAll("tbody tr")) {
      [...row.children].forEach((cell, column) => {
        const text = (cell.textContent || "").trim();
        if (!text || column === 0) return;
        const count = tally.get(column) || [0, 0];
        if (NUMERIC_CELL.test(text)) count[0] += 1;
        count[1] += 1;
        tally.set(column, count);
      });
    }
    const figures = (column) => {
      const count = tally.get(column);
      return Boolean(count) && count[0] > 0 && count[0] / count[1] >= 0.6;
    };
    for (const row of table.querySelectorAll("tr")) {
      [...row.children].forEach((cell, column) => {
        if (figures(column) && !cell.hasAttribute("align")) cell.classList.add("num");
      });
    }
    const wrap = document.createElement("div");
    wrap.className = "table-scroll";
    table.replaceWith(wrap);
    wrap.append(table);
  }
}

// The memo owns the top of the outline (page title, part, section). Agent
// headings are shifted to start below it, keeping their relative order.
function shiftHeadings(root, baseLevel) {
  const headings = [...root.querySelectorAll("h1, h2, h3, h4, h5, h6")];
  if (!headings.length) return;
  const top = Math.min(...headings.map((node) => Number(node.tagName.slice(1))));
  for (const node of headings) {
    const level = Math.min(6, Number(node.tagName.slice(1)) - top + baseLevel);
    if (`H${level}` === node.tagName) continue;
    const next = document.createElement(`h${level}`);
    next.append(...node.childNodes);
    node.replaceWith(next);
  }
}

/** Markdown text -> sanitised DocumentFragment. */
export function renderMarkdown(text, { baseLevel = 3 } = {}) {
  let rendered;
  try {
    rendered = marked.parse(String(text ?? ""));
  } catch (err) {
    rendered = `<pre>${escapeHtml(String(text ?? ""))}</pre>`;
  }
  const fragment = purifier.sanitize(rendered, PURIFY_CONFIG);
  fixLinks(fragment);
  fixImages(fragment);
  fixTables(fragment);
  shiftHeadings(fragment, Math.min(6, Math.max(1, baseLevel)));
  return fragment;
}

// A table wider than its column scrolls inside its own container. Only a
// container that really scrolls is made focusable (so the keyboard can
// scroll it) and announced as a region.
function watchTables(root) {
  const refresh = () => {
    for (const wrap of root.querySelectorAll(".table-scroll")) {
      if (wrap.scrollWidth > wrap.clientWidth + 1) {
        wrap.setAttribute("tabindex", "0");
        wrap.setAttribute("role", "region");
        wrap.setAttribute("aria-label", "Wide table, scrolls sideways");
      } else {
        wrap.removeAttribute("tabindex");
        wrap.removeAttribute("role");
        wrap.removeAttribute("aria-label");
      }
    }
  };
  refresh();
  if (typeof ResizeObserver !== "function") return () => {};
  const observer = new ResizeObserver(refresh);
  observer.observe(root);
  return () => observer.disconnect();
}

/** Renders untrusted markdown. `baseLevel` is the heading level the text's
 *  top-level headings should take in the page outline. */
export function Markdown({ text, baseLevel = 3, class: className }) {
  const ref = useRef(null);
  useLayoutEffect(() => {
    const node = ref.current;
    if (!node) return undefined;
    node.replaceChildren(renderMarkdown(text, { baseLevel }));
    return watchTables(node);
  }, [text, baseLevel]);
  return html`<div class=${cx("prose", className)} ref=${ref}></div>`;
}
