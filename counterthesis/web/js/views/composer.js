// The composer: one ticker, one date, and how hard the committee should look.
// Validation errors (the client's and the server's) are shown at the field
// they belong to; the server stays the authority (POST /api/runs).
import { api } from "../api/client.js";
import { isAbort } from "../api/errors.js";
import { ANALYSTS, ANALYST_AGENT, MIN_TRADE_DATE, TICKER_HELP, TICKER_PATTERN, isDemoTicker, normalizeTicker } from "../contracts.js";
import { isBackdated, isISODate, money, moneyRange, rounds, runToday, utcISODate } from "../format.js";
import { Icon } from "../icons.js";
import { cx, html, useEffect, useMemo, useRef, useState } from "../html.js";
import { companyName, demoTickers, presetsOf, providerOf, providersOf } from "../meta.js";
import { href } from "../router.js";
import { Field, FieldGroup, Segmented, Select, Toggle } from "../ui/fields.js";
import { Callout, InlineNote } from "../ui/states.js";

// The output languages the engine's own terminal app offers.
const LANGUAGES = ["English", "Chinese", "Japanese", "Korean", "Hindi", "Spanish", "Portuguese", "French", "German", "Arabic", "Russian"];
const OTHER = "__other__";
const ANALYST_LABEL = { market: "Market", social: "Sentiment", news: "News", fundamentals: "Fundamentals" };

function titleCase(word) {
  return word.charAt(0).toUpperCase() + word.slice(1);
}

function firstModel(provider, tier) {
  const models = (provider && provider[`${tier}_models`]) || [];
  return models.length ? models[0].id : "";
}

/** The form's starting values: saved defaults, then anything prefilled. */
export function initialForm(meta, defaults, prefill) {
  const saved = defaults || {};
  const providers = providersOf(meta);
  const provider = providerOf(meta, saved.provider) || providers[0] || null;
  const usesSaved = Boolean(provider && provider.id === saved.provider);
  const analysts = Array.isArray(saved.analysts) && saved.analysts.length ? saved.analysts.filter((a) => ANALYSTS.includes(a)) : [...ANALYSTS];
  return {
    ticker: "",
    trade_date: runToday(),
    depth: Number(saved.depth) || 1,
    analysts: analysts.length ? analysts : [...ANALYSTS],
    provider: provider ? provider.id : "",
    quick_model: (usesSaved && saved.quick_model) || firstModel(provider, "quick"),
    deep_model: (usesSaved && saved.deep_model) || firstModel(provider, "deep"),
    output_language: saved.output_language || "English",
    ...(prefill || {}),
  };
}

function requestBody(form) {
  const body = {
    ticker: normalizeTicker(form.ticker),
    trade_date: form.trade_date,
    analysts: ANALYSTS.filter((analyst) => form.analysts.includes(analyst)),
    depth: Number(form.depth),
    output_language: String(form.output_language || "").trim(),
  };
  if (form.provider) body.provider = form.provider;
  if (String(form.quick_model || "").trim()) body.quick_model = form.quick_model.trim();
  if (String(form.deep_model || "").trim()) body.deep_model = form.deep_model.trim();
  if (!body.output_language) delete body.output_language;
  return body;
}

function checkTicker(value) {
  const ticker = normalizeTicker(value);
  if (!ticker) return "Enter a ticker symbol.";
  if (!TICKER_PATTERN.test(ticker)) return TICKER_HELP;
  return "";
}

function checkDate(value) {
  if (!value) return "Choose the analysis date.";
  if (!isISODate(value)) return "Use the date format YYYY-MM-DD.";
  if (value > utcISODate()) return "The analysis date cannot be in the future.";
  if (value < MIN_TRADE_DATE) return `The analysis date must be on or after ${MIN_TRADE_DATE}.`;
  return "";
}

