// The memo: the committee's filings typeset as a research note. Parts are the
// teams (roman numerals), sections are what each agent filed. Agent text is
// untrusted markdown and always goes through js/markdown.js.
import { MEMO_NOTICE } from "../contracts.js";
import { dateTime, timeOfDay } from "../format.js";
import { cx, html } from "../html.js";
import { Markdown } from "../markdown.js";
import { Mark } from "../ui/marks.js";
import { partStarted } from "./outline.js";
import { Spread } from "./spread.js";

function Section({ block, model, live }) {
  const { def } = block;
  const section = model.sections[def.key];
  if (!block.filed) {
    if (block.status !== "in_progress") return null;
    return html`
      <div class="memo-section is-pending">
        <p class="memo-pending"><${Mark} status="in_progress" /><span>${def.agent} is in session. ${def.title} will be filed here.</span></p>
      </div>
    `;
  }
  const when = section.updated_at ? (live ? timeOfDay(section.updated_at) : dateTime(section.updated_at)) : "";
  return html`
    <section class="memo-section" id=${`s-${def.key}`} aria-labelledby=${`h-${def.key}`}>
      <header class="memo-section-head">
        <h3 class="memo-section-title" id=${`h-${def.key}`} tabindex="-1">${section.title || def.title}</h3>
        <p class="byline">${section.agent || def.agent}${when ? html` \u00b7 filed <time datetime=${section.updated_at}>${when}</time>` : ""}</p>
      </header>
      <${Markdown} text=${section.content} baseLevel=${4} />
    </section>
  `;
}

export function Memo({ model, parts, live }) {
  const shown = parts.filter(partStarted);
  return html`
    <article class=${cx("memo", "sheet", live && "is-live")} aria-label="Memo">
      ${shown.length === 0 &&
      html`
        <div class="memo-empty">
          ${model.status === "queued"
            ? html`<p>Queued. The committee starts as soon as a slot is free.</p>`
            : model.status === "running"
              ? html`<p>The committee is taking its seats. The first filings arrive in a moment.</p>`
              : html`<p>Nothing was filed before this run stopped.</p>`}
        </div>
      `}
      ${shown.map(
        (part) => html`
          <section class=${cx("memo-part", part.id === "part-decision" && "is-decision")} key=${part.id} aria-labelledby=${`p-${part.id}`}>
            <h2 class="memo-part-head" id=${`p-${part.id}`}>
              ${part.numeral && html`<span class="memo-part-numeral mono" aria-hidden="true">${part.numeral}</span>`}
              <span>${part.title}</span>
            </h2>
            ${part.blocks.map((block) =>
              block.type === "spread"
                ? html`<${Spread} key=${block.spread.id} model=${model} block=${block} live=${live} />`
                : html`<${Section} key=${block.def.key} block=${block} model=${model} live=${live} />`,
            )}
          </section>
        `,
      )}
      ${shown.length > 0 && html`<p class="memo-notice">${MEMO_NOTICE}</p>`}
      ${shown.length > 0 && model.disclaimer && html`<p class="memo-disclaimer">${model.disclaimer}</p>`}
    </article>
  `;
}

/** The section index of a finished memo. */
export function Contents({ contents, runId, onJump, current, headingId = "contents-title" }) {
  const link = (item) => html`
    <a
      href=${`#/runs/${encodeURIComponent(runId)}?s=${encodeURIComponent(item.key)}`}
      aria-current=${current === item.key ? "location" : null}
      onClick=${(event) => {
        event.preventDefault();
        onJump(item.key);
      }}
    >
      ${item.title}
    </a>
  `;
  return html`
    <nav class="contents" aria-labelledby=${headingId}>
      <h2 class="label rail-title" id=${headingId}>Contents</h2>
      <ol class="contents-parts">
        ${contents.map(
          (part) => html`
            <li key=${part.id} class="contents-part">
              ${part.items.length === 1 && !part.numeral
                ? html`<span class="contents-part-name is-link">${link({ ...part.items[0], title: part.title })}</span>`
                : html`
                    <span class="contents-part-name">
                      ${part.numeral && html`<span class="mono contents-numeral" aria-hidden="true">${part.numeral}</span>`}
                      ${part.title}
                    </span>
                    <ol class="contents-items">
                      ${part.items.map((item) => html`<li key=${item.key}>${link(item)}</li>`)}
                    </ol>
                  `}
            </li>
          `,
        )}
      </ol>
    </nav>
  `;
}
