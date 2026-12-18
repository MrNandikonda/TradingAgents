// The run as the screens see it, and the pure functions that keep it current.
//
//   fromDetail(detail)       GET /api/runs/<id>  -> model
//   applyEvent(model, ev)    one stream event    -> next model
//   toDetail(model)          model -> API detail shape (used by static mode)
//
// plus the derived views the Run screen draws: the docket (teams and their
// agents), the debate rounds of the two spreads, and tape lines.
//
// Nothing here touches the DOM or the network, so the same code runs in the
// browser, in the static-mode replay and under Node in the tests. Event types
// and payloads are defined in counterthesis/contracts.py.
import { SECTIONS, TEAMS, isTerminal } from "./contracts.js";
import { AGENT_STATUS_LABEL, STATUS_LABEL, int } from "./format.js";
import { noRatingWord, ratingNoun, ratingWord } from "./rating-words.js";

const ZERO_STATS = {
  llm_calls: 0,
  tool_calls: 0,
  tokens_in: 0,
  tokens_out: 0,
  est_cost_usd: null,
  elapsed_s: 0,
};

const SECTION_ORDER = new Map(SECTIONS.map((section, index) => [section.key, index]));
const AGENT_ORDER = new Map(TEAMS.flatMap((team) => team.agents).map((agent, index) => [agent, index]));
const AGENT_TEAM = new Map(TEAMS.flatMap((team) => team.agents.map((agent) => [agent, team.name])));

// ---------------------------------------------------------------------------
// Model
// ---------------------------------------------------------------------------

export function fromDetail(detail) {
  const sections = {};
  for (const section of detail.sections || []) sections[section.key] = { ...section };
  return {
    id: detail.id,
    ticker: detail.ticker,
    trade_date: detail.trade_date,
    status: detail.status,
    source: detail.source ?? "manual",
    is_demo: Boolean(detail.is_demo),
    backdated: Boolean(detail.backdated),
    rating: detail.rating ?? null,
    // True once the Portfolio Manager has spoken, with or without a rating.
    decided: detail.status === "completed",
    error_code: detail.error_code ?? null,
    error: detail.error ?? null,
    params: { ...(detail.params || {}) },
    stats: { ...ZERO_STATS, ...(detail.stats || {}) },
    note: detail.note ?? "",
    pinned: Boolean(detail.pinned),
    batch_id: detail.batch_id ?? null,
    schedule_id: detail.schedule_id ?? null,
    created_at: detail.created_at ?? null,
    started_at: detail.started_at ?? null,
    finished_at: detail.finished_at ?? null,
    agents: (detail.agents || []).map((agent) => ({ ...agent })),
    sections,
    lastSeq: Number(detail.last_seq) || 0,
    // What the run says about itself (API.md, "AI-generated marker and
    // disclaimer on output"): the marker and the report disclaimer.
    ai: detail.ai && typeof detail.ai === "object" ? { ...detail.ai } : null,
    disclaimer: typeof detail.disclaimer === "string" ? detail.disclaimer : "",
  };
}

function withAgent(agents, data) {
  const index = agents.findIndex((item) => item.agent === data.agent);
  if (index !== -1) {
    const next = agents.slice();
    next[index] = { ...next[index], team: data.team || next[index].team, status: data.status };
    return next;
  }
  // An agent the detail did not list: keep the pipeline order.
  const entry = { agent: data.agent, team: data.team || AGENT_TEAM.get(data.agent) || "", status: data.status };
  const rank = (name) => (AGENT_ORDER.has(name) ? AGENT_ORDER.get(name) : Number.MAX_SAFE_INTEGER);
  return [...agents, entry].sort((a, b) => rank(a.agent) - rank(b.agent));
}

/** Apply one stream event. Events at or before model.lastSeq are ignored, so
 *  replays after a reconnect are harmless. Unknown event types only advance
 *  the sequence number. */
export function applyEvent(model, ev) {
  if (!ev || typeof ev !== "object") return model;
  const seq = Number(ev.seq);
  if (Number.isFinite(seq) && seq <= model.lastSeq) return model;
  const data = ev.data || {};
  const next = { ...model, lastSeq: Number.isFinite(seq) ? seq : model.lastSeq };

  switch (ev.type) {
    case "run.status": {
      next.status = data.status || model.status;
      if (data.error) next.error = data.error;
      if (data.error_code) next.error_code = data.error_code;
      if (next.status === "running" && !model.started_at) next.started_at = ev.ts || null;
      if (isTerminal(next.status) && !model.finished_at) next.finished_at = ev.ts || null;
      break;
    }
    case "agent.status": {
      if (data.agent) next.agents = withAgent(model.agents, data);
      break;
    }
    case "section": {
      if (data.key) {
        next.sections = {
          ...model.sections,
          [data.key]: {
            key: data.key,
            title: data.title || data.key,
            agent: data.agent || "",
            content: data.content ?? "",
            updated_at: ev.ts || null,
          },
        };
      }
      break;
    }
    case "stats": {
      next.stats = { ...model.stats, ...data };
      break;
    }
    case "decision": {
      next.rating = data.rating ?? null;
      next.decided = true;
      break;
    }
    case "done": {
      next.status = data.status || model.status;
      if (!model.finished_at) next.finished_at = ev.ts || null;
      if (next.status === "completed") next.decided = true;
      break;
    }
    default:
      break;
  }
  return next;
}

