// One open run: its detail, its event stream and its tape.
//
// The order of work is the one the API asks for: fetch the run detail, then
// follow GET /api/runs/<id>/events from the detail's last_seq. Reloading the
// page in the middle of a run therefore resumes exactly where the server is.
//
//   const session = useRunSession(id);
//   session.phase     "loading" | "ready" | "error"
//   session.model     the run (js/run-model.js), kept current by the stream
//   session.conn      "idle" | "connecting" | "open" | "reconnecting" | "lost" | "ended"
//   session.tape      { lines, earlier, trimmed }
//   session.said      the latest milestone, for the screen-reader live region
//   session.actions   cancel, patch, remove, rerun, loadTape, retry
//
// The tape shows every event of the run. Lines for events after the detail
// arrive on the main stream; lines for events before it ("earlier") are read
// by a second, short-lived stream from 0 that stops at the detail's last_seq.
// That happens by itself for a run in session and on request for a finished
// one (tape.earlier: "none" | "loading" | "ready" | "missing").
import { api } from "./api/client.js";
import { isTerminal } from "./contracts.js";
import { useEffect, useRef, useState } from "./html.js";
import { announcement, applyEvent, fromDetail, tapeEntry } from "./run-model.js";

const FLUSH_MS = 40; // events are applied in batches, at most this often
const TAPE_MAX = 4000; // lines kept in memory
const RETRY_MS = [1000, 2000, 4000, 8000, 15000];

const EMPTY = {
  phase: "loading",
  error: null,
  model: null,
  conn: "idle",
  said: "",
  cancelRequested: false,
  liveAtOpen: false,
  clock: { elapsed: 0, at: 0 },
  tape: { lines: [], earlier: "none", trimmed: 0 },
};

