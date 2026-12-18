// History: every call on file, newest first (pinned calls lead). A plain list
// for now; search and filters belong to a later pass.
import { api } from "../api/client.js";
import { isAbort } from "../api/errors.js";
import { int } from "../format.js";
import { html, useCallback, useEffect, useState } from "../html.js";
import { usePageTitle } from "../page.js";
import { href } from "../router.js";
import { RunsTable } from "../ui/runs-table.js";
import { ErrorState, Loading } from "../ui/states.js";

const PAGE = 50;

export function History() {
  usePageTitle("History");
  const [state, setState] = useState({ phase: "loading", items: [], total: 0, error: null, more: false });

  const load = useCallback(async (offset, signal) => {
    try {
      const page = await api.listRuns({ limit: PAGE, offset }, { signal });
      setState((prev) => {
        const items = offset === 0 ? page.items : [...prev.items, ...page.items];
        return { phase: "ready", items, total: page.total, error: null, more: false };
      });
    } catch (err) {
      if (isAbort(err)) return;
      setState((prev) => (offset === 0 ? { ...prev, phase: "error", error: err } : { ...prev, more: false, error: err }));
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    load(0, controller.signal);
    return () => controller.abort();
  }, [load]);

  const retry = () => {
    setState((prev) => ({ ...prev, phase: "loading", error: null }));
    load(0);
  };
  const loadMore = () => {
    setState((prev) => ({ ...prev, more: true, error: null }));
    load(state.items.length);
  };

  return html`
    <div class="page">
      <h1 class="page-title">History</h1>
      <div class="history">
        ${state.phase === "loading" && html`<${Loading} label="Loading the calls on file." />`}
        ${state.phase === "error" && html`<${ErrorState} title="The history did not load" error=${state.error} onRetry=${retry} />`}
        ${state.phase === "ready" &&
        (state.items.length === 0
          ? html`
              <div class="state-block">
                <p>No calls on file yet. Start an analysis on the Desk and it will be kept here.</p>
                <a class="button" href=${href("/")}>Go to the Desk</a>
              </div>
            `
          : html`
              <${RunsTable} runs=${state.items} caption="All calls" />
              <div class="list-foot">
                <p class="quiet num">Showing ${int(state.items.length)} of ${int(state.total)}.</p>
                ${state.items.length < state.total &&
                html`<button type="button" class="button button-small" onClick=${loadMore} disabled=${state.more}>${state.more ? "Loading" : "Show more"}</button>`}
                ${state.error && html`<p role="alert">${state.error.message}</p>`}
              </div>
            `)}
      </div>
    </div>
  `;
}
