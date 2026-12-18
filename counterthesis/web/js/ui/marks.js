// The small marks that carry state: docket marks, run states and ratings.
// None of them relies on colour alone: every mark has its own shape and sits
// next to (or carries, for screen readers) its word.
import { RATING_SCALE } from "../contracts.js";
import { AGENT_STATUS_LABEL, STATUS_LABEL } from "../format.js";
import { cx, html } from "../html.js";
import { noRatingWord, ratingNoun, ratingWord } from "../rating-words.js";

const RUN_MARK = { queued: "pending", running: "in_progress", completed: "completed", failed: "failed", cancelled: "cancelled" };

/** A 12 px state mark: hollow (pending), ringed (in session), solid (filed),
 *  crossed (failed) or struck through (cancelled). */
export function Mark({ status = "pending", label, class: className }) {
  return html`
    <svg class=${cx("mark", `is-${status}`, className)} viewBox="0 0 12 12" role=${label ? "img" : null} aria-label=${label || null} aria-hidden=${label ? null : "true"} focusable="false">
      <rect class="mark-box" x="0.75" y="0.75" width="10.5" height="10.5" />
      <rect class="mark-core" x="3.75" y="3.75" width="4.5" height="4.5" />
      ${status === "failed" && html`<path class="mark-cross" d="M3.5 3.5l5 5M8.5 3.5l-5 5" />`}
      ${status === "cancelled" && html`<path class="mark-cross" d="M3 6h6" />`}
    </svg>
  `;
}

/** An agent's docket mark with its state as the accessible name. */
export function AgentMark({ status }) {
  return html`<${Mark} status=${status} label=${AGENT_STATUS_LABEL[status] || status} />`;
}

/** A run's state: mark and word. */
export function RunState({ status, class: className }) {
  return html`
    <span class=${cx("state", className)}>
      <${Mark} status=${RUN_MARK[status] || "pending"} />
      <span>${STATUS_LABEL[status] || status}</span>
    </span>
  `;
}

/** A rating as its word (in the vocabulary of this install: js/rating-words.js)
 *  with the five-step ruler in miniature beside it. `rating` null on a
 *  completed run reads "No verdict" or "No rating"; on any other run there
 *  is nothing to say yet. */
export function Rating({ rating, status = "completed", long = false, class: className }) {
  const word = ratingWord(rating);
  if (!word) {
    if (status !== "completed") return html`<span class="quiet" aria-label=${`No ${ratingNoun()} yet`}>\u2013</span>`;
    return html`
      <span class=${cx("rating", "rating-none", className)}>
        <span class="rating-ruler" aria-hidden="true">${RATING_SCALE.map(() => html`<i></i>`)}</span>
        <span class="rating-word">${noRatingWord(long ? "long" : "short")}</span>
      </span>
    `;
  }
  return html`
    <span class=${cx("rating", `is-${rating.toLowerCase()}`, className)}>
      <span class="rating-ruler" aria-hidden="true">${RATING_SCALE.map((step) => html`<i class=${step === rating ? "is-on" : null}></i>`)}</span>
      <span class="rating-word">${word}</span>
    </span>
  `;
}
