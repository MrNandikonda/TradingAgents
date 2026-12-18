#!/usr/bin/env node
// Browser test of the Desk and the Run screen against a real Counterthesis
// server (live mode), driving the app the server itself serves.
//
//   # from the repository root, a server on a throwaway data directory:
//   CT_DATA_DIR=$(mktemp -d) CT_DEMO_SPEED=0.2 .venv/bin/python -m counterthesis serve --port 8765
//
//   node ct_tests/web/live.cjs                              # http://127.0.0.1:8765
//   node ct_tests/web/live.cjs --base http://127.0.0.1:9000 --shots DIR
//
// It uses sample tickers only: no API key, no model call, no outside request,
// no cost. It DOES write to the install it is pointed at: it starts, annotates,
// pins, cancels and deletes sample runs, loads the sample workspace and accepts
// the notices. So it refuses to run against an install that holds real runs or
// has a model key configured, unless --force is given.
//
// Exit code 0: every check passed. 1: a check failed. 2: no server answered
// (nothing was tested).
"use strict";

const fs = require("fs");
const path = require("path");
const { chromium } = require("playwright");
const { createReport, expect, equal, includes, watchPage, fitsWidth, readRun, sleep } = require("./harness.cjs");

const args = process.argv.slice(2);
const option = (name, fallback) => {
  const index = args.indexOf(`--${name}`);
  return index !== -1 && args[index + 1] ? args[index + 1] : fallback;
};
const BASE = option("base", "http://127.0.0.1:8765").replace(/\/+$/, "");
const SHOTS = option("shots", "");
const FORCE = args.includes("--force");

const STATE_ORDER = ["pending", "in_progress", "completed"];
const RATING_SCALE = ["SELL", "UNDERWEIGHT", "HOLD", "OVERWEIGHT", "BUY"];

