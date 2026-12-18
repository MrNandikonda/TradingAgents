// The spread: voices set as facing columns. Bull and bear face each other as
// "Thesis" and "Counterthesis" across a centre rule, each round marked; the
// three risk voices form a three-column spread.
//
// The page order is the speaking order (round 1 thesis, round 1
// counterthesis, round 2 ...), so a screen reader and a narrow screen both
// read the debate as it happened. When the columns no longer fit, they stack
// (css/memo.css, a container query) and a segmented switch lets the reader
// follow one voice.
import { cx, html, useId, useState } from "../html.js";
import { Markdown } from "../markdown.js";
import { spreadRounds } from "../run-model.js";
import { Segmented } from "../ui/fields.js";
import { Mark } from "../ui/marks.js";

function bylineOf(entry) {
  const title = /^Risk Desk:/i.test(entry.def.title) ? "Risk desk" : entry.def.title;
  return `${entry.def.agent} \u00b7 ${title}`;
}

export function Spread({ model, block, live }) {
  const [show, setShow] = useState("all");
  const switchId = useId();
  const voices = block.voices;
  const { rounds, marked } = spreadRounds(model, voices.map((entry) => entry.def.key));
  const options = [{ value: "all", label: voices.length === 2 ? "Both" : "All" }, ...voices.map((entry, index) => ({ value: String(index), label: entry.voice.name }))];
  const shown = (index) => show === "all" || show === String(index);

  // While the debate runs, the next speaker's place is held open.
  const total = rounds.length;
  const waiting = live && voices.some((entry) => entry.status === "in_progress");
  const rows = rounds.map((round) => ({ ...round }));
  if (waiting && (total === 0 || rows[total - 1].cells.every(Boolean)) && total < (Number(model.params.depth) || 1)) {
    rows.push({ number: total + 1, cells: voices.map(() => null) });
  }

  return html`
    <div class=${cx("spread", `voices-${voices.length}`, `shows-${show}`)} role="group" aria-label=${block.spread.label}>
      <div class="spread-switch">
        <span class="label" id=${switchId}>Show</span>
        <span role="radiogroup" aria-labelledby=${switchId}>
          <${Segmented} small value=${show} onChange=${setShow} options=${options} />
        </span>
      </div>
      <div class="spread-grid">
        ${voices.map(
          (entry, index) => html`
            <header key=${entry.def.key} class=${cx("spread-head", `voice-${index}`, entry.voice.tone && `is-${entry.voice.tone}`, !shown(index) && "is-off")} id=${`s-${entry.def.key}`}>
              <h3 class="spread-title" id=${`h-${entry.def.key}`} tabindex="-1">${entry.voice.name}</h3>
              <p class="byline">${bylineOf(entry)}</p>
            </header>
          `,
        )}
        ${rows.map(
          (round) => html`
            ${(marked || rows.length > 1) && html`<h4 class="round-mark" key=${`round-${round.number}`}><span>Round ${round.number}</span></h4>`}
            ${round.cells.map((turn, index) => {
              const entry = voices[index];
              const label = `${entry.voice.name}${marked || rows.length > 1 ? `, round ${round.number}` : ""}`;
              return html`
                <section
                  key=${`${entry.def.key}-${round.number}`}
                  class=${cx("turn", `voice-${index}`, entry.voice.tone && `is-${entry.voice.tone}`, !turn && "is-empty", !shown(index) && "is-off")}
                  aria-label=${label}
                >
                  <h5 class="turn-label">${label}</h5>
                  ${turn
                    ? html`<${Markdown} text=${turn} baseLevel=${6} />`
                    : entry.status === "in_progress"
                      ? html`<p class="memo-pending"><${Mark} status="in_progress" /><span>${entry.def.agent} has the floor or is waiting to reply.</span></p>`
                      : html`<p class="memo-pending is-blank">No turn filed.</p>`}
                </section>
              `;
            })}
          `,
        )}
      </div>
    </div>
  `;
}
