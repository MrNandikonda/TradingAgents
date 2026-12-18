// Loading, failure and inline-message blocks shared by every screen.
// An error always says what happened and what to do next.
import { Icon } from "../icons.js";
import { cx, html } from "../html.js";

export function Loading({ label = "Loading." }) {
  return html`
    <p class="loading-line" role="status">
      <span class="loading-marks" aria-hidden="true"><i></i><i></i><i></i></span>
      <span>${label}</span>
    </p>
  `;
}

/** A whole-region failure. `error` is an ApiError (or anything with a
 *  message); `onRetry` adds a "Try again" button. */
export function ErrorState({ title = "This did not load", error, onRetry, retryLabel = "Try again", children }) {
  const code = error && error.code && error.code !== "internal_error" ? error.code : null;
  return html`
    <div class="state-block" role="alert">
      <h2 class="state-block-title">${title}</h2>
      <p>${(error && error.message) || "Something went wrong."}</p>
      ${code && html`<p>Code: <code>${code}</code></p>`}
      <div class="callout-actions">
        ${onRetry && html`<button type="button" class="button" onClick=${onRetry}><${Icon} name="refresh" />${retryLabel}</button>`}
        ${children}
      </div>
    </div>
  `;
}

/** An inline message with a marginal rule. tone: "info" (cobalt rule) or
 *  "problem" (ink rule, alert icon). */
export function Callout({ tone = "info", title, children, actions, role, class: className }) {
  return html`
    <div class=${cx("callout", tone === "info" && "is-info", className)} role=${role || null}>
      <${Icon} name=${tone === "info" ? "info" : "alert"} />
      <div class="callout-body">
        ${title && html`<p class="callout-title">${title}</p>`}
        ${children}
        ${actions && html`<div class="callout-actions">${actions}</div>`}
      </div>
    </div>
  `;
}

/** One line of advice under a control. */
export function InlineNote({ icon = "info", children, id, role }) {
  return html`
    <p class="inline-note" id=${id || null} role=${role || null}>
      <${Icon} name=${icon} />
      <span>${children}</span>
    </p>
  `;
}
