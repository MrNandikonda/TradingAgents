// The docket: the order of proceedings. Five teams in sequence, each agent
// with its state: pending (hollow mark), in session (ringed, cobalt, slow
// pulse) or filed (solid). The analysts stand side by side because they work
// at the same time; everyone else speaks in turn.
//
// On wide screens the docket is the left rail. On narrow screens it folds
// into a sticky strip (ProgressStrip) that opens to show the full list.
import { AGENT_STATUS_LABEL } from "../format.js";
import { Icon } from "../icons.js";
import { cx, html, useLayoutEffect, useState } from "../html.js";
import { href } from "../router.js";
import { shortAgent, stageLine } from "../run-model.js";
import { AgentMark, Mark } from "../ui/marks.js";

const PARALLEL_TEAM = "Analyst Team";

function AgentName({ agent, runId, short, onJump }) {
  const name = short ? shortAgent(agent.agent) : agent.agent;
  if (!agent.filed || !agent.sectionKey) return html`<span class="docket-agent-name">${name}</span>`;
  return html`
    <a
      class="docket-agent-name"
      href=${href(`/runs/${runId}`, { s: agent.sectionKey })}
      onClick=${(event) => {
        event.preventDefault();
        onJump(agent.sectionKey);
      }}
    >
      ${name}<span class="visually-hidden">: go to the section</span>
    </a>
  `;
}

function TeamRow({ team, runId, onJump }) {
  const parallel = team.name === PARALLEL_TEAM && team.agents.length > 1;
  return html`
    <li class=${cx("docket-team", `is-${team.state}`)}>
      <div class="docket-team-head">
        <span class="docket-numeral mono" aria-hidden="true">${team.numeral}</span>
        <h3 class="docket-team-name">${team.name}</h3>
        ${team.total > 1 && html`<span class="docket-count mono">${team.done}<span aria-hidden="true">/</span><span class="visually-hidden"> of </span>${team.total}<span class="visually-hidden"> filed</span></span>`}
      </div>
      <ul class=${cx("docket-agents", parallel && "is-parallel")}>
        ${team.agents.map(
          (agent) => html`
            <li key=${agent.agent} class=${cx("docket-agent", `is-${agent.status}`)}>
              <${AgentMark} status=${agent.status} />
              <${AgentName} agent=${agent} runId=${runId} short=${parallel} onJump=${onJump} />
              ${!parallel && html`<span class="docket-agent-state mono" aria-hidden="true">${AGENT_STATUS_LABEL[agent.status] || agent.status}</span>`}
            </li>
          `,
        )}
      </ul>
    </li>
  `;
}

/** The key to the three marks. */
function DocketKey() {
  return html`
    <p class="docket-key mono" aria-hidden="true">
      <span><${Mark} status="pending" /> pending</span>
      <span><${Mark} status="in_progress" class="is-still" /> in session</span>
      <span><${Mark} status="completed" /> filed</span>
    </p>
  `;
}

export function Docket({ docket, runId, onJump, headingId = "docket-title" }) {
  return html`
    <section class="docket" aria-labelledby=${headingId}>
      <h2 class="label rail-title" id=${headingId}>Docket</h2>
      <ol class="docket-teams">
        ${docket.map((team) => html`<${TeamRow} key=${team.name} team=${team} runId=${runId} onJump=${onJump} />`)}
      </ol>
      <${DocketKey} />
    </section>
  `;
}

/** The whole docket on one line: every agent's mark, grouped by team, and
 *  what is happening now. Opens to the full list. */
export function ProgressStrip({ model, docket, onJump }) {
  const [open, setOpen] = useState(false);
  const total = docket.reduce((sum, team) => sum + team.total, 0);
  const done = docket.reduce((sum, team) => sum + team.done, 0);

  // Escape closes the open strip. Attached before the browser paints, so
  // the key works from the first frame the list is on screen.
  useLayoutEffect(() => {
    if (!open) return undefined;
    const close = (event) => {
      if (event.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [open]);

  return html`
    <div class=${cx("strip", open && "is-open")}>
      <button type="button" class="strip-bar" aria-expanded=${open ? "true" : "false"} aria-controls="strip-docket" onClick=${() => setOpen(!open)}>
        <span class="strip-marks" aria-hidden="true">
          ${docket.map(
            (team) => html`
              <span class="strip-group" key=${team.name}>
                ${team.agents.map((agent) => html`<${Mark} key=${agent.agent} status=${agent.status} />`)}
              </span>
            `,
          )}
        </span>
        <span class="strip-count mono">${done}<span aria-hidden="true">/</span><span class="visually-hidden"> of </span>${total}<span class="visually-hidden"> filed.</span></span>
        <span class="strip-line">${stageLine(model, docket)}</span>
        <span class="visually-hidden">${open ? "Hide the docket" : "Show the docket"}</span>
        <${Icon} name=${open ? "chevron-up" : "chevron-down"} />
      </button>
      <div class="strip-panel" id="strip-docket" hidden=${!open}>
        <${Docket}
          docket=${docket}
          runId=${model.id}
          headingId="strip-docket-title"
          onJump=${(key) => {
            setOpen(false);
            onJump(key);
          }}
        />
      </div>
    </div>
  `;
}