/** The API's run-detail shape. */
export function toDetail(model) {
  // "rating is null while a run is unfinished" (API.md)
  const rating = model.status === "completed" ? model.rating : null;
  const detail = {
    id: model.id,
    ticker: model.ticker,
    trade_date: model.trade_date,
    status: model.status,
    source: model.source,
    is_demo: model.is_demo,
    backdated: model.backdated,
    rating,
    rating_label: ratingWord(rating) || noRatingWord(),
    error_code: model.error_code,
    error: model.error,
    params: { ...model.params },
    stats: { ...model.stats },
    note: model.note,
    pinned: model.pinned,
    batch_id: model.batch_id,
    schedule_id: model.schedule_id,
    created_at: model.created_at,
    started_at: model.started_at,
    finished_at: model.finished_at,
    agents: model.agents.map((agent) => ({ ...agent })),
    sections: sectionList(model),
    last_seq: model.lastSeq,
  };
  if (model.ai) detail.ai = { ...model.ai };
  if (model.disclaimer) detail.disclaimer = model.disclaimer;
  return detail;
}

/** The API's run-summary shape (list rows). */
export function toSummary(model) {
  const { agents, sections, last_seq, ai, disclaimer, ...summary } = toDetail(model);
  return summary;
}

/** Sections that have content, in reading order. */
export function sectionList(model) {
  const rank = (key) => (SECTION_ORDER.has(key) ? SECTION_ORDER.get(key) : Number.MAX_SAFE_INTEGER);
  return Object.values(model.sections)
    .filter((section) => section && String(section.content || "").trim() !== "")
    .sort((a, b) => rank(a.key) - rank(b.key));
}

export function hasSection(model, key) {
  const section = model.sections[key];
  return Boolean(section && String(section.content || "").trim() !== "");
}

// ---------------------------------------------------------------------------
// The docket: teams in sequence, each agent with its state
// ---------------------------------------------------------------------------

const NUMERALS = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII"];

/** Teams that take part in this run, in order, with their agents' states. */
export function docketOf(model, teams = TEAMS, sections = SECTIONS) {
  const status = new Map(model.agents.map((item) => [item.agent, item.status]));
  const sectionOf = new Map(sections.map((section) => [section.agent, section]));
  const listed = new Set();
  const rows = [];
  for (const team of teams) {
    const agents = team.agents
      .filter((agent) => status.has(agent))
      .map((agent) => {
        listed.add(agent);
        const section = sectionOf.get(agent) || null;
        return {
          agent,
          status: status.get(agent),
          sectionKey: section ? section.key : null,
          filed: Boolean(section && hasSection(model, section.key)),
        };
      });
    if (agents.length) rows.push({ name: team.name, agents });
  }
  // Agents the server reports under a team this client does not know.
  const extra = model.agents.filter((item) => !listed.has(item.agent));
  for (const item of extra) {
    let row = rows.find((candidate) => candidate.name === item.team);
    if (!row) {
      row = { name: item.team || "Other", agents: [] };
      rows.push(row);
    }
    row.agents.push({ agent: item.agent, status: item.status, sectionKey: null, filed: false });
  }
  return rows.map((row, index) => {
    const done = row.agents.filter((agent) => agent.status === "completed").length;
    const active = row.agents.some((agent) => agent.status === "in_progress");
    let state = "pending";
    if (done === row.agents.length) state = "completed";
    else if (active || done > 0) state = "in_progress";
    return { ...row, numeral: NUMERALS[index] || String(index + 1), index, state, done, total: row.agents.length };
  });
}

/** "Bull Researcher" -> "Bull" inside "Research Team"; used where the team
 *  heading already says what the agents are. */
export function shortAgent(agent) {
  return String(agent || "").replace(/\s+(Analyst|Researcher)$/, "");
}