function validate(form, meta) {
  const errors = {};
  const ticker = checkTicker(form.ticker);
  if (ticker) errors.ticker = ticker;
  const date = checkDate(form.trade_date);
  if (date) errors.trade_date = date;
  if (!form.analysts.length) errors.analysts = "Choose at least one analyst.";
  if (!isDemoTicker(form.ticker) && providersOf(meta).length) {
    const provider = providerOf(meta, form.provider);
    const name = provider ? provider.label : "this provider";
    if (!String(form.quick_model || "").trim()) errors.quick_model = `Choose a quick model for ${name}.`;
    if (!String(form.deep_model || "").trim()) errors.deep_model = `Choose a deep model for ${name}.`;
  }
  return errors;
}

// ---------------------------------------------------------------------------
// Cost estimate
// ---------------------------------------------------------------------------

function useEstimate(body, ready) {
  const [state, setState] = useState({ phase: "idle", data: null, error: null });
  const key = ready ? JSON.stringify(body) : "";
  useEffect(() => {
    if (!key) {
      setState({ phase: "idle", data: null, error: null });
      return undefined;
    }
    let alive = true;
    const controller = new AbortController();
    setState((prev) => ({ ...prev, phase: "loading" }));
    const timer = setTimeout(async () => {
      try {
        const data = await api.estimateRun(JSON.parse(key), { signal: controller.signal });
        if (alive) setState({ phase: "ready", data, error: null });
      } catch (err) {
        if (alive && !isAbort(err)) setState({ phase: "error", data: null, error: err });
      }
    }, 450);
    return () => {
      alive = false;
      clearTimeout(timer);
      controller.abort();
    };
  }, [key]);
  return state;
}

function estimateText(state, demo) {
  if (state.phase === "idle") return { main: "The estimate appears once the ticker and date are filled in.", detail: "" };
  if (state.phase === "error") {
    const err = state.error || {};
    if (err.code === "read_only_demo") return { main: "No estimate in this demo.", detail: "Cost estimates come from the installed app." };
    if (err.status === 400) return { main: "No estimate yet.", detail: "It appears once the form is complete." };
    return { main: "The estimate is not available right now.", detail: err.message || "" };
  }
  const data = state.data;
  if (!data) return { main: "Estimating the cost.", detail: "" };
  if (data.priced === false) {
    return { main: "Cost unknown.", detail: "No price is on file for this model pair, so the cost cannot be estimated. You can add prices in Settings." };
  }
  const range = moneyRange(data.est_cost_usd_low, data.est_cost_usd_high);
  if (range === null) return { main: "Cost unknown.", detail: "" };
  if (demo && Number(data.est_cost_usd_high) === 0) {
    return { main: "No cost.", detail: "A sample run replays a recorded analysis: no model calls are made." };
  }
  const basis = data.basis ? `Based on ${data.basis}.` : "";
  return { main: `About ${range}`, detail: `${basis} A rough guide, not a quote.`.trim() };
}

// ---------------------------------------------------------------------------
// Model picker: the provider's list, and a free-text id where allowed
// ---------------------------------------------------------------------------