// The API, called from Node: what the server itself says, to compare the screen with.
async function api(method, pathname, body) {
  const response = await fetch(`${BASE}/api${pathname}`, {
    method,
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await response.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch (err) {
    data = text;
  }
  return { status: response.status, data, headers: response.headers };
}

async function main() {
  let health;
  try {
    health = await api("GET", "/health");
  } catch (err) {
    console.log(`No Counterthesis server answered at ${BASE} (${err.cause ? err.cause.code || err.cause.message : err.message}).`);
    console.log("Start one from the repository root, on a throwaway data directory:");
    console.log("  CT_DATA_DIR=$(mktemp -d) CT_DEMO_SPEED=0.2 .venv/bin/python -m counterthesis serve --port 8765");
    process.exit(2);
  }
  if (health.status !== 200 || !health.data || health.data.status !== "ok") {
    console.log(`${BASE}/api/health did not answer as a Counterthesis server (${health.status}).`);
    process.exit(2);
  }

  const meta = (await api("GET", "/meta")).data;
  if (meta.auth && meta.auth.required) {
    console.log("This server asks for a password. The live test needs an open (loopback) install.");
    process.exit(2);
  }
  const realRuns = (await api("GET", "/runs?is_demo=0&limit=1")).data;
  const keyed = (meta.providers || []).some((p) => p.key_configured);
  if (!FORCE && ((realRuns && realRuns.total > 0) || keyed)) {
    console.log(`This install ${keyed ? "has a model key configured" : "holds real runs"}. The live test writes to the install it is pointed at;`);
    console.log("run it against a throwaway data directory, or pass --force.");
    process.exit(2);
  }

  const LABELS = meta.display.rating_labels;
  const SCALE_NAME = meta.display.scale_name;
  const NOUN = meta.display.rating_vocabulary === "analyst" ? "rating" : "verdict";
  const SECTION_KEYS = meta.sections.map((section) => section.key);
  const SAMPLES = meta.demo.tickers.map((entry) => entry.ticker);
  const settings = (await api("GET", "/settings")).data;
  const defaultProvider = meta.providers.find((p) => p.id === settings.defaults.provider) || meta.providers[0];
  const noKey = defaultProvider.needs_key && !defaultProvider.key_configured;

  const report = createReport(`Counterthesis web live test against ${BASE} (server ${health.data.version}, ${meta.license.tier} licence, ${meta.display.rating_vocabulary} vocabulary)`);
  const { check } = report;
  const browser = await chromium.launch();
  const problems = [];
  if (SHOTS) fs.mkdirSync(SHOTS, { recursive: true });
  const created = []; // run ids this test started

  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, acceptDownloads: true });
  const page = await context.newPage();
  const watch = await watchPage(page, new URL(BASE).origin, problems, "live");
  const shot = async (name) => {
    if (SHOTS) await page.screenshot({ path: path.join(SHOTS, `${name}.png`) });
  };
  const noticeText = () => page.evaluate(() => [...document.querySelectorAll(".notices .notice")].map((n) => n.textContent.replace(/\s+/g, " ").trim()).join(" | "));
  const clearNotices = async () => {
    for (const button of await page.$$(".notices .notice button")) await button.click().catch(() => {});
  };
  const closed = async (message) => {
    await page.waitForFunction(() => !document.querySelector("dialog[open]"), null, { timeout: 5000 }).catch(() => {});
    expect(!(await page.$("dialog[open]")), message);
  };
  const desk = async () => {
    await page.goto(`${BASE}/#/`);
    await page.reload();
    await page.waitForSelector("form.composer");
  };
  const fieldError = (name) => page.$eval(`[name=${name}]`, (node) => {
    const error = node.closest(".field").querySelector(".field-error");
    return error ? error.textContent.trim() : "";
  });
  const runIdFromHash = () => page.evaluate(() => (window.location.hash.match(/^#\/runs\/(run_[0-9a-f]+)/) || [])[1] || "");
  const startFromComposer = async (ticker) => {
    await desk();
    await page.fill("input[name=ticker]", ticker);
    await page.click("button.composer-submit");
    await page.waitForFunction(() => /^#\/runs\/run_[0-9a-f]+/.test(window.location.hash), null, { timeout: 15000 });
    const id = await runIdFromHash();
    created.push(id);
    return id;
  };

  // A poller records what the Run screen shows while a run is in session.
  const follow = () => {
    const log = [];
    let on = true;
    const done = (async () => {
      while (on) {
        try {
          const snap = await page.evaluate(readRun, SECTION_KEYS);
          if (Object.keys(snap.agents).length || snap.verdict) log.push({ at: Date.now(), ...snap });
        } catch (err) {
          /* the page is reloading */
        }
        await sleep(100);
      }
    })();
    return {
      log,
      latest: () => log[log.length - 1],
      async waitFor(what, test, timeout = 60000) {
        const until = Date.now() + timeout;
        while (Date.now() < until) {
          const snap = log[log.length - 1];
          if (snap && test(snap)) return snap;
          await sleep(80);
        }
        throw new Error(`timed out waiting for ${what}; last state: ${JSON.stringify(log[log.length - 1] || {}).slice(0, 700)}`);
      },
      async stop() {
        on = false;
        await done;
      },
    };
  };
  const filledCount = (snap) => Object.values(snap.filled).filter(Boolean).length;

  try {
    // -- the app, as the server serves it ---------------------------------------
    await check("server: the app loads from the real server under its own Content-Security-Policy", async () => {
      const index = await fetch(`${BASE}/`);
      const policy = index.headers.get("content-security-policy") || "";
      for (const part of ["default-src 'self'", "script-src 'self'", "style-src 'self'", "connect-src 'self'", "object-src 'none'", "base-uri 'none'"]) includes(policy, part, "the server's policy");
      await page.goto(`${BASE}/#/`);
      await page.waitForSelector(".masthead");
      await page.waitForSelector("form.composer");
      equal(await page.title(), "Desk \u00b7 Counterthesis", "page title");
      expect(!(await page.$(".demo-banner")), "no read-only banner against the real server");
      const pill = await page.$eval(".masthead-tools .licence-pill", (node) => node.textContent.replace(/\s+/g, " ").trim());
      const wanted = meta.license.status === "trial" ? "Trial" : meta.license.tier === "community" ? "Community" : meta.license.tier === "team" ? "Team" : "Pro";
      includes(pill, wanted, "licence pill");
      includes(await page.$eval(".footer", (node) => node.textContent), meta.notices.footer, "the footer shows the server's notice");
      equal(await watch.cspViolations(), [], "policy violations");
      await shot("live-desk-first");
    });

    await check("desk: with no key the first-run state offers a sample analysis or adding a key", async () => {
      if (!noKey) {
        console.log("        (skipped: the default provider needs no key or has one)");
        return;
      }
      await page.waitForSelector(".first-run");
      const first = await page.$eval(".first-run", (node) => ({ text: node.textContent.replace(/\s+/g, " "), buttons: [...node.querySelectorAll("button, a.button")].map((b) => b.textContent.replace(/\s+/g, " ").trim()) }));
      includes(first.text, "No model key is set up yet", "first-run lead");
      equal(first.buttons, ["Watch a sample analysis", "Add a key in Settings"], "the two choices");
      includes(first.text, "(fictional)", "the sample company is marked fictional");
      includes(await page.$eval("select[name=provider]", (node) => node.closest(".field").textContent), `No API key for ${defaultProvider.label}`, "the provider field says the key is missing");
    });

    await check("desk: the composer follows the server (providers, defaults, cost estimate)", async () => {
      await desk();
      equal(await page.$$eval("select[name=provider] option", (nodes) => nodes.map((n) => n.value)), meta.providers.map((p) => p.id), "providers come from meta");
      equal(await page.$eval("select[name=provider]", (node) => node.value), settings.defaults.provider, "the saved default provider");
      equal(await page.$$eval(".toggle-row .toggle input", (nodes) => nodes.map((n) => n.checked)), meta.analysts.map((a) => settings.defaults.analysts.includes(a.id)), "analysts follow the saved defaults");
      equal(await page.$eval("input[name=depth]:checked", (node) => Number(node.value)), settings.defaults.depth, "the saved default depth");
      // a sample ticker costs nothing
      await page.fill("input[name=ticker]", SAMPLES[0]);
      await page.waitForFunction(() => /No cost/.test(document.querySelector(".estimate").textContent), null, { timeout: 10000 });
      // a real ticker: the server's own estimate
      const estimate = (await api("POST", "/runs/estimate", { ticker: "AAPL" })).data;
      await page.fill("input[name=ticker]", "AAPL");
      // the sample's "no cost" must not be shown for the real ticker, not even while the new figure loads
      const meanwhile = await page.$eval(".estimate", (node) => node.textContent.replace(/\s+/g, " "));
      expect(!/No cost|\$0\.00/.test(meanwhile), `no stale figure for the new ticker (${meanwhile})`);
      if (estimate && estimate.priced) {
        await page.waitForFunction(() => /\$\d/.test(document.querySelector(".estimate").textContent), null, { timeout: 10000 });
        const shown = await page.$eval(".estimate", (node) => node.textContent.replace(/\s+/g, " "));
        includes(shown, `$${estimate.est_cost_usd_low.toFixed(2)}`, "the low end of the server's estimate");
        includes(shown, `$${estimate.est_cost_usd_high.toFixed(2)}`, "the high end of the server's estimate");
      } else {
        await page.waitForFunction(() => /unknown|no price/i.test(document.querySelector(".estimate").textContent), null, { timeout: 10000 });
      }
    });

    await check("desk: the server's validation errors are placed at the field it names", async () => {
      watch.allow(/Failed to load resource.*\b(400|409)\b/);
      await desk();
      // an unknown sample ticker: refused by the server, at the ticker
      const unknown = await api("POST", "/runs", { ticker: "XYZ.DEMO" });
      equal([unknown.status, unknown.data.error.field], [400, "ticker"], "what the server says about XYZ.DEMO");
      await page.fill("input[name=ticker]", "XYZ.DEMO");
      await page.click("button.composer-submit");
      await page.waitForFunction(() => document.querySelector("input[name=ticker]").closest(".field").querySelector(".field-error"));
      equal(await fieldError("ticker"), unknown.data.error.message, "the server's message at the ticker field");
      equal(await page.evaluate(() => [document.activeElement.getAttribute("name"), document.querySelector("input[name=ticker]").getAttribute("aria-invalid")]), ["ticker", "true"], "focus and aria-invalid");
      // a blocked symbol: the same words as the server's
      const suffix = (meta.symbols && meta.symbols.blocked_suffixes && meta.symbols.blocked_suffixes[0]) || "=F";
      const blocked = await api("POST", "/runs", { ticker: `CL${suffix}` });
      equal([blocked.status, blocked.data.error.field], [400, "ticker"], `what the server says about CL${suffix}`);
      await page.fill("input[name=ticker]", `CL${suffix}`);
      await page.click("button.composer-submit");
      equal(await fieldError("ticker"), blocked.data.error.message, "the blocked-symbol message matches the server's");
      // a date in the future
      await page.fill("input[name=ticker]", SAMPLES[0]);
      await page.fill("input[name=trade_date]", "2031-01-01");
      await page.click("button.composer-submit");
      includes(await fieldError("trade_date"), "future", "future date error at the date field");
      await page.fill("input[name=trade_date]", "2026-06-01");
      includes(await page.$eval("input[name=trade_date]", (n) => n.closest(".field").querySelector(".field-hint").textContent), "Backdated runs are kept out of the live track record", "backdated warning");
    });

    await check("notices: a real ticker asks for the notices first; accepting is recorded by the server; then the missing key is reported at the provider", async () => {
      if (!noKey) {
        console.log("        (skipped: a key is configured, and this test never starts a real analysis)");
        return;
      }
      const before = (await api("GET", "/meta")).data.notices.acknowledgement;
      await desk();
      await page.fill("input[name=ticker]", "AAPL");
      await page.click("button.composer-submit");
      if (before.required) {
        await page.waitForSelector("dialog[open]");
        const text = await page.$eval("dialog[open]", (node) => node.textContent.replace(/\s+/g, " "));
        includes(text, "Before the first real analysis", "dialog title");
        for (const point of before.points) includes(text, point, "the server's points");
        await shot("live-acknowledge");
        await page.click("dialog[open] button:has-text('Not now')");
        await closed("Not now closes the dialog");
        equal((await api("GET", "/meta")).data.notices.acknowledgement.required, true, "Not now records nothing");
        await page.click("button.composer-submit");
        await page.waitForSelector("dialog[open]");
        await page.click("dialog[open] button:has-text('I accept these notices')");
        await closed("accepting closes the dialog");
        const after = (await api("GET", "/meta")).data.notices.acknowledgement;
        equal(after.required, false, "the server has recorded the acknowledgement");
        expect(Boolean(after.acknowledged_at), "the server recorded when");
      } else {
        console.log("        (the notices were already accepted on this install)");
      }
      // The run is posted now, and refused for the missing key: at the provider field.
      await page.waitForFunction(() => document.querySelector("select[name=provider]").closest(".field").querySelector(".field-error"), null, { timeout: 10000 });
      const refused = await api("POST", "/runs", { ticker: "AAPL" });
      equal([refused.status, refused.data.error.code, refused.data.error.field], [400, "missing_api_key", "provider"], "what the server says about the missing key");
      includes(await fieldError("provider"), refused.data.error.message, "the server's message at the provider field");
      expect(await page.$("select[name=provider] ~ .field-error a[href='#/settings'], .field:has(select[name=provider]) .field-error a[href='#/settings']"), "the error offers the way to Settings");
      equal((await api("GET", "/runs?ticker=AAPL")).data.total, 0, "no AAPL run was created");
      includes(await page.evaluate(() => window.location.hash), "#/", "still on the Desk");
      await shot("live-missing-key");
      // asking again does not show the notices a second time
      await page.click("button.composer-submit");
      await sleep(400);
      expect(!(await page.$("dialog[open]")), "the notices are asked for once");
    });

    // -- a sample run, streamed by the server -------------------------------------
    let runId = "";
    let detail = null;
    await check("run: a sample analysis from the composer streams to a filed memo, and a reload in the middle resumes it", async () => {
      runId = await startFromComposer(SAMPLES[0].toLowerCase());
      const tracker = follow();
      try {
        await page.waitForSelector(".rail .docket");
        const started = (await api("GET", `/runs/${runId}`)).data;
        equal(started.params.analysts, settings.defaults.analysts, "the run uses the saved default analysts");
        const first = await tracker.waitFor("the docket", (snap) => Object.keys(snap.agents).length === started.agents.length, 15000);
        equal(Object.keys(first.agents).length, started.agents.length, "one docket entry per agent of the run");
        expect(await page.$(".run-kicker .tag:has-text('Sample')"), "the run is labelled Sample");
        await tracker.waitFor("the run in session", (snap) => snap.state === "In session" && Object.values(snap.agents).includes("in_progress"), 20000);
        await shot("live-run-early");
        // reload in the middle
        const before = await tracker.waitFor("three filed sections", (snap) => filledCount(snap) >= 3, 120000);
        const mid = (await api("GET", `/runs/${runId}`)).data;
        await page.reload();
        const at = Date.now();
        const after = await tracker.waitFor("the run after the reload", (snap) => snap.at > at && (Object.keys(snap.agents).length === started.agents.length || snap.verdict), 20000);
        includes(after.hash, runId, "same run after the reload");
        if (!after.verdict) {
          expect(filledCount(after) >= filledCount(before), `no filed section is lost (${filledCount(before)} before, ${filledCount(after)} after)`);
          for (const [agent, state] of Object.entries(before.agents)) expect(STATE_ORDER.indexOf(after.agents[agent]) >= STATE_ORDER.indexOf(state), `${agent} did not go backwards (${state} then ${after.agents[agent]})`);
          const tape = await tracker.waitFor("the earlier tape lines", (snap) => snap.at > at && (snap.tapeLines >= before.tapeLines || snap.verdict), 20000);
          expect(tape.verdict || tape.tapeLines >= before.tapeLines, "the tape reads the earlier lines back");
        }
        console.log(`        (reloaded with ${filledCount(before)} sections filed and the server at seq ${mid.last_seq}, status ${mid.status})`);
        // to the end
        await tracker.waitFor("the filed memo", (snap) => snap.verdict || snap.filedBar, 240000);
        if (await page.$(".filed-bar")) await page.click(".filed-bar button");
        await page.waitForSelector(".verdict");
        detail = (await api("GET", `/runs/${runId}`)).data;
        equal(detail.status, "completed", "the server says the run completed");
        // docket history, from what was seen
        const live = tracker.log.filter((snap) => !snap.verdict && Object.keys(snap.agents).length);
        for (const agent of Object.keys(first.agents)) {
          const seen = [];
          for (const snap of live) if (snap.agents[agent] && seen[seen.length - 1] !== snap.agents[agent]) seen.push(snap.agents[agent]);
          const afterReload = seen.lastIndexOf("pending") > 0 ? seen.slice(seen.lastIndexOf("pending")) : seen;
          expect(afterReload.every((state, index) => index === 0 || STATE_ORDER.indexOf(state) > STATE_ORDER.indexOf(afterReload[index - 1])), `${agent} only moves forward (${seen.join(" > ")})`);
        }
        expect(live.some((snap) => snap.tapeLines > 5), "the tape printed lines while the run was in session");
        const said = [...new Set(tracker.log.map((snap) => snap.said).filter(Boolean))];
        expect(said.some((text) => /filed by/.test(text)), `filings were announced (${said.slice(0, 3).join(" / ")})`);
      } finally {
        await tracker.stop();
      }
    });

    await check("run: the finished memo shows what the server holds (verdict, sections, disclaimer, chart, totals)", async () => {
      expect(detail, "the run above completed");
      await page.goto(`${BASE}/#/runs/${runId}`);
      await page.reload();
      await page.waitForSelector(".verdict");
      const shown = await page.evaluate(() => ({
        word: document.querySelector(".verdict-word").textContent.replace(/\s+/g, " ").trim(),
        steps: [...document.querySelectorAll(".ruler .ruler-step")].map((step) => ({ label: step.textContent.trim(), on: step.classList.contains("is-on") })),
        facts: Object.fromEntries([...document.querySelectorAll(".facts > div")].map((row) => [row.querySelector("dt").textContent.trim(), row.querySelector("dd").textContent.replace(/\s+/g, " ").trim()])),
        notice: document.querySelector(".run-foot .memo-notice").textContent,
        disclaimer: (document.querySelector(".memo > .memo-disclaimer") || {}).textContent || "",
        titles: [...document.querySelectorAll(".memo [id^='h-']")].map((node) => node.textContent.trim()),
        company: (document.querySelector(".run-company") || {}).textContent || "",
      }));
      const word = detail.rating ? LABELS[detail.rating].short : LABELS.none.long;
      equal(shown.word, `${SCALE_NAME}: ${word}`, "the verdict word is the server's rating in this install's vocabulary");
      equal(shown.steps.map((step) => step.label), RATING_SCALE.map((code) => LABELS[code].short), "the ruler");
      equal(shown.steps.filter((step) => step.on).map((step) => step.label), detail.rating ? [LABELS[detail.rating].short] : [], "the marker");
      equal(detail.rating_label, detail.rating ? LABELS[detail.rating].short : LABELS.none.short, "the server's rating_label agrees with meta.display");
      equal(shown.facts["Analysis date"], detail.trade_date, "analysis date");
      includes(shown.notice, "Generated by AI models. Not investment advice.", "memo notice");
      equal(shown.disclaimer, detail.disclaimer, "the report disclaimer is the server's, word for word");
      includes(shown.company, "(fictional)", "the sample company is marked fictional");
      const filled = (await page.evaluate(readRun, SECTION_KEYS)).filled;
      equal(SECTION_KEYS.filter((key) => filled[key]), detail.sections.map((section) => section.key), "every section the server holds is in the memo, and no other");
      equal((await page.$$(".rail .contents a")).length, detail.sections.length, "the section index lists them all");
      // the chart, from GET /api/quotes
      const quotes = (await api("GET", `/quotes/${detail.ticker}`)).data;
      await page.waitForSelector(".chart svg.chart-plot .chart-line");
      expect(quotes.points.length > 20, "the server has prices for the sample ticker");
      includes(await page.$eval(".chart-notes", (node) => node.textContent.replace(/\s+/g, " ")), "Analysis date", "chart notes");
      // totals, on the tape of the finished run
      const totals = await page.$$eval(".tape .totals > div", (rows) => Object.fromEntries(rows.map((row) => [row.querySelector("dt").textContent.trim(), (row.querySelector(".totals-full") || row.querySelector("dd")).textContent.replace(/\s+/g, " ").trim()])));
      equal(Number(totals["Model calls"].replace(/\D/g, "")), detail.stats.llm_calls, "model calls");
      equal(Number(totals["Tool calls"].replace(/\D/g, "")), detail.stats.tool_calls, "tool calls");
      // the record of the finished run, read back from the server
      await page.click(".tape-toggle");
      await page.waitForSelector(".tape-line");
      await page.waitForFunction(() => /\d+ lines/.test(document.querySelector(".tape-count").textContent));
      const lines = await page.$$eval(".tape-line", (nodes) => nodes.map((n) => n.textContent.replace(/\s+/g, " ").trim()));
      expect(lines.some((line) => / TOOL get_\w+ \w+=/.test(line)), `tool calls with arguments are on the tape (${lines.slice(0, 3).join(" | ")})`);
      expect(lines.some((line) => line.includes(` CALL ${detail.rating ? LABELS[detail.rating].short : LABELS.none.short}`)), `the ${NOUN} is on the tape`);
      await shot("live-run-finished");
    });

    await check("run: note and pin are saved by the server; exports come from the server", async () => {
      watch.allow(/Failed to load resource.*\b402\b/);
      await page.goto(`${BASE}/#/runs/${runId}`);
      await page.reload();
      await page.waitForSelector(".verdict");
      // note
      const note = page.locator(".rail .note");
      const words = `Checked by the live test at ${new Date().toISOString().slice(11, 19)}.`;
      await note.locator("textarea").fill(words);
      await note.locator("button[type=submit]").click();
      await page.waitForFunction(() => /Saved/.test(document.querySelector(".rail .note .note-status").textContent), null, { timeout: 10000 });
      equal((await api("GET", `/runs/${runId}`)).data.note, words, "the note on the server");
      // pin
      const pin = page.locator(".run-actions button[aria-pressed]");
      equal(await pin.getAttribute("aria-pressed"), "false", "not pinned yet");
      await pin.click();
      await page.waitForFunction(() => document.querySelector(".run-actions button[aria-pressed]").getAttribute("aria-pressed") === "true");
      equal((await api("GET", `/runs/${runId}`)).data.pinned, true, "pinned on the server");
      await page.reload();
      await page.waitForSelector(".verdict");
      equal(await page.locator(".rail .note textarea").inputValue(), words, "the note is still there after a reload");
      expect(await page.$(".run-kicker .tag:has-text('Pinned')"), "the pinned tag after a reload");
      await page.click(".run-actions button[aria-pressed]");
      await page.waitForFunction(() => document.querySelector(".run-actions button[aria-pressed]").getAttribute("aria-pressed") === "false");
      equal((await api("GET", `/runs/${runId}`)).data.pinned, false, "unpinned on the server");
      // exports
      const save = async (label) => {
        const [download] = await Promise.all([page.waitForEvent("download"), page.click(`.export-group button:has-text("${label}")`)]);
        return { name: download.suggestedFilename(), text: fs.readFileSync(await download.path(), "utf8") };
      };
      const md = await save("Markdown");
      expect(/\.md$/.test(md.name) && md.name.includes(detail.ticker), `markdown file name (${md.name})`);
      expect(md.text.startsWith("<!-- ai-generated: true; generator: Counterthesis "), `the markdown export starts with the AI marker (${md.text.slice(0, 70)})`);
      includes(md.text, `# ${detail.ticker}: decision memo`, "markdown title");
      includes(md.text, words, "the note is in the markdown export");
      for (const section of detail.sections) includes(md.text, `## ${section.title}`, "markdown sections");
      const json = await save("JSON");
      const parsed = JSON.parse(json.text);
      equal([parsed.format, parsed.run.id, parsed.run.sections.length], ["counterthesis.run/v1", runId, detail.sections.length], "json export");
      expect(parsed.ai && parsed.ai.ai_generated === true && typeof parsed.disclaimer === "string" && parsed.disclaimer.length > 100, "json export carries the AI marker and the disclaimer");
      if (meta.license.features.export_html) {
        const htmlFile = await save("HTML");
        expect(/\.html$/.test(htmlFile.name) && /<meta name="ai-generated" content="true">/.test(htmlFile.text), `the HTML export downloads (${htmlFile.name})`);
      } else {
        expect(await page.$(".export-group button:has-text('HTML') .tag:has-text('Pro')"), "the HTML export is marked Pro");
        await page.click(".export-group button:has-text('HTML')");
        await page.waitForSelector(".notices .notice");
        includes(await noticeText(), "Pro", "the HTML export says it needs Pro");
        await clearNotices();
      }
    });

    await check("run: the first-run button runs the whole committee (twelve agents, twelve sections)", async () => {
      if (!noKey) {
        console.log("        (skipped: no first-run state on this install)");
        return;
      }
      await desk();
      await page.click(".first-run button:has-text('Watch a sample analysis')");
      await page.waitForFunction(() => /^#\/runs\/run_[0-9a-f]+/.test(window.location.hash), null, { timeout: 15000 });
      const id = await runIdFromHash();
      created.push(id);
      await page.waitForSelector(".rail .docket");
      await page.waitForFunction(() => document.querySelectorAll(".rail .docket-agent").length === 12, null, { timeout: 15000 });
      const boxes = await page.$$eval(".rail .docket-agents.is-parallel .docket-agent", (nodes) => nodes.map((n) => n.getBoundingClientRect()).map((r) => ({ top: Math.round(r.top), left: Math.round(r.left) })));
      expect(boxes.length === 4 && boxes.every((box) => Math.abs(box.top - boxes[0].top) <= 2), `the four analysts stand side by side (${JSON.stringify(boxes)})`);
      await page.waitForSelector(".verdict, .filed-bar", { timeout: 240000 });
      const full = (await api("GET", `/runs/${id}`)).data;
      equal([full.status, full.agents.length, full.sections.length], ["completed", 12, 12], "the whole committee filed");
    });

    await check("run: cancel asks first, then the server cancels; Run again starts a new run; delete removes it", async () => {
      watch.allow(/Failed to load resource.*\b(404|409)\b/);
      const id = await startFromComposer(SAMPLES[1] || SAMPLES[0]);
      await page.waitForSelector(".rail .docket");
      await page.waitForFunction(() => /In session/.test((document.querySelector(".run-state") || {}).textContent || ""), null, { timeout: 20000 });
      await page.click(".run-actions button:has-text('Cancel run')");
      await page.waitForSelector("dialog[open]");
      includes(await page.$eval("dialog[open]", (node) => node.textContent), "Cancel this run?", "cancel dialog");
      equal(await page.evaluate(() => document.activeElement.textContent.trim()), "Keep running", "the safe choice has focus");
      await page.keyboard.press("Escape");
      await closed("Escape keeps the run");
      equal((await api("GET", `/runs/${id}`)).data.status, "running", "the run is still running on the server");
      await page.click(".run-actions button:has-text('Cancel run')");
      await page.click("dialog[open] .button-primary");
      await page.waitForFunction(() => /Cancelled/.test((document.querySelector(".run-state") || {}).textContent || ""), null, { timeout: 60000 });
      equal((await api("GET", `/runs/${id}`)).data.status, "cancelled", "cancelled on the server");
      includes(await page.$eval(".callout", (node) => node.textContent), "This run was cancelled", "cancelled callout");
      equal(await page.$$eval(".run-actions .button", (nodes) => nodes.map((b) => b.textContent.replace(/\s+/g, " ").trim())), ["Run again", "Delete"], "actions on a cancelled run");
      await shot("live-run-cancelled");
      // run again
      await page.click(".run-actions button:has-text('Run again')");
      await page.waitForFunction((old) => /^#\/runs\/run_[0-9a-f]+/.test(window.location.hash) && !window.location.hash.includes(old), id, { timeout: 15000 });
      const again = await runIdFromHash();
      created.push(again);
      const fresh = (await api("GET", `/runs/${again}`)).data;
      const old = (await api("GET", `/runs/${id}`)).data;
      equal([fresh.ticker, fresh.trade_date, fresh.params.analysts, fresh.params.depth], [old.ticker, old.trade_date, old.params.analysts, old.params.depth], "Run again uses the same ticker, date and settings");
      await page.waitForSelector(".verdict, .filed-bar", { timeout: 240000 });
      if (await page.$(".filed-bar")) await page.click(".filed-bar button");
      await page.waitForSelector(".verdict");
      // delete the finished run
      await page.click(".run-actions button:has-text('Delete')");
      await page.waitForSelector("dialog[open]");
      includes(await page.$eval("dialog[open]", (node) => node.textContent), "cannot be undone", "delete dialog");
      await page.click("dialog[open] button:has-text('Keep it')");
      await closed("Keep it closes the dialog");
      equal((await api("GET", `/runs/${again}`)).status, 200, "the run is still on the server");
      await page.click(".run-actions button:has-text('Delete')");
      await page.click("dialog[open] .button-primary");
      await page.waitForSelector("form.composer", { timeout: 15000 });
      includes(await noticeText(), "was deleted", "the deletion is confirmed");
      equal((await api("GET", `/runs/${again}`)).status, 404, "the run is gone from the server");
      await clearNotices();
      // its address now says so
      await page.goto(`${BASE}/#/runs/${again}`);
      await page.waitForSelector("text=This run is not on file");
      // the cancelled one is deleted from its own screen
      await page.goto(`${BASE}/#/runs/${id}`);
      await page.waitForSelector(".run-actions button:has-text('Delete')");
      await page.click(".run-actions button:has-text('Delete')");
      await page.click("dialog[open] .button-primary");
      await page.waitForSelector("form.composer", { timeout: 15000 });
      equal((await api("GET", `/runs/${id}`)).status, 404, "the cancelled run is gone from the server");
      await clearNotices();
    });

    await check("desk: Load the sample workspace seeds the history; recent calls and History list it", async () => {
      await desk();
      const before = (await api("GET", "/runs?limit=1")).data.total;
      await page.click("button:has-text('Load the sample workspace')");
      await page.waitForSelector(".notices .notice", { timeout: 20000 });
      const said = await noticeText();
      expect(/Sample workspace loaded: \d+ sample runs? added\.|The sample workspace is already loaded\./.test(said), `the notice says what happened (${said})`);
      await clearNotices();
      const after = (await api("GET", "/runs?limit=200")).data;
      expect(after.total >= Math.max(before, 20), `the server now holds the sample history (${before} runs before, ${after.total} after)`);
      await page.waitForFunction(() => document.querySelectorAll(".desk-recent .runs-table tbody tr").length === 8, null, { timeout: 10000 });
      const rows = await page.$$eval(".desk-recent .runs-table tbody tr", (nodes) => nodes.map((row) => [...row.cells].map((cell) => cell.textContent.replace(/\s+/g, " ").trim())));
      expect(rows.every((row) => /Sample/.test(row[0])), "every sample run is labelled Sample");
      const words = new Set([...RATING_SCALE.map((code) => LABELS[code].short), LABELS.none.short, "\u2013"]);
      expect(rows.every((row) => words.has(row[2])), `the calls are worded in this install's vocabulary (${rows.map((row) => row[2]).join(", ")})`);
      includes(await page.$eval(".desk-recent .region-note", (node) => node.textContent.replace(/\s+/g, " ")), `8 of ${after.total}`, "the count beside the heading");
      await shot("live-desk-seeded");
      // a second time: nothing is added twice
      await page.click("button:has-text('Load the sample workspace')");
      await page.waitForSelector(".notices .notice", { timeout: 20000 });
      includes(await noticeText(), "already loaded", "loading it again adds nothing");
      equal((await api("GET", "/runs?limit=1")).data.total, after.total, "the number of runs on the server is unchanged");
      await clearNotices();
      // History
      await page.click(".masthead .nav .nav-link:has-text('History')");
      await page.waitForSelector("h1:has-text('History')");
      await page.waitForSelector(".runs-table tbody tr");
      expect((await page.$$(".runs-table tbody tr")).length >= 20, "History lists the sample runs");
      expect((await fitsWidth(page)).ok, "History does not scroll sideways");
      await shot("live-history");
    });

    await check("history: a seeded memo opens with its verdict; Analyse again carries the ticker to the Desk", async () => {
      const list = (await api("GET", "/runs?limit=200")).data.items;
      const rated = list.find((run) => run.status === "completed" && run.rating && !created.includes(run.id));
      expect(rated, "the sample history has a completed, rated run");
      await page.goto(`${BASE}/#/runs/${rated.id}`);
      await page.waitForSelector(".verdict");
      equal(await page.$eval(".verdict-word", (node) => node.textContent.replace(/\s+/g, " ").trim()), `${SCALE_NAME}: ${LABELS[rated.rating].short}`, "the verdict of a seeded run");
      await page.waitForSelector(".chart svg.chart-plot .chart-line");
      const older = Date.parse(rated.trade_date) < Date.now() - 5 * 86400000;
      if (older) expect(await page.$(".chart-plot .chart-entry"), "an older run has its entry marked on the chart");
      await page.click(".run-actions a:has-text('Analyse again')");
      await page.waitForSelector("form.composer");
      await page.waitForFunction((ticker) => document.querySelector("input[name=ticker]").value === ticker, rated.ticker);
      const unrated = list.find((run) => run.status === "completed" && !run.rating);
      const failed = list.find((run) => run.status === "failed");
      console.log(`        (the sample history has ${list.length} runs; without a ${NOUN}: ${unrated ? "yes" : "none"}; failed: ${failed ? "yes" : "none"})`);
      if (unrated) {
        await page.goto(`${BASE}/#/runs/${unrated.id}`);
        await page.waitForSelector(".verdict");
        equal(await page.$eval(".verdict-word", (node) => node.textContent.replace(/\s+/g, " ").trim()), `${SCALE_NAME}: ${LABELS.none.long}`, "a completed run without a rating");
      }
      if (failed) {
        await page.goto(`${BASE}/#/runs/${failed.id}`);
        await page.waitForSelector(".run-head.is-live .callout");
        includes(await page.$eval(".callout", (node) => node.textContent), failed.error, "the server's error message is shown");
        if (failed.error_code) includes(await page.$eval(".callout code", (node) => node.textContent), failed.error_code, "the error code is shown");
        expect(await page.$(".run-actions button:has-text('Run again')"), "a failed run offers Run again");
      }
    });

    await check("no console errors, no uncaught errors, no policy violations, no requests to another origin", async () => {
      equal(await watch.cspViolations(), [], "policy violations on the last page");
      equal([...new Set(problems)], [], "problems seen during the run");
    });
  } finally {
    await browser.close();
  }

  if (!report.finish()) process.exitCode = 1;
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
