// Hash router. Routes live after "#/", so the same files work at the server
// root and under any sub-path on a static host:
//
//   #/                Desk            #/scorecard    Track record
//   #/runs/<id>       Run             #/watchlists   Watchlists
//   #/history         History         #/settings     Settings
//   #/login           Sign in
//
// A route may carry a query: "#/runs/run_1?s=bull_case".
import { createStore, useStore } from "./store.js";

function decode(part) {
  try {
    return decodeURIComponent(part);
  } catch (err) {
    return part;
  }
}

/** "#/runs/run_1?s=bull_case" -> { path, segments, query }. */
export function parseHash(hash) {
  const raw = String(hash || "").replace(/^#/, "");
  const cut = raw.indexOf("?");
  const pathPart = cut === -1 ? raw : raw.slice(0, cut);
  const queryPart = cut === -1 ? "" : raw.slice(cut + 1);
  const segments = pathPart.split("/").filter(Boolean).map(decode);
  const query = {};
  for (const [key, value] of new URLSearchParams(queryPart)) query[key] = value;
  return { path: `/${segments.join("/")}`, segments, query };
}

/** Build a link target: href("/runs/run_1", { s: "bull_case" }). */
export function href(path, query) {
  const clean = `/${String(path || "").split("/").filter(Boolean).map(encodeURIComponent).join("/")}`;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query || {})) {
    if (value !== undefined && value !== null && value !== "") params.set(key, String(value));
  }
  const qs = params.toString();
  return `#${clean}${qs ? `?${qs}` : ""}`;
}

// A hash that is not a route (for example "#main" from a stray anchor) must
// not change the screen.
function isRouteHash(hash) {
  return hash === "" || hash === "#" || hash.startsWith("#/");
}

const routes = createStore({ route: parseHash(window.location.hash) });

function sync() {
  if (!isRouteHash(window.location.hash)) return;
  const next = parseHash(window.location.hash);
  const prev = routes.get().route;
  if (next.path === prev.path && JSON.stringify(next.query) === JSON.stringify(prev.query)) return;
  routes.set({ route: next });
}

window.addEventListener("hashchange", sync);

/** Go to a route. `replace` swaps the current history entry instead of adding one. */
export function navigate(path, { query, replace = false } = {}) {
  const target = href(path, query);
  if (replace) {
    window.history.replaceState(null, "", target);
    sync();
  } else if (window.location.hash === target) {
    sync();
  } else {
    window.location.hash = target;
  }
}

/** Go to a full route string as it appears after "#", for example
 *  "/runs/run_1?s=bull_case". Used to return to a remembered place. */
export function navigateTo(target, { replace = false } = {}) {
  const hash = `#${String(target || "/").replace(/^#/, "")}`;
  if (!isRouteHash(hash)) return;
  if (replace) {
    window.history.replaceState(null, "", hash);
    sync();
  } else if (window.location.hash === hash) {
    sync();
  } else {
    window.location.hash = hash;
  }
}

export function currentRoute() {
  return routes.get().route;
}

export function useRoute() {
  return useStore(routes, (s) => s.route);
}
