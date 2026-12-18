// Screens that are part of the product but not of this build pass, and the
// screen for an address that leads nowhere. They say so plainly and offer the
// way back to work that exists.
import { html } from "../html.js";
import { usePageTitle } from "../page.js";
import { href } from "../router.js";

const SCREENS = {
  scorecard: {
    title: "Track record",
    body: "How past calls turned out against the market, scored by fixed rules over 1, 5, 20 and 60 trading days.",
  },
  watchlists: {
    title: "Watchlists",
    body: "Lists of tickers to analyse together, on a schedule or on demand.",
  },
  settings: {
    title: "Settings",
    body: "Model providers and API keys, run defaults, spending limits and the licence.",
  },
};

export function Pending({ screen }) {
  const info = SCREENS[screen] || { title: "Not built yet", body: "" };
  usePageTitle(info.title);
  return html`
    <div class="page">
      <h1 class="page-title">${info.title}</h1>
      <div class="state-block">
        <p>${info.body}</p>
        <p>This screen is not in this build yet. The server already answers for it at <code>/api/${screen === "scorecard" ? "scorecard" : screen}</code>.</p>
        <div class="callout-actions">
          <a class="button" href=${href("/")}>Go to the Desk</a>
          <a class="button button-quiet" href=${href("/history")}>Open History</a>
        </div>
      </div>
    </div>
  `;
}

export function NotFound() {
  usePageTitle("Not found");
  return html`
    <div class="page">
      <h1 class="page-title">Nothing at this address</h1>
      <div class="state-block">
        <p>The link may be out of date, or the address was mistyped.</p>
        <div class="callout-actions">
          <a class="button" href=${href("/")}>Go to the Desk</a>
        </div>
      </div>
    </div>
  `;
}
