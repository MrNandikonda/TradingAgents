// The memo's outline: which parts it has, in which order, and what each part
// holds. Pure functions, shared by the memo and by its section index.
//
// While a run is in session the memo reads in the order it is filed
// (I Analyst Team ... V Portfolio Management). A finished memo leads with the
// decision and keeps the rest as the record behind it.
import { hasSection } from "../run-model.js";

export const DECISION_KEY = "final_decision";

// Sections that are set side by side instead of one after another.
const SPREADS = [
  {
    id: "debate",
    label: "Research debate",
    voices: [
      { key: "bull_case", name: "Thesis", tone: "bull" },
      { key: "bear_case", name: "Counterthesis", tone: "bear" },
    ],
  },
  {
    id: "risk",
    label: "Risk debate",
    voices: [
      { key: "risk_aggressive", name: "Aggressive", tone: null },
      { key: "risk_conservative", name: "Conservative", tone: null },
      { key: "risk_neutral", name: "Neutral", tone: null },
    ],
  },
];

const SPREAD_OF = new Map(SPREADS.flatMap((spread) => spread.voices.map((voice) => [voice.key, spread])));

function blocksOf(definitions, model, statusOf) {
  const blocks = [];
  for (const def of definitions) {
    const entry = { def, filed: hasSection(model, def.key), status: statusOf.get(def.agent) || "pending" };
    const spread = SPREAD_OF.get(def.key);
    const last = blocks[blocks.length - 1];
    if (spread && last && last.type === "spread" && last.spread === spread) {
      last.voices.push({ ...entry, voice: spread.voices.find((voice) => voice.key === def.key) });
    } else if (spread) {
      blocks.push({ type: "spread", spread, voices: [{ ...entry, voice: spread.voices.find((voice) => voice.key === def.key) }] });
    } else {
      blocks.push({ type: "section", ...entry });
    }
  }
  return blocks;
}

/** parts: [{ id, numeral, title, state, blocks }]
 *  block:  { type: "section", def, filed, status }
 *        | { type: "spread", spread, voices: [{ def, filed, status, voice }] } */
export function outlineOf(model, docket, sections, { decisionFirst = false } = {}) {
  const statusOf = new Map(model.agents.map((item) => [item.agent, item.status]));
  const known = new Set();
  const parts = [];
  for (const team of docket) {
    const agents = new Set(team.agents.map((agent) => agent.agent));
    const definitions = sections.filter((def) => agents.has(def.agent));
    for (const def of definitions) known.add(def.key);
    const kept = decisionFirst ? definitions.filter((def) => def.key !== DECISION_KEY) : definitions;
    if (!kept.length) continue;
    parts.push({ id: `part-${team.index + 1}`, numeral: team.numeral, title: team.name, state: team.state, blocks: blocksOf(kept, model, statusOf) });
  }
  // Sections the server filed that this client has no team for.
  const strays = Object.values(model.sections)
    .filter((section) => section && !known.has(section.key) && hasSection(model, section.key))
    .map((section) => ({ key: section.key, title: section.title || section.key, agent: section.agent || "" }));
  if (strays.length) {
    parts.push({ id: "part-other", numeral: "", title: "Other filings", state: "completed", blocks: blocksOf(strays, model, statusOf) });
  }
  if (decisionFirst) {
    const def = sections.find((item) => item.key === DECISION_KEY);
    if (def && hasSection(model, DECISION_KEY)) {
      parts.unshift({ id: "part-decision", numeral: "", title: "Decision", state: "completed", blocks: blocksOf([def], model, statusOf) });
    }
  }
  return parts;
}

/** A part belongs on the page once anything in it has started. */
export function partStarted(part) {
  return part.blocks.some((block) => (block.type === "spread" ? block.voices.some((voice) => voice.filed || voice.status !== "pending") : block.filed || block.status !== "pending"));
}

/** The section index of a memo: [{ numeral, title, items: [{ key, title }] }] */
export function contentsOf(parts) {
  return parts
    .map((part) => ({
      id: part.id,
      numeral: part.numeral,
      title: part.title,
      items: part.blocks.flatMap((block) => (block.type === "spread" ? block.voices : [block])).filter((entry) => entry.filed).map((entry) => ({ key: entry.def.key, title: entry.def.title })),
    }))
    .filter((part) => part.items.length);
}