/** One line for the compact progress strip and for screen readers. */
export function stageLine(model, docket) {
  if (model.status === "queued") return "Queued. Waiting for a free slot.";
  if (model.status === "failed") return "Failed.";
  if (model.status === "cancelled") return "Cancelled.";
  if (model.status === "completed") return "All teams have filed.";
  const team = docket.find((row) => row.state === "in_progress") || docket.find((row) => row.state === "pending");
  if (!team) return "Finishing.";
  const active = team.agents.filter((agent) => agent.status === "in_progress").map((agent) => agent.agent);
  if (!active.length) return `${team.name} is next.`;
  const round = team.name === "Research Team" ? debateRound(model, ["bull_case", "bear_case"]) : team.name === "Risk Management" ? debateRound(model, ["risk_aggressive", "risk_conservative", "risk_neutral"]) : null;
  const who = active.length > 2 ? `${active.length} agents` : active.join(" and ");
  return `${team.name}: ${who} in session${round ? `, ${round}` : ""}.`;
}

function debateRound(model, keys) {
  const depth = Number(model.params && model.params.depth) || 0;
  const turns = Math.max(0, ...keys.map((key) => splitTurns(key, (model.sections[key] || {}).content).turns.length));
  if (depth <= 1 || turns === 0) return null;
  return `round ${Math.min(turns, depth)} of ${depth}`;
}

// ---------------------------------------------------------------------------
// Debate rounds
// ---------------------------------------------------------------------------

// The server files each side of a debate as its turns so far, one small
// heading per round (counterthesis/engine/translate.py):
//
//   #### Round 1
//
//   <first turn>
//
//   #### Round 2 ...
//
// The engine's raw form is also understood, in case a section ever arrives
// unprocessed: turns joined together, each opening with the speaker's name
// ("Bull Analyst: ...").
const SPEAKERS = {
  bull_case: ["Bull Analyst", "Bull Researcher"],
  bear_case: ["Bear Analyst", "Bear Researcher"],
  risk_aggressive: ["Aggressive Analyst", "Aggressive Risk Analyst", "Risky Analyst"],
  risk_conservative: ["Conservative Analyst", "Conservative Risk Analyst", "Safe Analyst"],
  risk_neutral: ["Neutral Analyst", "Neutral Risk Analyst"],
};

const ROUND_HEADING = /^[ \t]*#{1,6}[ \t]*Round[ \t]+(\d+)[ \t]*$/gim;

function splitAt(content, marks) {
  const turns = [];
  const lead = content.slice(0, marks[0].index).trim();
  if (lead) turns.push(lead);
  marks.forEach((mark, index) => {
    const from = mark.index + mark[0].length;
    const to = index + 1 < marks.length ? marks[index + 1].index : content.length;
    turns.push(content.slice(from, to).trim());
  });
  return turns;
}

// Round headings count only when they are the server's: the text opens with
// "Round 1" and the numbers run 1, 2, 3... A heading an agent wrote inside a
// turn ("## Round 2 rebuttal", or a second "Round 1") is left in the turn.
function byRoundHeadings(text) {
  const all = [...text.matchAll(ROUND_HEADING)];
  if (!all.length || text.slice(0, all[0].index).trim() !== "" || Number(all[0][1]) !== 1) return null;
  const marks = [];
  for (const mark of all) {
    if (Number(mark[1]) === marks.length + 1) marks.push(mark);
  }
  return splitAt(text, marks);
}

function bySpeakerNames(key, text) {
  const names = SPEAKERS[key];
  if (!names) return null;
  const speaker = new RegExp(`^[ \\t]*(?:\\*\\*|__)?(?:${names.join("|")})(?:\\*\\*|__)?[ \\t]*:[ \\t]*(?:\\*\\*|__)?[ \\t]*`, "gim");
  const marks = [...text.matchAll(speaker)];
  // Only the raw engine form starts with the speaker's name.
  if (!marks.length || text.slice(0, marks[0].index).trim() !== "") return null;
  return splitAt(text, marks).filter(Boolean);
}

/** Split one side of a debate into its turns (one per round).
 *  Returns { turns: [markdown...], marked } where `marked` says whether the
 *  text carried round markers at all. Text without markers is one turn. */
export function splitTurns(key, content) {
  const text = String(content || "").trim();
  if (!text) return { turns: [], marked: false };
  const turns = byRoundHeadings(text) || bySpeakerNames(key, text);
  if (turns && turns.length) return { turns, marked: true };
  return { turns: [text], marked: false };
}

/** Rounds of a spread: rounds[i].cells[j] is voice j's turn in round i + 1
 *  (null when that voice has not spoken in that round yet). */
export function spreadRounds(model, keys) {
  const sides = keys.map((key) => splitTurns(key, (model.sections[key] || {}).content));
  const count = Math.max(0, ...sides.map((side) => side.turns.length));
  const rounds = [];
  for (let index = 0; index < count; index += 1) {
    rounds.push({ number: index + 1, cells: sides.map((side) => side.turns[index] ?? null) });
  }
  return { rounds, marked: sides.some((side) => side.marked) || count > 1 };
}

