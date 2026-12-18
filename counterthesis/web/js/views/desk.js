// The Desk: start an analysis, and see the most recent calls.
import { api } from "../api/client.js";
import { isAbort } from "../api/errors.js";
import { ANALYSTS, isTerminal } from "../contracts.js";
import { int, plural } from "../format.js";
import { Icon } from "../icons.js";
import { html, useCallback, useEffect, useRef, useState } from "../html.js";
import { demoTickers, loadMeta, needsKey, providerOf, useMeta } from "../meta.js";
import { usePageTitle } from "../page.js";
import { ratingNoun } from "../rating-words.js";
import { href, navigate } from "../router.js";
import { notify, notifyError } from "../store.js";
import { RunsTable } from "../ui/runs-table.js";
import { ErrorState, Loading } from "../ui/states.js";
import { Composer } from "./composer.js";

const RECENT = 8;
const POLL_MS = 4000;

/** The newest calls, refreshed while any of them is still in session. */
function useRecentRuns() {
  const [state, setState] = useState({ phase: "loading", items: [], total: 0, error: null });
  const timer = useRef(null);
  const alive = useRef(true);

  const load = useCallback(async () => {
    clearTimeout(timer.current);
    try {
      const page = await api.listRuns({ limit: RECENT });
      if (!alive.current) return;
      setState({ phase: "ready", items: page.items || [], total: page.total || 0, error: null });
      if ((page.items || []).some((run) => !isTerminal(run.status))) timer.current = setTimeout(load, POLL_MS);
    } catch (err) {
      if (!alive.current || isAbort(err)) return;
      // A failed refresh keeps the list that is already on screen.
      setState((prev) => (prev.phase === "ready" ? prev : { phase: "error", items: [], total: 0, error: err }));
    }
  }, []);

  useEffect(() => {
    alive.current = true;
    load();
    return () => {
      alive.current = false;
      clearTimeout(timer.current);
    };
  }, [load]);

  const retry = () => {
    setState({ phase: "loading", items: [], total: 0, error: null });
    load();
  };
  return { state, reload: load, retry };
}

function FirstRun({ meta, onSample, busy }) {
  const sample = demoTickers(meta)[0];
  if (api.readOnly) {
    return html`
      <section class="first-run" aria-labelledby="first-run-title">
        <div class="region-head">
          <h2 class="region-title" id="first-run-title">Watch the committee work</h2>
        </div>
        <p class="first-run-lead">
          This demo replays recorded analyses of fictional companies. Starting an analysis of a real ticker needs the installed app and your own model key.
        </p>
        ${sample &&
        html`
          <div>
            <button type="button" class="button button-primary" onClick=${onSample} disabled=${busy} aria-busy=${busy ? "true" : null}>
              <${Icon} name="play" />
              Watch a sample analysis
            </button>
          </div>
        `}
      </section>
    `;
  }
  return html`
    <section class="first-run" aria-labelledby="first-run-title">
      <div class="region-head">
        <h2 class="region-title" id="first-run-title">Before the first run</h2>
      </div>
      <p class="first-run-lead">No model key is set up yet. There are two ways to begin.</p>
      <ol class="first-run-choices">
        ${sample &&
        html`
          <li class="first-run-choice">
            <h3 class="first-run-choice-title">Watch a sample analysis now</h3>
            <p>A recorded committee session about ${sample.name}. It needs no key, makes no model calls and costs nothing.</p>
            <button type="button" class="button button-primary" onClick=${onSample} disabled=${busy} aria-busy=${busy ? "true" : null}>
              <${Icon} name="play" />
              Watch a sample analysis
            </button>
          </li>
        `}
        <li class="first-run-choice">
          <h3 class="first-run-choice-title">Add an API key</h3>
          <p>Real analyses run on your own key from a model provider. The key is stored encrypted on this machine and is sent only to that provider.</p>
          <a class="button" href=${href("/settings")}>
            <${Icon} name="key" />
            Add a key in Settings
          </a>
        </li>
      </ol>
    </section>
  `;
}

