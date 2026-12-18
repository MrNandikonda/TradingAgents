// The head of the Run screen.
//
// While the committee is in session it says what is being analysed and what
// is happening now. Once the memo is filed it carries the verdict: the rating
// as a five-step ruler with a marker, set large next to the ticker, the
// analysis date, the models, the depth, the elapsed time and the cost.
import { ANALYSTS, MEMO_NOTICE, RATING_SCALE } from "../contracts.js";
import { dateTime, depthName, duration, listWords, money, rounds } from "../format.js";
import { Icon } from "../icons.js";
import { cx, html } from "../html.js";
import { companyName, presetsOf, providerLabel } from "../meta.js";
import { noRatingWord, ratingWord, scaleExplanation, scaleName } from "../rating-words.js";
import { href } from "../router.js";
import { stageLine } from "../run-model.js";
import { RunState } from "../ui/marks.js";

const ANALYST_WORD = { market: "Market", social: "Sentiment", news: "News", fundamentals: "Fundamentals" };

function analystsText(params) {
  const chosen = Array.isArray(params.analysts) ? params.analysts : [];
  if (!chosen.length) return "";
  if (ANALYSTS.every((analyst) => chosen.includes(analyst))) return "All four analysts";
  return `${listWords(chosen.map((analyst) => ANALYST_WORD[analyst] || analyst))} only`;
}

function modelsText(model, meta) {
  const params = model.params || {};
  if (model.is_demo || params.demo) return "None: a recorded sample";
  const provider = providerLabel(meta, params.provider);
  const quick = params.quick_model;
  const deep = params.deep_model;
  if (!quick && !deep) return provider || "Not recorded";
  if (quick === deep || !deep) return `${provider}: ${quick}`;
  if (!quick) return `${provider}: ${deep}`;
  return `${provider}: ${quick} (quick), ${deep} (deep)`;
}

function depthText(model, meta) {
  const depth = (model.params || {}).depth;
  if (!depth) return "";
  return `${depthName(depth, presetsOf(meta))}, ${rounds(depth)}`;
}

function Title({ model, meta, kicker }) {
  const company = companyName(meta, model.ticker);
  return html`
    <div class="run-title-block">
      <p class="run-kicker">
        <span class="label">${kicker}</span>
        ${model.is_demo && html`<span class="tag">Sample</span>`}
        ${model.backdated && html`<span class="tag" title="Kept out of the live track record">Backdated</span>`}
        ${model.pinned && html`<span class="tag">Pinned</span>`}
      </p>
      <h1 class="run-title" id="run-title" tabindex="-1">
        <span class="run-ticker mono">${model.ticker}</span>
        ${company && html`<span class="run-company">${company}</span>`}
      </h1>
    </div>
  `;
}

/** The five-step ruler. The marker's position says the rating; so does the
 *  word above it and the label below it. The words are those of this
 *  install's rating vocabulary (js/rating-words.js). */
function Ruler({ rating }) {
  const first = ratingWord(RATING_SCALE[0]);
  const last = ratingWord(RATING_SCALE[RATING_SCALE.length - 1]);
  return html`
    <ol class=${cx("ruler", rating && `is-${rating.toLowerCase()}`)} aria-label=${`The scale, from ${first} to ${last}`}>
      ${RATING_SCALE.map(
        (step, index) => html`
          <li key=${step} class=${cx("ruler-step", step === rating && "is-on", (index === 0 || index === RATING_SCALE.length - 1) && "is-end")} aria-current=${step === rating ? "true" : null}>
            <span class="ruler-tick" aria-hidden="true"></span>
            <span class="ruler-label">${ratingWord(step)}</span>
          </li>
        `,
      )}
    </ol>
  `;
}

export function Verdict({ model }) {
  const word = ratingWord(model.rating);
  const long = ratingWord(model.rating, "long");
  const scale = scaleName();
  return html`
    <div class=${cx("verdict", !word && "is-unrated")}>
      <p class="label" aria-hidden="true">${scale}</p>
      <p class="verdict-word"><span class="visually-hidden">${scale}: </span>${word || noRatingWord("long")}</p>
      ${word && long && long !== word && html`<p class="verdict-long">${long}</p>`}
      <${Ruler} rating=${word ? model.rating : null} />
      ${!word && html`<p class="verdict-note">The Portfolio Manager did not commit to one of the five steps of the scale. The decision below explains why.</p>`}
      <details class="scale-note">
        <summary>What this scale means</summary>
        <p>${scaleExplanation()}</p>
      </details>
    </div>
  `;
}

function Facts({ model, meta }) {
  const stats = model.stats || {};
  const params = model.params || {};
  const cost = money(stats.est_cost_usd);
  const rows = [
    ["Analysis date", html`<span class="mono">${model.trade_date}</span>`],
    ["Models", modelsText(model, meta)],
    ["Depth", depthText(model, meta)],
    ["Analysts", analystsText(params)],
    ["Elapsed", duration(stats.elapsed_s)],
    ["Cost", cost === null ? "Unknown" : html`${cost} <span class="quiet">estimated</span>`],
    ["Filed", model.finished_at ? dateTime(model.finished_at) : ""],
    ["Language", params.output_language && params.output_language !== "English" ? params.output_language : ""],
  ].filter((row) => row[1]);
  return html`
    <dl class="facts">
      ${rows.map(
        ([name, value]) => html`
          <div key=${name}>
            <dt class="label">${name}</dt>
            <dd class="num">${value}</dd>
          </div>
        `,
      )}
    </dl>
  `;
}

/** Head of a filed memo. `chart` and `actions` are slots. */
export function FiledHead({ model, meta, chart, actions }) {
  return html`
    <header class="run-head is-filed">
      <a class="back-link" href=${href("/")}><${Icon} name="arrow-left" />Desk</a>
      <${Title} model=${model} meta=${meta} kicker="Decision memo" />
      <div class="verdict-grid">
        <div class="verdict-side">
          <${Verdict} model=${model} />
          <${Facts} model=${model} meta=${meta} />
        </div>
        ${chart}
      </div>
      <div class="run-foot">
        <p class="memo-notice">
          ${MEMO_NOTICE}${model.is_demo ? " Sample run: the company is fictional and the prices are simulated." : ""}${model.backdated ? " Backdated: kept out of the live track record." : ""}
        </p>
        <div class="run-actions">${actions}</div>
      </div>
    </header>
  `;
}

const KICKER = { queued: "Analysis queued", running: "Analysis in session", completed: "Analysis complete", failed: "Analysis failed", cancelled: "Analysis cancelled" };

/** Head of a run that is in session, or that stopped before a memo. */
export function LiveHead({ model, meta, docket, children, actions }) {
  const params = model.params || {};
  const bits = [depthText(model, meta), analystsText(params), `Models: ${modelsText(model, meta)}`].filter(Boolean);
  return html`
    <header class="run-head is-live">
      <a class="back-link" href=${href("/")}><${Icon} name="arrow-left" />Desk</a>
      <${Title} model=${model} meta=${meta} kicker=${KICKER[model.status] || "Analysis"} />
      <p class="run-sub">
        <span>Analysis date <span class="mono">${model.trade_date}</span></span>
        ${bits.map((bit) => html`<span key=${bit}>${bit}</span>`)}
      </p>
      <div class="run-status">
        <${RunState} status=${model.status} class="run-state" />
        <p class="run-stage">${stageLine(model, docket)}</p>
        <div class="run-actions">${actions}</div>
      </div>
      ${children}
    </header>
  `;
}