export function createRunSession(id, publish) {
  let stopped = false;
  let model = null;
  let phase = "loading";
  let error = null;
  let conn = "idle";
  let said = "";
  let cancelRequested = false;
  let liveAtOpen = false;
  let clock = { elapsed: 0, at: Date.now() };

  let boundary = 0; // last_seq of the detail this session opened with
  let tapeSeq = 0; // newest seq on the tape
  let live = []; // tape lines after the boundary
  let earlier = []; // tape lines up to the boundary
  let earlierState = "none";
  let trimmed = 0;

  let stream = null;
  let backStream = null;
  let queue = [];
  let flushTimer = null;
  let retryTimer = null;
  let attempt = 0;

  function emit() {
    if (stopped) return;
    publish({
      phase,
      error,
      model,
      conn,
      said,
      cancelRequested,
      liveAtOpen,
      clock,
      tape: { lines: earlier.length ? earlier.concat(live) : live, earlier: earlierState, trimmed },
    });
  }

  function flush() {
    clearTimeout(flushTimer);
    flushTimer = null;
    if (stopped || !model) return;
    const batch = queue;
    queue = [];
    let added = false;
    for (const ev of batch) {
      const prev = model;
      model = applyEvent(model, ev);
      if (model === prev) continue; // already seen
      const line = tapeEntry(ev);
      if (line && Number(ev.seq) > tapeSeq) {
        live.push(line);
        added = true;
      }
      if (Number(ev.seq) > tapeSeq) tapeSeq = Number(ev.seq);
      if (ev.type === "stats") clock = { elapsed: Number(model.stats.elapsed_s) || 0, at: Date.now() };
      const text = announcement(prev, model, ev);
      if (text) said = text;
    }
    if (added) {
      live = live.slice();
      const over = earlier.length + live.length - TAPE_MAX;
      if (over > 0) {
        const fromEarlier = Math.min(over, earlier.length);
        earlier = earlier.slice(fromEarlier);
        live = live.slice(over - fromEarlier);
        trimmed += over;
      }
    }
    if (isTerminal(model.status)) cancelRequested = false;
    emit();
  }

  function schedule() {
    if (!flushTimer) flushTimer = setTimeout(flush, FLUSH_MS);
  }

  function closeStream() {
    if (stream) stream.close();
    stream = null;
  }

  // The stream ended with `done`: read the finished record once more, so the
  // screen shows exactly what the server stored.
  async function settle() {
    try {
      const detail = await api.getRun(id);
      if (stopped) return;
      const fresh = fromDetail(detail);
      if (isTerminal(fresh.status)) {
        model = { ...fresh, lastSeq: Math.max(fresh.lastSeq, model.lastSeq) };
        clock = { elapsed: Number(model.stats.elapsed_s) || 0, at: Date.now() };
        emit();
      }
    } catch (err) {
      /* The stream already delivered the whole run; keep that. */
    }
  }

  // The server closed the stream without `done` (restart, network, proxy).
  // Check that the run still exists, then follow again from where we are.
  function recover() {
    clearTimeout(retryTimer);
    const wait = RETRY_MS[Math.min(attempt, RETRY_MS.length - 1)];
    attempt += 1;
    retryTimer = setTimeout(async () => {
      if (stopped) return;
      try {
        const detail = await api.getRun(id);
        if (stopped) return;
        if (isTerminal(detail.status) && Number(detail.last_seq) <= model.lastSeq) {
          model = fromDetail(detail);
          conn = "ended";
          emit();
          return;
        }
        follow();
      } catch (err) {
        if (stopped) return;
        if (err.status === 404 || err.status === 401) {
          phase = "error";
          error = err;
          emit();
          return;
        }
        recover();
      }
    }, wait);
  }

  function follow() {
    closeStream();
    stream = api.streamRun(id, {
      after: model.lastSeq,
      onEvent(ev) {
        queue.push(ev);
        schedule();
      },
      onState(state) {
        if (stopped) return;
        if (state === "connecting") {
          if (conn === "idle") conn = "connecting";
        } else if (state === "open") {
          conn = "open";
          attempt = 0;
        } else if (state === "reconnecting") {
          conn = "reconnecting";
        } else if (state === "ended") {
          flush();
          conn = "ended";
          stream = null;
          settle();
        } else if (state === "fatal") {
          flush();
          stream = null;
          if (model && isTerminal(model.status)) {
            conn = "ended";
          } else {
            conn = "lost";
            recover();
          }
        }
        emit();
      },
    });
  }

  function loadTape() {
    if (stopped || !model || earlierState === "loading" || earlierState === "ready") return;
    if (boundary <= 0) {
      earlierState = "ready";
      emit();
      return;
    }
    earlierState = "loading";
    emit();
    const got = [];
    const finish = (state) => {
      if (backStream) backStream.close();
      backStream = null;
      if (stopped) return;
      earlier = got;
      earlierState = state;
      emit();
    };
    backStream = api.streamRun(id, {
      after: 0,
      onEvent(ev) {
        const seq = Number(ev.seq);
        if (seq > boundary) {
          finish("ready");
          return;
        }
        const line = tapeEntry(ev);
        if (line) got.push(line);
        if (seq >= boundary) finish("ready");
      },
      onState(state) {
        if (!backStream) return;
        if (state === "ended") finish("ready");
        else if (state === "fatal") finish(got.length ? "ready" : "missing");
      },
    });
  }

  async function open() {
    phase = "loading";
    error = null;
    emit();
    try {
      const detail = await api.getRun(id);
      if (stopped) return;
      model = fromDetail(detail);
      boundary = model.lastSeq;
      tapeSeq = boundary;
      liveAtOpen = !isTerminal(model.status);
      clock = { elapsed: Number(model.stats.elapsed_s) || 0, at: Date.now() };
      phase = "ready";
      emit();
      if (liveAtOpen) {
        follow();
        loadTape();
      }
    } catch (err) {
      if (stopped) return;
      phase = "error";
      error = err;
      emit();
    }
  }

  const actions = {
    retry: open,
    loadTape,
    /** POST /cancel. The run reaches "cancelled" when the model call in
     *  progress returns; the stream reports it. */
    async cancel() {
      const detail = await api.cancelRun(id);
      if (stopped) return;
      cancelRequested = !isTerminal(detail.status);
      if (isTerminal(detail.status) && Number(detail.last_seq) >= model.lastSeq && !stream) model = fromDetail(detail);
      emit();
    },
    async patch(body) {
      const detail = await api.patchRun(id, body);
      if (stopped) return;
      model = { ...model, note: detail.note ?? "", pinned: Boolean(detail.pinned) };
      emit();
    },
    async remove() {
      await api.deleteRun(id);
      stop();
    },
    /** Start a new run with the same ticker, date and settings. */
    rerun() {
      const params = model.params || {};
      const body = { ticker: model.ticker, trade_date: model.trade_date };
      for (const key of ["analysts", "depth", "provider", "quick_model", "deep_model", "backend_url", "output_language"]) {
        if (params[key] !== undefined && params[key] !== null && params[key] !== "") body[key] = params[key];
      }
      if (params.options && Object.keys(params.options).length) body.options = params.options;
      return api.createRun(body);
    },
  };

  function stop() {
    stopped = true;
    closeStream();
    if (backStream) backStream.close();
    backStream = null;
    clearTimeout(flushTimer);
    clearTimeout(retryTimer);
  }

  return { start: open, stop, actions };
}

/** Open a run for as long as the component is mounted. */
export function useRunSession(id) {
  const [view, setView] = useState(EMPTY);
  const session = useRef(null);
  if (!session.current || session.current.id !== id) {
    session.current = { id, controller: null };
  }
  useEffect(() => {
    const controller = createRunSession(id, setView);
    session.current = { id, controller };
    setView(EMPTY);
    controller.start();
    return () => controller.stop();
  }, [id]);
  const controller = session.current.controller;
  return { ...view, actions: controller ? controller.actions : null };
}