export function Desk({ route }) {
  usePageTitle("Desk");
  const meta = useMeta();
  const [settings, setSettings] = useState({ phase: "loading", data: null, error: null });
  const [prefill, setPrefill] = useState(() => (route.query.ticker ? { ticker: String(route.query.ticker).toUpperCase().slice(0, 20) } : null));
  const [sampleBusy, setSampleBusy] = useState(false);
  const [seedBusy, setSeedBusy] = useState(false);
  const recent = useRecentRuns();
  const samples = demoTickers(meta);

  const loadSettings = useCallback(async () => {
    setSettings({ phase: "loading", data: null, error: null });
    try {
      setSettings({ phase: "ready", data: await api.getSettings(), error: null });
    } catch (err) {
      setSettings({ phase: "error", data: null, error: err });
    }
  }, []);

  useEffect(() => {
    loadSettings();
    // Key status may have changed in Settings since the app opened.
    loadMeta();
  }, [loadSettings]);

  // "Analyse again": copy the earlier run's ticker and settings into the form.
  useEffect(() => {
    const from = route.query.from;
    if (!from) return undefined;
    let alive = true;
    api
      .getRun(from)
      .then((run) => {
        if (!alive) return;
        const params = run.params || {};
        setPrefill({
          ticker: run.ticker,
          ...(Array.isArray(params.analysts) && params.analysts.length ? { analysts: params.analysts } : {}),
          ...(params.depth ? { depth: Number(params.depth) } : {}),
          ...(params.provider && !params.demo
            ? { provider: params.provider, quick_model: params.quick_model || "", deep_model: params.deep_model || "", backend_url: params.backend_url || "" }
            : {}),
          ...(params.output_language ? { output_language: params.output_language } : {}),
        });
      })
      .catch(() => {
        /* The form simply starts from the saved defaults. */
      });
    return () => {
      alive = false;
    };
  }, [route.query.from]);

  const opened = (run) => {
    if (api.readOnly) {
      notify("This demo replays a recorded analysis, so its depth, analysts and models are the recording's.");
    }
    navigate(`/runs/${run.id}`);
  };

  const watchSample = async () => {
    if (!samples.length || sampleBusy) return;
    setSampleBusy(true);
    try {
      // The whole committee, sentiment included: a sample reads no outside data.
      navigate(`/runs/${(await api.createRun({ ticker: samples[0].ticker, analysts: [...ANALYSTS] })).id}`);
    } catch (err) {
      notifyError(err, "The sample analysis did not start. Try again.");
    } finally {
      setSampleBusy(false);
    }
  };

  const seed = async () => {
    if (seedBusy) return;
    setSeedBusy(true);
    try {
      const result = (await api.seedDemo()) || {};
      const added = Number(result.seeded) || 0;
      notify(added > 0 ? `Sample workspace loaded: ${plural(added, "sample run", "sample runs")} added.` : "The sample workspace is already loaded.");
      recent.reload();
    } catch (err) {
      notifyError(err, "The sample workspace did not load. Try again.");
    } finally {
      setSeedBusy(false);
    }
  };

  const seedButton =
    samples.length > 0 &&
    html`
      <button type="button" class="button button-small" onClick=${seed} disabled=${seedBusy} aria-busy=${seedBusy ? "true" : null}>
        ${seedBusy ? "Loading" : "Load the sample workspace"}
      </button>
    `;

  // The first-run state: no key anywhere, and the saved default provider is
  // not one that runs without a key (a local model server needs none).
  const savedProvider = providerOf(meta, settings.data && settings.data.defaults && settings.data.defaults.provider);
  const keyless = Boolean(savedProvider && savedProvider.needs_key === false);
  const firstRun = api.readOnly || (settings.phase !== "loading" && needsKey(meta) && !keyless);

  const list = recent.state;
  return html`
    <div class="page desk">
      <h1 class="visually-hidden">Desk</h1>

      <div class="desk-compose">
        ${firstRun && html`<${FirstRun} meta=${meta} onSample=${watchSample} busy=${sampleBusy} />`}
        <section aria-labelledby="compose-title">
          <div class="region-head">
            <h2 class="region-title" id="compose-title">New analysis</h2>
            <p class="region-note">One ticker, one date, one memo.</p>
          </div>
          ${settings.phase === "loading" && html`<div class="region-body"><${Loading} label="Loading your run defaults." /></div>`}
          ${settings.phase === "error" && html`<${ErrorState} title="The run defaults did not load" error=${settings.error} onRetry=${loadSettings} />`}
          ${settings.phase === "ready" && html`<${Composer} meta=${meta} settings=${settings.data} prefill=${prefill} onStarted=${opened} />`}
        </section>
      </div>

      <section class="desk-recent" aria-labelledby="recent-title">
        <div class="region-head">
          <h2 class="region-title" id="recent-title">Recent calls</h2>
          ${list.phase === "ready" && list.total > 0 && html`<p class="region-note num">${int(Math.min(list.items.length, list.total))} of ${int(list.total)}</p>`}
        </div>
        ${list.phase === "loading" && html`<div class="region-body"><${Loading} label="Loading recent calls." /></div>`}
        ${list.phase === "error" && html`<${ErrorState} title="Recent calls did not load" error=${list.error} onRetry=${recent.retry} />`}
        ${list.phase === "ready" &&
        (list.items.length === 0
          ? html`
              <div class="state-block">
                <p>No calls yet. A call is the ${ratingNoun()} the committee files at the end of an analysis; each one is kept here with its memo.</p>
                ${samples.length > 0 && html`<p>To look around first, load the sample workspace: finished sample runs about fictional companies, each marked Sample.</p>`}
                ${seedButton}
              </div>
            `
          : html`
              <${RunsTable} runs=${list.items} caption="Recent calls" />
              <div class="list-foot">
                <a href=${href("/history")}>All calls</a>
                ${seedButton}
              </div>
            `)}
      </section>
    </div>
  `;
}