function ModelField({ label, hint, tier, provider, value, onChange, error, inputRef }) {
  const listed = (provider && provider[`${tier}_models`]) || [];
  const allowsOther = !provider || provider.custom_models !== false || listed.length === 0;
  const isListed = listed.some((model) => model.id === value);
  const [typing, setTyping] = useState(!isListed && Boolean(value));
  const freeText = listed.length === 0 || typing || (!isListed && Boolean(value));

  useEffect(() => {
    // A provider change resets the choice to something from its own list.
    if (isListed) setTyping(false);
  }, [provider && provider.id, isListed]);

  if (listed.length === 0) {
    return html`
      <${Field} label=${label} hint=${hint} error=${error}>
        ${(attrs) => html`
          <input class="input mono" type="text" spellcheck="false" autocomplete="off" autocapitalize="off" maxlength="200" value=${value} ref=${inputRef} onInput=${(event) => onChange(event.target.value)} ...${attrs} />
        `}
      <//>
    `;
  }

  const options = listed.map((model) => ({ value: model.id, label: model.label && model.label !== model.id ? `${model.label} (${model.id})` : model.id }));
  if (allowsOther) options.push({ value: OTHER, label: "Other model id\u2026" });
  const choose = (next) => {
    if (next === OTHER) {
      setTyping(true);
      onChange("");
    } else {
      setTyping(false);
      onChange(next);
    }
  };

  return html`
    <${Field} label=${label} hint=${hint} error=${error}>
      ${(attrs) => html`
        <div class="model-pick">
          <${Select} value=${freeText ? OTHER : value} onChange=${choose} options=${options} selectRef=${freeText ? null : inputRef} ...${freeText ? { "aria-label": `${label}: list` } : attrs} />
          ${freeText &&
          html`
            <input
              class="input mono"
              type="text"
              spellcheck="false"
              autocomplete="off"
              autocapitalize="off"
              maxlength="200"
              placeholder="Model id, exactly as the provider writes it"
              value=${value}
              ref=${inputRef}
              onInput=${(event) => onChange(event.target.value)}
              ...${attrs}
            />
          `}
        </div>
      `}
    <//>
  `;
}

// ---------------------------------------------------------------------------
// The form
// ---------------------------------------------------------------------------

const FOCUS_ORDER = ["ticker", "trade_date", "depth", "analysts", "provider", "quick_model", "deep_model", "output_language"];

