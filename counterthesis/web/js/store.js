// A small observable store, and the one app-wide instance built on it.
//
//   const counter = createStore({ n: 0 });
//   counter.set({ n: 1 });                 // shallow merge
//   counter.set((s) => ({ n: s.n + 1 }));  // or derive from the current state
//   const n = useStore(counter, (s) => s.n);
//
// View-local state stays in components (hooks). Only state that several
// screens share lives here: the /api/meta payload and the notices.
import { useEffect, useState } from "./html.js";

export function createStore(initial) {
  let state = initial;
  const listeners = new Set();
  return {
    get: () => state,
    set(patch) {
      const next = typeof patch === "function" ? patch(state) : patch;
      state = { ...state, ...next };
      for (const listener of [...listeners]) listener(state);
    },
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  };
}

/** Re-render when the selected slice changes (compared with Object.is). */
export function useStore(store, selector = (s) => s) {
  const [value, setValue] = useState(() => selector(store.get()));
  useEffect(() => {
    const sync = (state) => setValue(() => selector(state));
    sync(store.get());
    return store.subscribe(sync);
    // The selector is expected to be stable in what it reads.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [store]);
  return value;
}

// ---------------------------------------------------------------------------
// The app store
// ---------------------------------------------------------------------------

export const app = createStore({
  // "loading" | "ready" | "error"
  boot: "loading",
  bootError: null,
  // GET /api/meta, or null before the first answer.
  meta: null,
  // [{ id, tone: "info" | "error", text, detail }]
  notices: [],
});

let noticeId = 0;
const noticeTimers = new Map();

/** Show a notice in the toast region. Info notices leave on their own;
 *  errors stay until dismissed. Returns the notice id. */
export function notify(text, { tone = "info", detail = "", timeout } = {}) {
  const id = ++noticeId;
  const notices = app.get().notices.filter((n) => n.text !== text);
  app.set({ notices: [...notices, { id, tone, text, detail }].slice(-4) });
  const ms = timeout ?? (tone === "error" ? 0 : 7000);
  if (ms > 0) {
    noticeTimers.set(id, setTimeout(() => dismissNotice(id), ms));
  }
  return id;
}

export function dismissNotice(id) {
  clearTimeout(noticeTimers.get(id));
  noticeTimers.delete(id);
  app.set((s) => ({ notices: s.notices.filter((n) => n.id !== id) }));
}

/** Say what happened when an API call failed and nothing more specific was
 *  shown. Read-only demo refusals are information, not errors. */
export function notifyError(err, fallback = "That did not work.") {
  const message = (err && err.message) || fallback;
  if (err && err.code === "read_only_demo") return notify(message, { tone: "info" });
  return notify(message, { tone: "error" });
}
