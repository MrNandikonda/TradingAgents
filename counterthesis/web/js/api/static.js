// Static transport: a read-only showcase that needs no server.
//
// Reads are answered from JSON fixtures in ./demo-data/ (the file convention
// is in README.md). Every write is refused with a friendly "read-only demo"
// error, with one exception: starting a run for a sample ticker. That run
// replays the recorded events of a sample analysis on a timer, so a visitor
// can watch the committee work. The replay's position comes from the clock
// and its start time is kept in sessionStorage, so reloading the page in the
// middle of a replay resumes it, exactly as the live server would.
import { ANALYSTS, DEPTH_PRESETS, MAX_DEPTH, MIN_DEPTH, MIN_TRADE_DATE, TICKER_HELP, TICKER_PATTERN, isDemoTicker, normalizeTicker } from "../contracts.js";
import { isBackdated, isISODate, listWords, utcISODate } from "../format.js";
import { applyEvent, fromDetail, toDetail, toSummary } from "../run-model.js";
import { ApiError, readOnlyDemo } from "./errors.js";
import { exportFilename, memoJSON, memoMarkdown } from "./export.js";

const DATA_ROOT = new URL("../../demo-data/", import.meta.url);
const REPLAY_KEY = "ct.demo.replays";
const REPLAY_MS = 75000; // a full replay at speed 1
const MAX_REPLAYS = 12;

// How long each kind of event "takes" when a recording carries no usable
// timestamps (all events inside one second).
const TYPE_WEIGHT = {
  "run.status": 500,
  "agent.status": 200,
  "tool.call": 450,
  message: 650,
  section: 1100,
  stats: 50,
  decision: 900,
  done: 450,
};

function invalid(field, message) {
  return new ApiError({ status: 400, code: "validation_error", field, message });
}

function notFound(message) {
  return new ApiError({ status: 404, code: "not_found", message });
}

function isoSeconds(ms) {
  return new Date(ms).toISOString().replace(/\.\d{3}Z$/, "Z");
}

function newRunId() {
  const bytes = new Uint8Array(6);
  window.crypto.getRandomValues(bytes);
  return `run_${[...bytes].map((b) => b.toString(16).padStart(2, "0")).join("")}`;
}

/** Offsets (ms from the start) at which each event of a recording is due. */
export function replaySchedule(events, totalMs) {
  const times = events.map((ev) => Date.parse(ev.ts));
  const usable = times.length > 1 && times.every(Number.isFinite);
  const recorded = usable ? times[times.length - 1] - times[0] : 0;
  const weights = events.map((ev, index) => {
    if (index === 0) return 0;
    if (recorded > 0) return Math.max(0, times[index] - times[index - 1]);
    return TYPE_WEIGHT[ev.type] ?? 300;
  });
  const sum = weights.reduce((a, b) => a + b, 0) || 1;
  let acc = 0;
  return weights.map((weight) => {
    acc += weight;
    return Math.round((acc / sum) * totalMs);
  });
}