export function Composer({ meta, settings, prefill, onStarted }) {
  const defaults = (settings && settings.defaults) || {};
  const [form, setForm] = useState(() => initialForm(meta, defaults, prefill));
  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [languageOther, setLanguageOther] = useState(() => !LANGUAGES.includes(form.output_language));
  const refs = {
    ticker: useRef(null),
    trade_date: useRef(null),
    depth: useRef(null),
    analysts: useRef(null),
    provider: useRef(null),
    quick_model: useRef(null),
    deep_model: useRef(null),
    output_language: useRef(null),
  };

  useEffect(() => {
    if (!prefill) return;
    setForm((prev) => ({ ...prev, ...prefill }));
    if (prefill.output_language) setLanguageOther(!LANGUAGES.includes(prefill.output_language));
  }, [prefill]);

  const set = (field, value) => {
    setForm((prev) => ({ ...prev, [field]: value }));
    setErrors((prev) => (prev[field] ? { ...prev, [field]: "" } : prev));
    setFormError(null);
  };

  const focusField = (field) => {
    const node = refs[field] && refs[field].current;
    if (!node) return;
    const target = node.matches && node.matches("input, select, textarea, button") ? node : node.querySelector("input, select, textarea, button") || node;
    target.focus();
  };

  const providers = providersOf(meta);
  const provider = providerOf(meta, form.provider);
  const presets = presetsOf(meta);
  const samples = demoTickers(meta);
  const ticker = normalizeTicker(form.ticker);
  const demo = isDemoTicker(ticker);
  const sampleName = companyName(meta, ticker);
  const backdated = isBackdated(form.trade_date);
  const today = runToday();

  const depthOptions = useMemo(() => {
    const options = Object.entries(presets)
      .sort((a, b) => a[1] - b[1])
      .map(([name, value]) => ({ value: String(value), label: titleCase(name), detail: rounds(value) }));
    if (!options.some((option) => option.value === String(form.depth))) {
      options.push({ value: String(form.depth), label: "Custom", detail: rounds(form.depth) });
    }
    return options;
  }, [presets, form.depth]);

  const body = requestBody(form);
  const estimate = useEstimate(body, !checkTicker(form.ticker) && !checkDate(form.trade_date) && form.analysts.length > 0);
  const estimateWords = estimateText(estimate, demo);
  const budget = settings && settings.budget ? money(settings.budget.max_cost_per_run_usd) : null;

  const changeProvider = (id) => {
    const next = providerOf(meta, id);
    const usesSaved = id === defaults.provider;
    setForm((prev) => ({
      ...prev,
      provider: id,
      quick_model: (usesSaved && defaults.quick_model) || firstModel(next, "quick"),
      deep_model: (usesSaved && defaults.deep_model) || firstModel(next, "deep"),
    }));
    setErrors((prev) => ({ ...prev, provider: "", quick_model: "", deep_model: "" }));
    setFormError(null);
  };

  const toggleAnalyst = (analyst, on) => {
    const next = on ? [...form.analysts, analyst] : form.analysts.filter((item) => item !== analyst);
    set("analysts", ANALYSTS.filter((item) => next.includes(item)));
  };

  const submit = async (event) => {
    event.preventDefault();
    if (busy) return;
    const found = validate(form, meta);
    if (Object.keys(found).length) {
      setErrors(found);
      focusField(FOCUS_ORDER.find((field) => found[field]));
      return;
    }
    setBusy(true);
    setErrors({});
    setFormError(null);
    try {
      const run = await api.createRun(body);
      onStarted(run);
    } catch (err) {
      if (err.field && refs[err.field]) {
        setErrors({ [err.field]: err.message });
        // Wait for the error to be drawn, so it is read out with the field.
        setTimeout(() => focusField(err.field), 0);
      } else {
        setFormError(err);
      }
    } finally {
      setBusy(false);
    }
  };

  const keyMissing = !demo && provider && provider.needs_key && !provider.key_configured;
  const providerHint = keyMissing
    ? html`<span>No API key for ${provider.label} yet. <a href=${href("/settings")}>Add one in Settings</a>${samples.length ? ", or use a sample ticker." : "."}</span>`
    : null;
  const providerError = errors.provider ? html`${errors.provider}${" "}<a href=${href("/settings")}>Open Settings</a>` : "";

  return html`
    <form class="composer" onSubmit=${submit} novalidate aria-label="New analysis">
      <div class="composer-pair">
        <${Field}
          label="Ticker"
          error=${errors.ticker}
          hint=${sampleName ? `${sampleName}. A sample run: recorded, no key, no cost.` : "For example AAPL, 7203.T or BTC-USD."}
        >
          ${(attrs) => html`
            <input
              class="input mono ticker-input"
              type="text"
              name="ticker"
              inputmode="text"
              autocomplete="off"
              autocapitalize="characters"
              spellcheck="false"
              maxlength="20"
              required
              value=${form.ticker}
              ref=${refs.ticker}
              onInput=${(event) => set("ticker", event.target.value)}
              ...${attrs}
            />
          `}
        <//>
        <${Field}
          label="Analysis date"
          error=${errors.trade_date}
          hint=${backdated ? html`<span class="hint-warning"><${Icon} name="alert" /><span>Backdated runs are kept out of the live track record.</span></span>` : "The committee reads data up to this date."}
        >
          ${(attrs) => html`
            <input
              class="input mono"
              type="date"
              name="trade_date"
              min=${MIN_TRADE_DATE}
              max=${today}
              required
              value=${form.trade_date}
              ref=${refs.trade_date}
              onInput=${(event) => set("trade_date", event.target.value)}
              ...${attrs}
            />
          `}
        <//>
      </div>

      ${samples.length > 0 &&
      html`
        <div class="samples">
          <span class="label" id="samples-label">Sample tickers</span>
          <ul class="samples-list" aria-labelledby="samples-label">
            ${samples.map(
              (sample) => html`
                <li key=${sample.ticker}>
                  <button
                    type="button"
                    class=${cx("chip", "mono", ticker === sample.ticker && "is-on")}
                    aria-pressed=${ticker === sample.ticker ? "true" : "false"}
                    title=${sample.name}
                    onClick=${() => set("ticker", sample.ticker)}
                  >
                    ${sample.ticker}
                  </button>
                </li>
              `,
            )}
          </ul>
        </div>
      `}

      <${FieldGroup} legend="Depth" error=${errors.depth} hint="Rounds of debate between the bull and the bear, and among the risk analysts." groupRef=${refs.depth}>
        <${Segmented} name="depth" class="depth-choice" value=${String(form.depth)} onChange=${(value) => set("depth", Number(value))} options=${depthOptions} />
      <//>

      <${FieldGroup} legend="Analysts" error=${errors.analysts} hint="The four work at the same time. Fewer analysts means a shorter, cheaper run." groupRef=${refs.analysts}>
        <div class="toggle-row">
          ${ANALYSTS.map(
            (analyst) => html`
              <${Toggle} key=${analyst} label=${ANALYST_LABEL[analyst] || ANALYST_AGENT[analyst]} checked=${form.analysts.includes(analyst)} onChange=${(on) => toggleAnalyst(analyst, on)} />
            `,
          )}
        </div>
      <//>

      <div class=${cx("composer-models", demo && "is-idle")}>
        ${demo && html`<${InlineNote}>A sample run uses no model, so the choices below do not apply to it.<//>`}
        ${providers.length === 0
          ? html`<${InlineNote} icon="alert">No model providers are listed: the engine did not load on the server. Sample tickers still work.<//>`
          : html`
              <${Field} label="Model provider" error=${providerError} hint=${providerHint}>
                ${(attrs) => html`
                  <${Select} name="provider" value=${form.provider} onChange=${changeProvider} options=${providers.map((item) => ({ value: item.id, label: item.label }))} selectRef=${refs.provider} ...${attrs} />
                `}
              <//>
              <div class="composer-pair">
                <${ModelField}
                  label="Quick model"
                  hint="Analysts, researchers, trader and risk desk."
                  tier="quick"
                  provider=${provider}
                  value=${form.quick_model}
                  onChange=${(value) => set("quick_model", value)}
                  error=${errors.quick_model}
                  inputRef=${refs.quick_model}
                />
                <${ModelField}
                  label="Deep model"
                  hint="Research Manager and Portfolio Manager."
                  tier="deep"
                  provider=${provider}
                  value=${form.deep_model}
                  onChange=${(value) => set("deep_model", value)}
                  error=${errors.deep_model}
                  inputRef=${refs.deep_model}
                />
              </div>
            `}
      </div>

      <${Field} label="Memo language" error=${errors.output_language} class="language-field">
        ${(attrs) => html`
          <div class="model-pick">
            <${Select}
              name="output_language"
              value=${languageOther ? OTHER : form.output_language}
              onChange=${(value) => {
                if (value === OTHER) {
                  setLanguageOther(true);
                  set("output_language", "");
                } else {
                  setLanguageOther(false);
                  set("output_language", value);
                }
              }}
              options=${[...LANGUAGES.map((language) => ({ value: language, label: language })), { value: OTHER, label: "Other\u2026" }]}
              selectRef=${languageOther ? null : refs.output_language}
              ...${languageOther ? { "aria-label": "Memo language: list" } : attrs}
            />
            ${languageOther &&
            html`
              <input class="input" type="text" maxlength="60" placeholder="Language name, in English" value=${form.output_language} ref=${refs.output_language} onInput=${(event) => set("output_language", event.target.value)} ...${attrs} />
            `}
          </div>
        `}
      <//>

      <div class="composer-foot">
        <div class="estimate" aria-live="polite" aria-atomic="true">
          <p class="label">Estimated cost</p>
          <p class=${cx("estimate-main", "num", estimate.phase === "loading" && "is-loading")}>${estimateWords.main}</p>
          ${estimateWords.detail && html`<p class="field-hint">${estimateWords.detail}</p>`}
          ${budget && !demo && html`<p class="field-hint num">Spending limit per run: ${budget}.</p>`}
        </div>
        ${formError &&
        html`
          <${Callout} tone="problem" role="alert" title="The analysis did not start">
            <p>${formError.message}</p>
          <//>
        `}
        <button type="submit" class="button button-primary composer-submit" disabled=${busy} aria-busy=${busy ? "true" : null}>
          ${busy ? "Starting" : "Start analysis"}
          ${!busy && html`<${Icon} name="arrow-right" />`}
        </button>
      </div>
    </form>
  `;
}
