// The API client: the only module the screens use to reach data.
//
// config.js picks the transport. "live" talks to the Counterthesis server;
// "static" reads fixtures from ./demo-data/ and refuses writes. Both speak
// the HTTP API in counterthesis/API.md, so a screen never needs to know which
// one it is on (api.readOnly is there for the few places that want to say
// "this is a demo" before the reader tries something).
//
// Every method returns a promise for the parsed JSON body and rejects with an
// ApiError (js/api/errors.js).
import config from "../../config.js";
import { createLiveTransport } from "./live.js";
import { createStaticTransport } from "./static.js";

const mode = config.mode === "static" ? "static" : "live";
const transport = mode === "static" ? createStaticTransport(config) : createLiveTransport(config);

let unauthorizedHandler = null;

async function call(method, path, options) {
  try {
    return await transport.request(method, path, options);
  } catch (err) {
    if (err && err.status === 401 && unauthorizedHandler && !(options && options.expect401)) unauthorizedHandler(err);
    throw err;
  }
}

const seg = encodeURIComponent;

/** Some list endpoints are documented only as "GET list". Accept a bare array
 *  or an {items: [...]} envelope and always hand the screens an array. */
function asList(payload) {
  if (Array.isArray(payload)) return payload;
  if (payload && Array.isArray(payload.items)) return payload.items;
  return [];
}

export const api = {
  mode,
  /** True in static mode: every write will be refused with code "read_only_demo". */
  readOnly: mode === "static",

  /** Called once for any request that comes back 401 (session ended). */
  onUnauthorized(handler) {
    unauthorizedHandler = handler;
  },

  // Meta and auth
  getHealth: () => call("GET", "/health"),
  getMeta: () => call("GET", "/meta"),
  /** Record that this install accepts the notices of `version`. */
  acknowledge: (version) => call("POST", "/acknowledgement", { body: { version, accepted: true } }),
  login: (password) => call("POST", "/auth/login", { body: { password }, expect401: true }),
  logout: () => call("POST", "/auth/logout"),

  // Runs
  listRuns: (query, options) => call("GET", "/runs", { query, ...options }),
  getRun: (id, options) => call("GET", `/runs/${seg(id)}`, options),
  createRun: (body) => call("POST", "/runs", { body }),
  estimateRun: (body, options) => call("POST", "/runs/estimate", { body, ...options }),
  patchRun: (id, body) => call("PATCH", `/runs/${seg(id)}`, { body }),
  cancelRun: (id) => call("POST", `/runs/${seg(id)}/cancel`),
  deleteRun: (id) => call("DELETE", `/runs/${seg(id)}`),
  /** Follow a run's events. Returns { close() }. See live.js for the states. */
  streamRun: (id, handlers) => transport.stream(id, handlers),
  /** format: "md" | "json" | "html". Resolves to { blob, filename }. */
  exportRun: (id, format, fallbackName) => transport.download(`/runs/${seg(id)}/export`, { query: { format }, fallbackName }),

  // Sample workspace
  seedDemo: () => call("POST", "/demo/seed"),
  clearDemo: () => call("DELETE", "/demo"),

  // Market data
  getQuotes: (ticker, query, options) => call("GET", `/quotes/${seg(ticker)}`, { query, ...options }),

  // Settings
  getSettings: (options) => call("GET", "/settings", options),
  putSettings: (patch) => call("PUT", "/settings", { body: patch }),
  putKey: (name, value) => call("PUT", `/settings/keys/${seg(name)}`, { body: { value } }),
  deleteKey: (name) => call("DELETE", `/settings/keys/${seg(name)}`),
  testProvider: (body) => call("POST", "/settings/test-provider", { body }),

  // Licence
  getLicense: () => call("GET", "/license"),
  postLicense: (key) => call("POST", "/license", { body: { key } }),
  deleteLicense: () => call("DELETE", "/license"),

  // Pro: track record
  getScorecard: (query) => call("GET", "/scorecard", { query }),

  // Pro: watchlists, schedules, batches
  listWatchlists: async () => asList(await call("GET", "/watchlists")),
  getWatchlist: (id) => call("GET", `/watchlists/${seg(id)}`),
  createWatchlist: (body) => call("POST", "/watchlists", { body }),
  updateWatchlist: (id, body) => call("PUT", `/watchlists/${seg(id)}`, { body }),
  deleteWatchlist: (id) => call("DELETE", `/watchlists/${seg(id)}`),
  listSchedules: async () => asList(await call("GET", "/schedules")),
  getSchedule: (id) => call("GET", `/schedules/${seg(id)}`),
  createSchedule: (body) => call("POST", "/schedules", { body }),
  updateSchedule: (id, body) => call("PUT", `/schedules/${seg(id)}`, { body }),
  deleteSchedule: (id) => call("DELETE", `/schedules/${seg(id)}`),
  runScheduleNow: (id) => call("POST", `/schedules/${seg(id)}/run-now`),
  listBatches: async () => asList(await call("GET", "/batches")),
  getBatch: (id) => call("GET", `/batches/${seg(id)}`),
  createBatch: (body) => call("POST", "/batches", { body }),

  // Pro: API tokens and webhooks
  listTokens: async () => asList(await call("GET", "/tokens")),
  createToken: (name) => call("POST", "/tokens", { body: { name } }),
  deleteToken: (id) => call("DELETE", `/tokens/${seg(id)}`),
  listWebhooks: async () => asList(await call("GET", "/webhooks")),
  createWebhook: (body) => call("POST", "/webhooks", { body }),
  updateWebhook: (id, body) => call("PUT", `/webhooks/${seg(id)}`, { body }),
  deleteWebhook: (id) => call("DELETE", `/webhooks/${seg(id)}`),
  testWebhook: (id) => call("POST", `/webhooks/${seg(id)}/test`),
};

/** Hand a blob to the browser as a download. */
export function saveBlob(blob, filename) {
  const link = document.createElement("a");
  const address = URL.createObjectURL(blob);
  link.href = address;
  link.download = filename;
  link.rel = "noopener";
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(address), 30000);
}
