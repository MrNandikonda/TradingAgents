// Memo exports built in the browser. Only static mode uses these: the live
// server writes its own exports (GET /api/runs/<id>/export).
import { DEPTH_PRESETS, DISCLAIMER_SHORT, MEMO_NOTICE, NO_RATING, SECTIONS } from "../contracts.js";
import { depthName, duration, money, ratingLabel, rounds } from "../format.js";

/** "counterthesis-NWR.DEMO-2026-12-17.md" */
export function exportFilename(run, extension) {
  const ticker = String(run.ticker || "run").replace(/[^A-Za-z0-9.\-]/g, "_");
  return `counterthesis-${ticker}-${run.trade_date || "undated"}.${extension}`;
}

/** A run detail as a Markdown decision memo: the decision first, then the
 *  record in the order it was filed. */
export function memoMarkdown(run, { disclaimer = DISCLAIMER_SHORT, presets = DEPTH_PRESETS, sections = SECTIONS } = {}) {
  const params = run.params || {};
  const stats = run.stats || {};
  const cost = money(stats.est_cost_usd);
  const facts = [
    `- Rating: ${ratingLabel(run.rating) || NO_RATING}`,
    `- Analysis date: ${run.trade_date}`,
    `- Models: ${[params.provider, params.quick_model, params.deep_model].filter(Boolean).join(", ") || "not recorded"}`,
    `- Depth: ${depthName(params.depth, presets)} (${rounds(params.depth)})`,
    `- Elapsed: ${duration(stats.elapsed_s)}`,
    `- Estimated cost: ${cost === null ? "unknown" : cost}`,
  ];
  if (run.is_demo) facts.push("- Sample run: the company is fictional and the prices are simulated.");
  if (run.backdated) facts.push("- Backdated: kept out of the live track record.");

  const byKey = new Map((run.sections || []).map((section) => [section.key, section]));
  const order = [
    ...sections.filter((section) => section.key === "final_decision"),
    ...sections.filter((section) => section.key !== "final_decision"),
  ];
  const body = order
    .map((definition) => byKey.get(definition.key))
    .filter((section) => section && String(section.content || "").trim())
    .map((section) => `## ${section.title}\n\n*${section.agent}*\n\n${String(section.content).trim()}`);

  return [
    `# ${run.ticker} decision memo`,
    facts.join("\n"),
    `> ${MEMO_NOTICE}`,
    ...body,
    "---",
    disclaimer,
    "",
  ].join("\n\n");
}
