// Reading GET /api/meta: the app-wide facts the server publishes (teams,
// sections, providers, licence, sample tickers) with the client's own
// contract constants as the fallback.
import { api } from "./api/client.js";
import { DEPTH_PRESETS, DISCLAIMER_FOOTER, DISCLAIMER_SHORT, SECTIONS, TEAMS } from "./contracts.js";
import { plural } from "./format.js";
import { setRatingDisplay } from "./rating-words.js";
import { app, useStore } from "./store.js";

let pending = null;

/** Load (or reload) /api/meta into the app store. Never throws: a failure
 *  becomes the boot error, or is ignored when meta is already on screen. */
export function loadMeta() {
  if (!pending) {
    pending = (async () => {
      try {
        const meta = await api.getMeta();
        // Before any screen draws: how ratings are worded in this install.
        setRatingDisplay(meta && meta.display);
        app.set({ boot: "ready", bootError: null, meta });
        return meta;
      } catch (err) {
        if (!app.get().meta) app.set({ boot: "error", bootError: err });
        return null;
      } finally {
        pending = null;
      }
    })();
  }
  return pending;
}

export function useMeta() {
  return useStore(app, (state) => state.meta);
}

export const teamsOf = (meta) => (meta && Array.isArray(meta.teams) && meta.teams.length ? meta.teams : TEAMS);
export const sectionsOf = (meta) => (meta && Array.isArray(meta.sections) && meta.sections.length ? meta.sections : SECTIONS);
export const presetsOf = (meta) => (meta && meta.depth_presets && Object.keys(meta.depth_presets).length ? meta.depth_presets : DEPTH_PRESETS);
export const providersOf = (meta) => (meta && Array.isArray(meta.providers) ? meta.providers : []);
export const disclaimerOf = (meta) => (meta && meta.notices && meta.notices.disclaimer) || (meta && meta.disclaimer) || DISCLAIMER_SHORT;

/** The notices of GET /api/meta: the compact footer line, the full
 *  disclaimer behind it, and the two statements shown with it. */
export function noticesOf(meta) {
  const notices = (meta && meta.notices) || {};
  return {
    version: notices.version || "",
    footer: notices.footer || DISCLAIMER_FOOTER,
    disclaimer: disclaimerOf(meta),
    notAffiliated: notices.not_affiliated || "",
    noTelemetry: notices.no_telemetry || "",
  };
}

/** The first-run acknowledgement: { required, version, points }. An install
 *  accepts the notices once, before its first real analysis. */
export function acknowledgementOf(meta) {
  const notices = (meta && meta.notices) || {};
  const state = notices.acknowledgement || {};
  return {
    required: state.required === true,
    version: notices.version || "",
    points: Array.isArray(state.points) ? state.points.filter((point) => typeof point === "string" && point.trim()) : [],
  };
}

/** Ticker endings this install refuses (futures and the like). */
export function blockedSuffixes(meta) {
  const list = meta && meta.symbols && meta.symbols.blocked_suffixes;
  return Array.isArray(list) ? list.filter((item) => typeof item === "string" && item) : [];
}

export function demoTickers(meta) {
  const demo = (meta && meta.demo) || {};
  return demo.available === false ? [] : Array.isArray(demo.tickers) ? demo.tickers : [];
}

/** The invented company behind a sample ticker, or "". */
export function companyName(meta, ticker) {
  const found = demoTickers(meta).find((item) => item.ticker === ticker);
  return found ? found.name : "";
}

export function providerOf(meta, id) {
  return providersOf(meta).find((provider) => provider.id === id) || null;
}

export function providerLabel(meta, id) {
  const provider = providerOf(meta, id);
  return provider ? provider.label : id || "";
}

export function hasFeature(meta, feature) {
  return Boolean(meta && meta.license && meta.license.features && meta.license.features[feature]);
}

/** True when no model provider can run yet: nothing has a key and no
 *  provider works without one. */
export function needsKey(meta) {
  const providers = providersOf(meta);
  if (!providers.length) return true;
  return !providers.some((provider) => provider.key_configured);
}

/** The licence pill: a short name and, where it matters, a detail. */
export function licenceSummary(licence) {
  const lic = licence || {};
  const days = Number(lic.trial_days_left);
  if (lic.status === "trial" || lic.tier === "trial") {
    if (!Number.isFinite(days)) return { name: "Trial", detail: "" };
    if (days <= 0) return { name: "Trial", detail: "ends today" };
    return { name: "Trial", detail: `${plural(days, "day", "days")} left` };
  }
  if (lic.status === "active" && lic.tier === "team") return { name: "Team", detail: "" };
  if (lic.status === "active") return { name: "Pro", detail: "" };
  if (lic.status === "expired") return { name: "Community", detail: "licence expired" };
  if (lic.status === "invalid") return { name: "Community", detail: "licence not valid" };
  return { name: "Community", detail: "" };
}
