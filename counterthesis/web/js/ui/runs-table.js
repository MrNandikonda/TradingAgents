// Runs as a compact table: ticker, analysis date, verdict, status, cost, when.
// On narrow screens each row folds into two lines (css/desk.css); the ARIA
// roles keep it a table for screen readers when it does.
import { dateTime, money, relative } from "../format.js";
import { Icon } from "../icons.js";
import { html } from "../html.js";
import { ratingNoun } from "../rating-words.js";
import { href } from "../router.js";
import { Rating, RunState } from "./marks.js";

function costText(run) {
  const cost = money(run.stats && run.stats.est_cost_usd);
  if (cost !== null) return cost;
  return run.status === "queued" ? "\u2013" : "unknown";
}

export function RunsTable({ runs, caption }) {
  return html`
    <table class="table runs-table" role="table">
      <caption class="visually-hidden">${caption}</caption>
      <thead role="rowgroup">
        <tr role="row">
          <th role="columnheader" scope="col">Ticker</th>
          <th role="columnheader" scope="col">Analysis date</th>
          <th role="columnheader" scope="col">${ratingNoun() === "rating" ? "Rating" : "Verdict"}</th>
          <th role="columnheader" scope="col">Status</th>
          <th role="columnheader" scope="col" class="cell-num">Cost</th>
          <th role="columnheader" scope="col">When</th>
        </tr>
      </thead>
      <tbody role="rowgroup">
        ${runs.map(
          (run) => html`
            <tr role="row" key=${run.id}>
              <td role="cell" class="runs-ticker">
                <a class="run-link mono" href=${href(`/runs/${run.id}`)}>${run.ticker}</a>
                ${run.is_demo && html`<span class="tag">Sample</span>`}
                ${run.pinned && html`<${Icon} name="pin" label="Pinned" />`}
              </td>
              <td role="cell" class="runs-date">
                <span class="mono">${run.trade_date}</span>
                ${run.backdated && html`<span class="tag">Backdated</span>`}
              </td>
              <td role="cell" class="runs-rating"><${Rating} rating=${run.rating} status=${run.status} /></td>
              <td role="cell" class="runs-status"><${RunState} status=${run.status} /></td>
              <td role="cell" class="runs-cost cell-num">${costText(run)}</td>
              <td role="cell" class="runs-when">
                <time datetime=${run.created_at} title=${dateTime(run.created_at)}>${relative(run.created_at)}</time>
              </td>
            </tr>
          `,
        )}
      </tbody>
    </table>
  `;
}