// ---------------------------------------------------------------------------
// The tape
// ---------------------------------------------------------------------------

function oneLine(text, max = 400) {
  const flat = String(text ?? "").replace(/\s+/g, " ").trim();
  return flat.length > max ? `${flat.slice(0, max - 1)}\u2026` : flat;
}

/** Markdown reduced to one plain line: the tape prints what was said, not
 *  how it was formatted. */
function plainLine(text, max = 400) {
  const kept = [];
  for (const raw of String(text ?? "").split(/\r?\n/)) {
    let line = raw.trim();
    if (!line) continue;
    if (/^[\s:|-]+$/.test(line)) continue; // a table rule or a divider
    const heading = /^#{1,6}\s+/.test(line);
    line = line
      .replace(/^#{1,6}\s+/, "")
      .replace(/^>\s?/, "")
      .replace(/^(?:[-*+]|\d+[.)])\s+/, "")
      .replace(/^\||\|$/g, "")
      .replace(/\s*\|\s*/g, " \u00b7 ")
      .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
      .replace(/\*\*|__|`/g, "")
      .replace(/(^|[\s(])[*_]([^*_]+)[*_](?=$|[\s).,;:!?])/g, "$1$2")
      .trim();
    if (!line) continue;
    kept.push(heading && !/[.:!?]$/.test(line) ? `${line}:` : line);
  }
  return oneLine(kept.join(" "), max);
}

function argText(args) {
  if (!args || typeof args !== "object") return "";
  return Object.entries(args)
    .map(([key, value]) => {
      const shown = typeof value === "string" ? value : JSON.stringify(value);
      return `${key}=${/\s/.test(shown) ? JSON.stringify(shown) : shown}`;
    })
    .join(" ");
}

// "CALL  Lean bull  Bull case leads": the committee's call, in the words of
// this install's rating vocabulary.
function decisionLine(base, data) {
  const word = ratingWord(data.rating);
  const long = ratingWord(data.rating, "long");
  return { ...base, tag: "CALL", subject: word || noRatingWord(), text: long && long !== word ? long : "" };
}

/** One tape line for a stream event, or null for events the tape does not
 *  print (stats feed the running totals instead). */
export function tapeEntry(ev) {
  if (!ev || !ev.type) return null;
  const data = ev.data || {};
  const base = { seq: ev.seq, ts: ev.ts };
  switch (ev.type) {
    case "tool.call":
      return { ...base, tag: "TOOL", subject: data.name || "tool", text: oneLine(argText(data.args)) };
    case "message": {
      if (data.kind === "tool_result") return { ...base, tag: "RESULT", subject: data.agent || "", text: plainLine(data.content) };
      if (data.kind === "system") return { ...base, tag: "SYSTEM", subject: "", text: plainLine(data.content) };
      return { ...base, tag: "AGENT", subject: data.agent || "", text: plainLine(data.content) };
    }
    case "agent.status":
      // Every agent starts as pending and the docket shows it; the tape prints the moves.
      if (data.status === "pending") return null;
      return { ...base, tag: "STATUS", subject: data.agent || "", text: AGENT_STATUS_LABEL[data.status] || String(data.status || "") };
    case "section":
      return { ...base, tag: "FILED", subject: data.title || data.key || "", text: `${data.agent || ""} \u00b7 ${int(String(data.content || "").length)} characters` };
    case "run.status":
      return { ...base, tag: "RUN", subject: (STATUS_LABEL[data.status] || String(data.status || "")).toLowerCase(), text: oneLine(data.error || "") };
    case "decision":
      return decisionLine(base, data);
    case "done":
      return { ...base, tag: "RUN", subject: "stream closed", text: "" };
    default:
      return null;
  }
}

/** What a screen reader should hear about an event, or null. Only milestones:
 *  the tape itself is not announced. */
export function announcement(prev, next, ev) {
  if (!ev) return null;
  const data = ev.data || {};
  switch (ev.type) {
    case "run.status":
      if (data.status === "running" && prev.status !== "running") return "The committee is in session.";
      return null;
    case "section":
      return prev.sections[data.key] ? null : `${data.title || "A section"} filed by ${data.agent || "an agent"}.`;
    case "decision":
      return ratingWord(data.rating) ? `The ${ratingNoun()} is ${ratingWord(data.rating)}.` : `The Portfolio Manager gave no ${ratingNoun()}.`;
    case "done":
      if (next.status === "completed") return "The analysis is complete.";
      if (next.status === "failed") return "The analysis failed.";
      if (next.status === "cancelled") return "The analysis was cancelled.";
      return null;
    default:
      return null;
  }
}