export function createStaticTransport(config) {
  const files = new Map();
  const replays = new Map();
  let memoryReplays = [];

  function speed() {
    const fromUrl = Number(new URLSearchParams(window.location.search).get("speed"));
    const value = Number.isFinite(fromUrl) && fromUrl > 0 ? fromUrl : Number(config.replaySpeed) || 1;
    return Math.min(200, Math.max(0.1, value));
  }

  // -- fixtures -------------------------------------------------------------

  function loadJSON(name) {
    if (!files.has(name)) {
      const pending = (async () => {
        let response;
        try {
          response = await fetch(new URL(name, DATA_ROOT));
        } catch (err) {
          throw new ApiError({ status: 0, message: "Could not load the demo data. Check your connection, then reload." });
        }
        if (response.status === 404) throw notFound("That is not part of this demo.");
        if (!response.ok) throw new ApiError({ status: response.status, message: "Could not load the demo data. Reload the page to try again." });
        try {
          return await response.json();
        } catch (err) {
          throw new ApiError({ status: 500, message: "A demo data file is damaged. Reload the page to try again." });
        }
      })();
      files.set(name, pending);
      pending.catch(() => files.delete(name));
    }
    return files.get(name);
  }

  const copy = (value) => JSON.parse(JSON.stringify(value));

  function listOf(payload) {
    if (Array.isArray(payload)) return payload;
    if (payload && Array.isArray(payload.items)) return payload.items;
    return [];
  }

  // -- replays ----------------------------------------------------------------

  function readReplays() {
    try {
      const saved = JSON.parse(window.sessionStorage.getItem(REPLAY_KEY) || "[]");
      return Array.isArray(saved) ? saved.filter((rec) => rec && rec.id && rec.source && Number.isFinite(rec.start)) : [];
    } catch (err) {
      return memoryReplays;
    }
  }

  function writeReplays(list) {
    memoryReplays = list.slice(-MAX_REPLAYS);
    try {
      window.sessionStorage.setItem(REPLAY_KEY, JSON.stringify(memoryReplays));
    } catch (err) {
      /* Storage can be blocked. Replays then last until the page reloads. */
    }
  }

  function openReplay(rec) {
    if (!replays.has(rec.id)) {
      const pending = (async () => {
        const [source, recorded] = await Promise.all([
          loadJSON(`runs/${rec.source}.json`),
          loadJSON(`runs/${rec.source}.events.json`),
        ]);
        const offsets = replaySchedule(recorded, REPLAY_MS / speed());
        const running = recorded.findIndex((ev) => ev.type === "run.status" && ev.data && ev.data.status === "running");
        const runningAt = running === -1 ? 0 : offsets[running];
        const events = recorded.map((ev, index) => ({
          ...ev,
          ts: isoSeconds(rec.start + offsets[index]),
          data: ev.type === "stats"
            ? { ...ev.data, elapsed_s: Math.max(0, Math.round((offsets[index] - runningAt) / 100) / 10) }
            : ev.data,
        }));
        const seed = {
          id: rec.id,
          ticker: source.ticker,
          trade_date: source.trade_date,
          status: "queued",
          source: "demo",
          is_demo: true,
          backdated: isBackdated(source.trade_date, new Date(rec.start)),
          rating: null,
          error_code: null,
          error: null,
          params: copy(source.params || {}),
          stats: { llm_calls: 0, tool_calls: 0, tokens_in: 0, tokens_out: 0, est_cost_usd: 0, elapsed_s: 0 },
          note: "",
          pinned: false,
          batch_id: null,
          schedule_id: null,
          created_at: isoSeconds(rec.start),
          started_at: null,
          finished_at: null,
          agents: (source.agents || []).map((agent) => ({ ...agent, status: "pending" })),
          sections: [],
          last_seq: 0,
          // A replay says about itself what its recording says.
          ai: source.ai || null,
          disclaimer: source.disclaimer || "",
        };
        return { rec, events, offsets, seed };
      })();
      replays.set(rec.id, pending);
      pending.catch(() => replays.delete(rec.id));
    }
    return replays.get(rec.id);
  }

  function modelAt(replay, now) {
    const elapsed = now - replay.rec.start;
    let model = fromDetail(replay.seed);
    for (let index = 0; index < replay.events.length && replay.offsets[index] <= elapsed; index += 1) {
      model = applyEvent(model, replay.events[index]);
    }
    return model;
  }

  async function replayFor(id) {
    const rec = readReplays().find((item) => item.id === id);
    return rec ? openReplay(rec) : null;
  }

  // The recording to replay for a ticker: its own newest finished sample run,
  // else the flagship's (the first sample ticker in meta.demo), else any.
  async function pickRecording(ticker) {
    const [runs, meta] = await Promise.all([loadJSON("runs.json"), loadJSON("meta.json")]);
    const flagship = (((meta.demo || {}).tickers || [])[0] || {}).ticker;
    const finished = listOf(runs)
      .filter((run) => run.is_demo && run.status === "completed")
      .sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)));
    const order = [
      ...finished.filter((run) => run.ticker === ticker),
      ...finished.filter((run) => run.ticker !== ticker && run.ticker === flagship),
      ...finished.filter((run) => run.ticker !== ticker && run.ticker !== flagship),
    ];
    for (const run of order) {
      try {
        await loadJSON(`runs/${run.id}.events.json`);
        return run;
      } catch (err) {
        if (err.status !== 404) throw err;
      }
    }
    throw notFound("This demo has no recorded analysis to replay.");
  }

  // -- endpoints ----------------------------------------------------------------

  function checkRunInput(body) {
    const input = body || {};
    const ticker = normalizeTicker(input.ticker);
    if (!TICKER_PATTERN.test(ticker)) throw invalid("ticker", TICKER_HELP);
    const date = input.trade_date;
    if (date !== undefined && date !== null && String(date).trim() !== "") {
      const value = String(date).trim();
      if (!isISODate(value)) throw invalid("trade_date", "Use the date format YYYY-MM-DD.");
      if (value > utcISODate()) throw invalid("trade_date", "The analysis date cannot be in the future.");
      if (value < MIN_TRADE_DATE) throw invalid("trade_date", `The analysis date must be on or after ${MIN_TRADE_DATE}.`);
    }
    if (Array.isArray(input.analysts)) {
      const unknown = input.analysts.map((a) => String(a).trim().toLowerCase()).filter((a) => !ANALYSTS.includes(a));
      if (unknown.length) throw invalid("analysts", `Unknown analyst(s): ${[...new Set(unknown)].sort().join(", ")}.`);
    }
    const depth = input.depth;
    if (depth !== undefined && depth !== null && depth !== "") {
      const preset = typeof depth === "string" && Object.prototype.hasOwnProperty.call(DEPTH_PRESETS, depth.trim().toLowerCase());
      if (!preset) {
        const n = Number(depth);
        if (!Number.isInteger(n)) throw invalid("depth", "Depth must be quick, standard, deep or a number from 1 to 5.");
        if (n < MIN_DEPTH || n > MAX_DEPTH) throw invalid("depth", "Depth must be between 1 and 5.");
      }
    }
    return ticker;
  }

  async function sampleTickerNames() {
    const meta = await loadJSON("meta.json");
    const tickers = (((meta.demo || {}).tickers) || []).map((item) => item.ticker);
    return tickers.length ? listWords(tickers).replace(/ and /, " or ") : "a sample ticker";
  }

  async function createRun(body) {
    const ticker = checkRunInput(body);
    if (!isDemoTicker(ticker)) {
      throw readOnlyDemo(`Enter ${await sampleTickerNames()} to watch a recorded analysis.`, "ticker");
    }
    const recording = await pickRecording(ticker);
    const rec = { id: newRunId(), source: recording.id, start: Date.now() };
    writeReplays([...readReplays(), rec]);
    return toDetail(modelAt(await openReplay(rec), Date.now()));
  }

  async function estimateRun(body) {
    const ticker = checkRunInput(body);
    if (!isDemoTicker(ticker)) throw readOnlyDemo("Cost estimates come from the installed app.");
    return { est_cost_usd_low: 0, est_cost_usd_high: 0, basis: null, priced: true };
  }

  async function listRuns(query = {}) {
    const fixture = listOf(await loadJSON("runs.json"));
    const now = Date.now();
    const session = [];
    for (const rec of readReplays()) {
      try {
        session.push(toSummary(modelAt(await openReplay(rec), now)));
      } catch (err) {
        /* A replay whose recording is gone is dropped from the list. */
      }
    }
    const text = String(query.q || "").trim().toLowerCase();
    const wantDemo = query.is_demo === undefined || query.is_demo === "" ? null : String(query.is_demo) === "1" || query.is_demo === true;
    const all = [...session, ...fixture]
      .filter((run) => !query.ticker || run.ticker === normalizeTicker(query.ticker))
      .filter((run) => !query.status || run.status === query.status)
      .filter((run) => !query.rating || run.rating === query.rating)
      .filter((run) => !query.batch_id || run.batch_id === query.batch_id)
      .filter((run) => wantDemo === null || Boolean(run.is_demo) === wantDemo)
      .filter((run) => !text || String(run.ticker).toLowerCase().includes(text) || String(run.note || "").toLowerCase().includes(text))
      .sort((a, b) => Number(Boolean(b.pinned)) - Number(Boolean(a.pinned)) || String(b.created_at).localeCompare(String(a.created_at)));
    const limit = Math.min(200, Math.max(1, Number(query.limit) || 50));
    const offset = Math.max(0, Number(query.offset) || 0);
    return { items: copy(all.slice(offset, offset + limit)), total: all.length };
  }

  async function getRun(id) {
    const replay = await replayFor(id);
    if (replay) return toDetail(modelAt(replay, Date.now()));
    try {
      return copy(await loadJSON(`runs/${id}.json`));
    } catch (err) {
      if (err.status === 404) throw notFound("This run does not exist. It may have been deleted.");
      throw err;
    }
  }

  async function getQuotes(ticker, query = {}) {
    let payload;
    try {
      payload = await loadJSON(`quotes/${normalizeTicker(ticker)}.json`);
    } catch (err) {
      if (err.status === 404) throw notFound(`No price data for ${normalizeTicker(ticker)} in this demo.`);
      throw err;
    }
    const points = (payload.points || []).filter((point) => (!query.start || point.date >= query.start) && (!query.end || point.date <= query.end));
    return { ...payload, points: copy(points) };
  }

  async function fromList(file, id) {
    const found = listOf(await loadJSON(file)).find((item) => item.id === id);
    if (!found) throw notFound("That was not found in this demo.");
    return copy(found);
  }

  async function request(method, path, { query, body } = {}) {
    const verb = String(method).toUpperCase();
    const parts = String(path).split("/").filter(Boolean).map(decodeURIComponent);
    const [head, id, tail] = parts;

    if (verb === "POST" && head === "runs" && parts.length === 1) return createRun(body);
    if (verb === "POST" && head === "runs" && id === "estimate" && parts.length === 2) return estimateRun(body);
    if (verb !== "GET") {
      if (head === "auth") throw readOnlyDemo("There is nothing to sign in to.");
      throw readOnlyDemo();
    }

    if (parts.length === 1) {
      switch (head) {
        case "health": {
          const meta = await loadJSON("meta.json");
          return { status: "ok", version: (meta.brand || {}).version || "" };
        }
        case "meta": return copy(await loadJSON("meta.json"));
        case "runs": return listRuns(query);
        case "settings": return copy(await loadJSON("settings.json"));
        case "license": return copy(await loadJSON("license.json"));
        case "watchlists": return copy(await loadJSON("watchlists.json"));
        case "schedules": return copy(await loadJSON("schedules.json"));
        case "batches": return copy(await loadJSON("batches.json"));
        case "tokens": return copy(await loadJSON("tokens.json"));
        case "webhooks": return copy(await loadJSON("webhooks.json"));
        case "scorecard": {
          const horizon = [1, 5, 20, 60].includes(Number((query || {}).horizon)) ? Number(query.horizon) : 5;
          return copy(await loadJSON(`scorecard-${horizon}.json`));
        }
        default: break;
      }
    }
    if (parts.length === 2 && !tail) {
      switch (head) {
        case "runs": return getRun(id);
        case "quotes": return getQuotes(id, query);
        case "watchlists": return fromList("watchlists.json", id);
        case "schedules": return fromList("schedules.json", id);
        case "batches": return fromList("batches.json", id);
        default: break;
      }
    }
    throw notFound("That is not part of this demo.");
  }

  async function download(path, { query } = {}) {
    const parts = String(path).split("/").filter(Boolean).map(decodeURIComponent);
    if (parts[0] !== "runs" || parts[2] !== "export") throw notFound("That is not part of this demo.");
    const run = await getRun(parts[1]);
    const format = String((query || {}).format || "md");
    const meta = await loadJSON("meta.json");
    const words = { disclaimer: (meta.notices && meta.notices.disclaimer) || meta.disclaimer, presets: meta.depth_presets, brand: meta.brand };
    if (format === "json") {
      return { blob: new Blob([`${JSON.stringify(memoJSON(run, words), null, 2)}\n`], { type: "application/json" }), filename: exportFilename(run, "json") };
    }
    if (format === "md") {
      return { blob: new Blob([memoMarkdown(run, words)], { type: "text/markdown" }), filename: exportFilename(run, "md") };
    }
    throw readOnlyDemo("The printable HTML memo is written by the installed app.");
  }

  // Same contract as the live stream: events with seq > after, in order, then
  // "ended" after the done event. A finished run replays its stored events at
  // once; a replay in progress delivers each event when it falls due.
  function stream(runId, { after = 0, onEvent, onState = () => {} }) {
    let closed = false;
    let timer = null;
    const close = () => {
      closed = true;
      clearTimeout(timer);
    };
    const finish = (state) => {
      if (closed) return;
      close();
      onState(state);
    };
    onState("connecting");

    (async () => {
      let events;
      let offsets = null;
      let start = 0;
      try {
        const replay = await replayFor(runId);
        if (replay) {
          ({ events, offsets } = replay);
          start = replay.rec.start;
        } else {
          events = await loadJSON(`runs/${runId}.events.json`);
        }
      } catch (err) {
        finish("fatal");
        return;
      }
      if (closed) return;
      onState("open");
      let cursor = events.findIndex((ev) => ev.seq > after);
      if (cursor === -1) cursor = events.length;

      const pump = () => {
        if (closed) return;
        const elapsed = offsets ? Date.now() - start : Infinity;
        while (cursor < events.length && (!offsets || offsets[cursor] <= elapsed)) {
          const ev = events[cursor];
          cursor += 1;
          onEvent(copy(ev));
          if (closed) return;
          if (ev.type === "done") {
            finish("ended");
            return;
          }
        }
        if (cursor >= events.length) {
          finish("ended");
          return;
        }
        timer = setTimeout(pump, Math.max(16, offsets[cursor] - (Date.now() - start)));
      };
      pump();
    })();

    return { close };
  }

  return { mode: "static", request, download, stream };
}
