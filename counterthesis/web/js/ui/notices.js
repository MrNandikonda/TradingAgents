// The notice region: short messages that follow an action ("Note saved",
// "This is a read-only demo"). Errors stay until dismissed.
import { Icon } from "../icons.js";
import { cx, html } from "../html.js";
import { app, dismissNotice, useStore } from "../store.js";

export function Notices() {
  const notices = useStore(app, (state) => state.notices);
  return html`
    <div class="notices" role="region" aria-label="Notices">
      ${notices.map(
        (notice) => html`
          <div key=${notice.id} class=${cx("notice", notice.tone !== "error" && "is-info")} role=${notice.tone === "error" ? "alert" : "status"}>
            <${Icon} name=${notice.tone === "error" ? "alert" : "info"} />
            <div>
              <p>${notice.text}</p>
              ${notice.detail && html`<p class="notice-detail">${notice.detail}</p>`}
            </div>
            <button type="button" class="button button-quiet button-small button-icon" onClick=${() => dismissNotice(notice.id)}>
              <${Icon} name="close" label="Dismiss" />
            </button>
          </div>
        `,
      )}
    </div>
  `;
}
