#!/usr/bin/env node
// Browser smoke test of the Desk and the Run screen in static (demo) mode.
//
//   node ct_tests/web/smoke.cjs                # all checks
//   node ct_tests/web/smoke.cjs --speed 8      # faster replay (default 4: about 19 s)
//   node ct_tests/web/smoke.cjs --shots DIR    # also write a few screenshots to DIR
//
// It serves counterthesis/web/ with the server's Content-Security-Policy and
// drives Chromium through it: the shell, the Desk and its composer, a sample
// run from start to filed memo (docket states, every section, the tape, a
// reload in the middle), a finished run, the other end states, small screens,
// the keyboard, a sub-path deployment and the sign-in screen.
//
// Any console error, uncaught error, policy violation or request to another
// origin fails the run. Exit code 0 means every check passed.
"use strict";

const fs = require("fs");
const path = require("path");
const { chromium } = require("playwright");
const { startServer, WEB_ROOT } = require("./serve.cjs");
const { createReport, expect, equal, includes, watchPage, fitsWidth, readRun, sleep } = require("./harness.cjs");

const args = process.argv.slice(2);
const option = (name, fallback) => {
  const index = args.indexOf(`--${name}`);
  return index !== -1 && args[index + 1] ? args[index + 1] : fallback;
};
const SPEED = Number(option("speed", 4));
const SHOTS = option("shots", "");

const FLAGSHIP = "run_a1f3c05b9e21"; // NWR.DEMO, OVERWEIGHT, with recorded events
const FAILED = "run_9a4c7e2b5d80";
const CANCELLED = "run_3f0b5c8e1a62";
const UNRATED = "run_c6e1049a8f3b";
const OLDER = "run_e94a6b1f2d57"; // NWR.DEMO, 2026-12-10: its entry has traded

// What the fixtures say. The words for a rating are a display setting the
// server publishes (API.md, "Rating vocabulary"), so the checks read them from
// the fixture instead of assuming one vocabulary.
const fixture = (name) => JSON.parse(fs.readFileSync(path.join(WEB_ROOT, "demo-data", name), "utf8"));
const META = fixture("meta.json");
const SETTINGS = fixture("settings.json");
const LABELS = META.display.rating_labels; // { BUY: { short, long }, ..., none: { short, long } }
const SCALE_NAME = META.display.scale_name; // "Debate verdict" or "Model rating"
const SCALE_WORDS = ["SELL", "UNDERWEIGHT", "HOLD", "OVERWEIGHT", "BUY"].map((code) => LABELS[code].short);
const NOUN = META.display.rating_vocabulary === "analyst" ? "rating" : "verdict";
const NOUN_TITLE = NOUN[0].toUpperCase() + NOUN.slice(1);
const escapeRegExp = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

const SECTION_KEYS = [
  "market_report", "sentiment_report", "news_report", "fundamentals_report",
  "bull_case", "bear_case", "research_decision", "trader_plan",
  "risk_aggressive", "risk_conservative", "risk_neutral", "final_decision",
];
const AGENTS = [
  "Market", "Sentiment", "News", "Fundamentals", // the analysts, named short in the docket
  "Bull Researcher", "Bear Researcher", "Research Manager", "Trader",
  "Aggressive Analyst", "Conservative Analyst", "Neutral Analyst", "Portfolio Manager",
];
const STATE_ORDER = ["pending", "in_progress", "completed"];

async function main() {
  const report = createReport(`Counterthesis web smoke test (static mode, replay speed ${SPEED})`);
  const { check } = report;
  const server = await startServer({ config: { mode: "static", apiBase: "/api" } });
  const origin = new URL(server.url).origin;
  const browser = await chromium.launch();
  const problems = [];
  if (SHOTS) fs.mkdirSync(SHOTS, { recursive: true });

  const open = async (size, { theme = "light", reducedMotion = "no-preference", label = "", touch = false } = {}) => {
    const context = await browser.newContext({ viewport: size, deviceScaleFactor: 1, colorScheme: theme, reducedMotion, acceptDownloads: true, hasTouch: touch, isMobile: touch });
    const page = await context.newPage();
    const watch = await watchPage(page, origin, problems, label);
    return { context, page, watch };
  };
  const shot = async (page, name) => {
    if (SHOTS) await page.screenshot({ path: path.join(SHOTS, `${name}.png`) });
  };
  // A dialog closes with the next render, not within the click itself.
  const closed = async (page, message) => {
    await page.waitForFunction(() => !document.querySelector("dialog[open]"), null, { timeout: 3000 }).catch(() => {});
    expect(!(await page.$("dialog[open]")), message);
  };
  const noticeText = (page) => page.evaluate(() => [...document.querySelectorAll(".notices .notice")].map((n) => n.textContent.replace(/\s+/g, " ").trim()).join(" | "));
  const clearNotices = async (page) => {
    for (const button of await page.$$(".notices .notice button")) await button.click().catch(() => {});
  };

  try {
    const desk = await open({ width: 1440, height: 900 }, { label: "desktop" });
    const page = desk.page;

    // -- shell ---------------------------------------------------------------
    await check("shell: masthead, navigation, licence pill, footer disclaimer", async () => {
      await page.goto(`${server.url}?speed=${SPEED}#/`);
      await page.waitForSelector(".masthead");
      equal(await page.title(), "Desk \u00b7 Counterthesis", "page title");
      equal(await page.$$eval(".masthead .nav .nav-link", (links) => links.map((a) => a.textContent.trim())), ["Desk", "History", "Track record", "Watchlists", "Settings"], "navigation");
      equal(await page.$eval(".masthead .nav .nav-link[aria-current=page]", (a) => a.textContent.trim()), "Desk", "current navigation item");
      includes(await page.$eval(".masthead .brand", (a) => a.textContent), "Counterthesis", "wordmark");
      expect(await page.$(".masthead .brand svg"), "the brand mark is drawn in the masthead");
      includes(await page.$eval(".masthead-tools .licence-pill", (a) => a.textContent.replace(/\s+/g, " ")), "Trial", "licence pill");
      includes(await page.$eval(".masthead-tools .licence-pill", (a) => a.textContent.replace(/\s+/g, " ")), "14 days left", "licence pill");
      const footer = await page.$eval(".footer", (node) => ({ text: node.textContent, visible: node.getBoundingClientRect().bottom <= window.innerHeight + 1 && node.getBoundingClientRect().height > 0 }));
      includes(footer.text, META.notices.footer, "footer disclaimer");
      includes(footer.text.toLowerCase(), "investment advice", "footer disclaimer");
      expect(footer.visible, "the footer disclaimer is on screen without scrolling");
      includes(await page.$eval(".demo-banner", (node) => node.textContent), "Read-only demo", "demo banner");
      for (const landmark of ["header.masthead", "main#main", "footer.footer", "nav[aria-label=Main]"]) expect(await page.$(landmark), `landmark ${landmark} exists`);
      equal(await page.$$eval("h1", (nodes) => nodes.length), 1, "number of h1 headings");
    });

    await check("shell: the footer opens the full disclaimer in a dialog and gives focus back", async () => {
      await page.click(".footer .footer-more");
      await page.waitForSelector("dialog[open]");
      const dialog = await page.$eval("dialog[open]", (node) => ({ text: node.textContent.replace(/\s+/g, " "), title: node.querySelector("h2").textContent.trim(), labelled: Boolean(node.getAttribute("aria-labelledby") || node.getAttribute("aria-label")) }));
      equal(dialog.title, "Disclaimer", "dialog title");
      expect(dialog.labelled, "the dialog has an accessible name");
      includes(dialog.text, META.notices.disclaimer, "the full disclaimer");
      includes(dialog.text, META.notices.not_affiliated, "the not-affiliated statement");
      includes(dialog.text, META.notices.no_telemetry, "the no-telemetry statement");
      expect(await page.evaluate(() => document.querySelector("dialog[open]").contains(document.activeElement)), "focus moves into the dialog");
      await page.keyboard.press("Escape");
      await page.waitForFunction(() => !document.querySelector("dialog[open]"));
      equal(await page.evaluate(() => document.activeElement.textContent.trim()), "Full disclaimer", "focus returns to the link that opened it");
    });

    await check("shell: theme switch (system, light, dark) is applied and persisted", async () => {
      const choose = async (value) => page.locator(`.masthead-tools .theme-switch input[value=${value}]`).check({ force: true });
      const surface = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
      await choose("light");
      const light = await surface();
      await choose("dark");
      equal(await page.evaluate(() => document.documentElement.getAttribute("data-theme")), "dark", "data-theme");
      const dark = await surface();
      expect(light !== dark, `dark theme changes the page colour (${light} vs ${dark})`);
      await page.reload();
      await page.waitForSelector(".masthead");
      equal(await page.evaluate(() => document.documentElement.getAttribute("data-theme")), "dark", "data-theme after reload");
      expect(await page.locator(".masthead-tools .theme-switch input[value=dark]").isChecked(), "the dark option is still selected after reload");
      await choose("system");
      equal(await page.evaluate(() => document.documentElement.getAttribute("data-theme")), null, "data-theme with system");
      await choose("light");
    });

    await check("shell: other routes, unknown address, focus moves to the new screen", async () => {
      await page.click(".masthead .nav .nav-link:has-text('History')");
      await page.waitForSelector("h1:has-text('History')");
      await page.waitForSelector(".runs-table tbody tr");
      expect((await page.$$(".runs-table tbody tr")).length >= 10, "History lists the sample runs");
      equal(await page.evaluate(() => document.activeElement && document.activeElement.id), "main", "focus after navigation");
      for (const [route, title] of [["#/scorecard", "Track record"], ["#/watchlists", "Watchlists"], ["#/settings", "Settings"]]) {
        await page.goto(`${server.url}?speed=${SPEED}${route}`);
        await page.waitForSelector(`h1:has-text("${title}")`);
      }
      await page.goto(`${server.url}?speed=${SPEED}#/no/such/place`);
      await page.waitForSelector("h1:has-text('Nothing at this address')");
    });

    // -- the Desk ------------------------------------------------------------
    await check("desk: composer fields, defaults and recent calls", async () => {
      await page.goto(`${server.url}?speed=${SPEED}#/`);
      await page.waitForSelector("form.composer");
      const today = await page.evaluate(() => {
        const now = new Date();
        return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
      });
      const date = await page.inputValue("input[name=trade_date]");
      expect(/^\d{4}-\d{2}-\d{2}$/.test(date) && Math.abs(Date.parse(date) - Date.parse(today)) <= 86400000, `the analysis date defaults to today (${date})`);
      equal(await page.$$eval(".depth-choice .segmented-option", (nodes) => nodes.map((n) => n.innerText.replace(/\s+/g, " ").trim())), ["Quick 1 round", "Standard 3 rounds", "Deep 5 rounds"], "depth choices");
      for (const name of ["Quick 1 round", "Standard 3 rounds", "Deep 5 rounds"]) equal(await page.getByRole("radio", { name, exact: true }).count(), 1, `a radio named ${name}`);
      equal(await page.$$eval(".toggle-row .toggle", (nodes) => nodes.map((n) => n.textContent.trim())), ["Market", "Sentiment", "News", "Fundamentals"], "analyst toggles");
      equal(await page.$$eval(".toggle-row .toggle input", (nodes) => nodes.map((n) => n.checked)), ["market", "social", "news", "fundamentals"].map((id) => SETTINGS.defaults.analysts.includes(id)), "analysts on by default follow the saved defaults");
      includes(await page.$eval(".toggle-row", (n) => n.closest(".field, fieldset").textContent), "Sentiment reads public Reddit and StockTwits posts", "the composer says what the sentiment analyst reads");
      expect((await page.$$("select[name=provider] option")).length >= 3, "the provider list comes from meta.providers");
      expect(await page.$("select[name=output_language]"), "memo language picker");
      // every control has an accessible name
      const unnamed = await page.$$eval("form.composer input, form.composer select, form.composer textarea", (nodes) =>
        nodes.filter((n) => !(n.labels && n.labels.length) && !n.getAttribute("aria-label") && !n.getAttribute("aria-labelledby")).map((n) => n.outerHTML.slice(0, 80)));
      equal(unnamed, [], "composer controls without a label");
      // recent calls
      await page.waitForSelector(".desk-recent .runs-table tbody tr");
      equal(await page.$$eval(".desk-recent .runs-table thead th", (nodes) => nodes.map((n) => n.textContent.trim())), ["Ticker", "Analysis date", NOUN_TITLE, "Status", "Cost", "When"], "recent calls columns");
      const rows = await page.$$eval(".desk-recent .runs-table tbody tr", (nodes) => nodes.map((row) => [...row.cells].map((cell) => cell.textContent.replace(/\s+/g, " ").trim())));
      equal(rows.length, 8, "recent calls shown");
      includes(rows[0][0], "NWR.DEMO", "first row ticker");
      includes(rows[0][0], "Sample", "sample runs are labelled");
      equal(rows[0][2], LABELS.OVERWEIGHT.short, "the call is shown as its word");
      equal(rows[0][3], "Completed", "status word");
      expect(rows.some((row) => row[2] === LABELS.none.short), `a completed run without a rating reads ${LABELS.none.short}`);
      expect(rows.some((row) => row[3] === "Failed") && rows.some((row) => row[3] === "Cancelled"), "failed and cancelled runs are listed with their state word");
      expect(rows.some((row) => row[4] === "unknown"), "a run without a cost reads unknown");
      await shot(page, "desk-1440");
    });

    await check("desk: validation errors are placed at their fields", async () => {
      await page.fill("input[name=ticker]", "");
      await page.click("button.composer-submit");
      const empty = await page.evaluate(() => ({ focus: document.activeElement.getAttribute("name"), invalid: document.querySelector("input[name=ticker]").getAttribute("aria-invalid"), error: document.querySelector("input[name=ticker]").closest(".field").querySelector(".field-error").textContent.trim(), described: document.querySelector("input[name=ticker]").getAttribute("aria-describedby") }));
      equal(empty.focus, "ticker", "focus goes to the field with the error");
      equal(empty.invalid, "true", "aria-invalid on the ticker");
      equal(empty.error, "Enter a ticker symbol.", "ticker error");
      expect(await page.evaluate((ids) => ids.split(" ").some((id) => document.getElementById(id) && document.getElementById(id).classList.contains("field-error")), empty.described), "the error is tied to the input with aria-describedby");
      await page.fill("input[name=ticker]", "not a ticker");
      await page.click("button.composer-submit");
      includes(await page.$eval("input[name=ticker] ~ .field-error", (n) => n.textContent), "Enter a ticker symbol such as AAPL", "bad ticker error");
      // a real ticker: the demo says what it can do, at the ticker field
      await page.fill("input[name=ticker]", "AAPL");
      await page.click("button.composer-submit");
      await page.waitForSelector("input[name=ticker] ~ .field-error");
      const refused = await page.$eval("input[name=ticker] ~ .field-error", (n) => n.textContent);
      includes(refused, "This is a read-only demo", "read-only notice");
      includes(refused, "NWR.DEMO", "read-only notice names the sample tickers");
      // analysts: none chosen
      await page.fill("input[name=ticker]", "NWR.DEMO");
      for (const box of await page.$$(".toggle-row .toggle input")) await box.uncheck({ force: true });
      await page.click("button.composer-submit");
      includes(await page.$eval(".toggle-row ~ .field-error", (n) => n.textContent), "Choose at least one analyst", "analysts error");
      for (const box of await page.$$(".toggle-row .toggle input")) await box.check({ force: true });
      // date
      await page.fill("input[name=trade_date]", "2031-01-01");
      await page.click("button.composer-submit");
      includes(await page.$eval("input[name=trade_date] ~ .field-error", (n) => n.textContent), "cannot be in the future", "future date error");
      await page.fill("input[name=trade_date]", "2026-11-03");
      includes(await page.$eval("input[name=trade_date]", (n) => n.closest(".field").querySelector(".field-hint").textContent), "Backdated runs are kept out of the live track record", "backdated warning");
      expect(!(await page.$("input[name=trade_date] ~ .field-error")), "a past date is a warning, not an error");
    });

    await check("desk: cost estimate, model pickers with free-text ids, sample workspace", async () => {
      await page.goto(`${server.url}?speed=${SPEED}#/`);
      await page.reload(); // a fresh composer: the address alone has not changed
      await page.waitForSelector("form.composer");
      includes(await page.$eval(".estimate", (n) => n.textContent), "appears once the ticker and date are filled in", "estimate before input");
      await page.click(".samples .chip:has-text('NWR.DEMO')");
      equal(await page.inputValue("input[name=ticker]"), "NWR.DEMO", "sample chip fills the ticker");
      await page.waitForFunction(() => /No cost/.test(document.querySelector(".estimate").textContent));
      includes(await page.$eval("input[name=ticker]", (n) => n.closest(".field").querySelector(".field-hint").textContent), "(fictional)", "the sample company is marked fictional");
      // free-text model id
      const quick = page.locator(".composer-models .field:has(label:has-text('Quick model'))");
      await quick.locator("select").selectOption("__other__");
      await quick.locator("input[type=text]").fill("my-own-model-1");
      equal(await quick.locator("input[type=text]").inputValue(), "my-own-model-1", "free-text model id");
      const first = await quick.locator("select option").first().getAttribute("value");
      await quick.locator("select").selectOption(first);
      expect((await quick.locator("input[type=text]").count()) === 0, "choosing a listed model removes the free-text box");
      // changing the provider changes the model list
      const before = await quick.locator("select option").allTextContents();
      const providers = await page.$$eval("select[name=provider] option", (nodes) => nodes.map((n) => n.value));
      await page.selectOption("select[name=provider]", providers[1]);
      const after = await quick.locator("select option").allTextContents();
      expect(JSON.stringify(before) !== JSON.stringify(after), "the model list follows the provider");
      // sample workspace: a write, so the demo says it is read-only
      await page.click("button:has-text('Load the sample workspace')");
      await page.waitForSelector(".notices .notice");
      includes(await noticeText(page), "This is a read-only demo", "sample workspace notice");
      await clearNotices(page);
    });

    // -- a sample run, live --------------------------------------------------
    const log = [];
    let polling = true;
    let runHash = "";
    const poller = (async () => {
      while (polling) {
        try {
          const snap = await page.evaluate(readRun, SECTION_KEYS);
          if (runHash && snap.hash.startsWith(runHash) && Object.keys(snap.agents).length) log.push({ at: Date.now(), ...snap });
        } catch (err) {
          /* the page is reloading */
        }
        await sleep(120);
      }
    })();
    const latest = () => log[log.length - 1];
    const waitFor = async (what, test, timeout = 60000) => {
      const until = Date.now() + timeout;
      while (Date.now() < until) {
        const snap = latest();
        if (snap && test(snap)) return snap;
        await sleep(100);
      }
      throw new Error(`timed out waiting for ${what}; last state: ${JSON.stringify(latest() || {}).slice(0, 600)}`);
    };
    const filledCount = (snap) => Object.values(snap.filled).filter(Boolean).length;

    await check("run: a sample analysis starts from the composer and the docket shows it in session", async () => {
      await page.goto(`${server.url}?speed=${SPEED}#/`);
      await page.waitForSelector("form.composer");
      await page.fill("input[name=ticker]", "nwr.demo");
      await page.click("button.composer-submit");
      await page.waitForFunction(() => /^#\/runs\/run_[0-9a-f]{12}$/.test(window.location.hash));
      runHash = await page.evaluate(() => window.location.hash);
      await page.waitForSelector(".rail .docket");
      const first = await waitFor("the docket", (snap) => Object.keys(snap.agents).length === 12, 10000);
      equal(Object.keys(first.agents), AGENTS, "docket agents in order");
      equal(await page.$$eval(".rail .docket-team-name", (nodes) => nodes.map((n) => n.textContent.trim())), ["Analyst Team", "Research Team", "Trading Team", "Risk Management", "Portfolio Management"], "docket teams in order");
      const running = await waitFor("the run to be in session", (snap) => snap.state === "In session" && Object.values(snap.agents).includes("in_progress"), 15000);
      equal(running.kicker, "Analysis in session", "kicker");
      expect(Object.values(running.agents).includes("pending"), "later agents are still pending");
      // the four analysts stand side by side
      const boxes = await page.$$eval(".rail .docket-agents.is-parallel .docket-agent", (nodes) => nodes.map((n) => n.getBoundingClientRect()).map((r) => ({ top: Math.round(r.top), left: Math.round(r.left) })));
      equal(boxes.length, 4, "analysts in the parallel row");
      expect(boxes.every((box) => Math.abs(box.top - boxes[0].top) <= 2) && new Set(boxes.map((box) => box.left)).size === 4, `the four analysts are side by side (${JSON.stringify(boxes)})`);
      // each docket mark has its state as accessible text, not colour alone
      const names = await page.$$eval(".rail .docket-agent svg.mark", (nodes) => nodes.map((n) => n.getAttribute("aria-label")));
      expect(names.every((name) => ["pending", "in session", "filed"].includes(name)), `docket marks carry their state as text (${names.join(", ")})`);
      includes(await noticeText(page), "replays a recorded analysis", "the demo says the run is a recording");
      await clearNotices(page);
      await shot(page, "run-live-early-1440");
    });

    await check("run: the tape is docked, timestamped, follows the newest line and can be left, rejoined and folded", async () => {
      await waitFor("eight tape lines", (snap) => snap.tapeLines >= 8, 30000);
      await page.waitForFunction(() => [...document.querySelectorAll(".tape-line .tape-tag")].some((tag) => tag.textContent === "TOOL"), null, { timeout: 30000 });
      const tape = await page.evaluate(() => {
        const section = document.querySelector(".tape");
        const footer = document.querySelector(".footer").getBoundingClientRect();
        const box = section.getBoundingClientRect();
        const lines = [...document.querySelectorAll(".tape-line")].map((line) => ({ time: line.querySelector(".tape-time").textContent, tag: line.querySelector(".tape-tag").textContent, text: line.querySelector(".tape-text").textContent, ts: line.querySelector(".tape-time").getAttribute("datetime") }));
        const logNode = document.querySelector(".tape-log");
        return { docked: section.classList.contains("is-docked"), gap: Math.round(footer.top - box.bottom), lines, fromEnd: logNode.scrollHeight - logNode.scrollTop - logNode.clientHeight, font: getComputedStyle(logNode).fontFamily };
      });
      expect(tape.docked && Math.abs(tape.gap) <= 1, `the tape is docked directly above the footer (gap ${tape.gap}px)`);
      expect(tape.lines.every((line) => /^\d{2}:\d{2}:\d{2}$/.test(line.time)), "every tape line starts with a time");
      expect(tape.lines.some((line) => line.tag === "TOOL" && /^get_\w+\s+\w+=/.test(line.text)), `tool calls are printed with their arguments (${JSON.stringify(tape.lines.map((l) => `${l.tag} ${l.text.slice(0, 40)}`))})`);
      expect(tape.lines.every((line, index) => index === 0 || line.ts >= tape.lines[index - 1].ts), "the tape is in time order, newest at the bottom");
      expect(!tape.lines.some((line) => line.tag === "STATUS" && /pending$/.test(line.text)), "the tape prints moves, not the agents that are still pending");
      includes(tape.font, "Plex Mono", "tape typeface");
      expect(tape.fromEnd < 28, `the tape follows the newest line (${tape.fromEnd}px from the end)`);
      // the reader scrolls up (once there is enough tape to scroll): the tape stops following
      await waitFor("twenty tape lines", (snap) => snap.tapeLines >= 20, 30000);
      await page.evaluate(() => { document.querySelector(".tape-log").scrollTop = 0; });
      const count = latest().tapeLines;
      await waitFor("more tape lines", (snap) => snap.tapeLines >= count + 3, 30000);
      const left = await page.evaluate(() => ({ top: document.querySelector(".tape-log").scrollTop, jump: !document.querySelector(".tape-jump").disabled }));
      expect(left.top < 4 && left.jump, `the tape stays where the reader put it and offers Jump to latest (${JSON.stringify(left)})`);
      await page.click(".tape-jump");
      const back = await page.evaluate(() => { const node = document.querySelector(".tape-log"); return node.scrollHeight - node.scrollTop - node.clientHeight; });
      expect(back < 28, "Jump to latest returns to the newest line");
      // fold and unfold
      await page.click(".tape-toggle");
      expect(await page.$eval("#tape-body", (node) => node.hidden), "the tape folds");
      expect(/^\d{2}:\d{2}:\d{2}\s+[A-Z]+/.test(await page.$eval(".tape-tail", (node) => node.textContent)), "a folded tape still shows its newest line");
      equal(await page.$eval(".tape-toggle", (node) => node.getAttribute("aria-expanded")), "false", "aria-expanded when folded");
      await page.click(".tape-toggle");
      expect(!(await page.$eval("#tape-body", (node) => node.hidden)), "the tape unfolds");
      // running totals are there, and moving
      const totals = latest().totals;
      equal(Object.keys(totals), ["Model calls", "Tool calls", "Tokens in", "Tokens out", "Cost", "Elapsed"], "running totals");
      expect(Number(totals["Tool calls"].replace(/\D/g, "")) > 0, `tool calls are counted (${totals["Tool calls"]})`);
      expect(/^\d{2}:\d{2}/.test(totals.Elapsed), `elapsed runs as a clock (${totals.Elapsed})`);
    });

    let beforeReload = null;
    await check("run: reloading in the middle resumes the same run where it was", async () => {
      beforeReload = await waitFor("five filed sections", (snap) => filledCount(snap) >= 5, 60000);
      expect(!beforeReload.verdict && beforeReload.state === "In session", "the run is still in session before the reload");
      await page.reload();
      await page.waitForSelector(".rail .docket");
      const at = Date.now();
      const after = await waitFor("the run after the reload", (snap) => snap.at > at && Object.keys(snap.agents).length === 12, 15000);
      equal(after.hash, runHash, "same run after reload");
      equal(after.state, "In session", "still in session after reload");
      expect(filledCount(after) >= filledCount(beforeReload), `no filed section is lost (${filledCount(beforeReload)} before, ${filledCount(after)} after)`);
      for (const [agent, state] of Object.entries(beforeReload.agents)) {
        expect(STATE_ORDER.indexOf(after.agents[agent]) >= STATE_ORDER.indexOf(state), `${agent} did not go backwards (${state} then ${after.agents[agent]})`);
      }
      // the tape reads the earlier lines back, then carries on
      const tape = await waitFor("the earlier tape lines", (snap) => snap.at > at && snap.tapeLines >= beforeReload.tapeLines, 15000);
      expect(tape.tapeLines >= beforeReload.tapeLines, "the tape has the lines from before the reload");
      const order = await page.$$eval(".tape-line .tape-time", (nodes) => nodes.map((n) => n.getAttribute("datetime")));
      expect(order.every((ts, index) => index === 0 || ts >= order[index - 1]), "the tape is still in time order after the reload");
      expect(Number(tape.totals["Tool calls"].replace(/\D/g, "")) >= Number(beforeReload.totals["Tool calls"].replace(/\D/g, "")), "the running totals carry on");
    });

    await check("run: cancel asks first, and the demo refuses the write politely", async () => {
      await page.click(".run-actions button:has-text('Cancel run')");
      await page.waitForSelector("dialog[open]");
      includes(await page.$eval("dialog[open]", (node) => node.textContent), "Cancel this run?", "cancel dialog");
      equal(await page.evaluate(() => document.activeElement.textContent.trim()), "Keep running", "the safe choice has focus");
      await page.keyboard.press("Escape");
      await page.waitForFunction(() => !document.querySelector("dialog[open]"));
      equal(await page.evaluate(() => document.activeElement.textContent.replace(/\s+/g, " ").trim()), "Cancel run", "focus returns to the button that opened the dialog");
      await page.click(".run-actions button:has-text('Cancel run')");
      await page.click("dialog[open] .button-primary");
      await page.waitForSelector(".notices .notice");
      includes(await noticeText(page), "This is a read-only demo", "cancel in the demo");
      await closed(page, "the dialog closes");
      await clearNotices(page);
      equal(latest().state, "In session", "the run carries on");
    });

    await check("run: every agent goes pending, in session, filed; sections arrive in committee order; the memo is filed", async () => {
      // Read further down, so the finished memo does not replace the page by itself.
      await page.evaluate(() => window.scrollTo(0, 420));
      const done = await waitFor("the memo to be filed", (snap) => snap.filedBar, 120000);
      await shot(page, "run-live-filed-bar-1440");
      equal(Object.values(done.agents), AGENTS.map(() => "completed"), "all twelve agents filed");
      equal(Object.values(done.filled), SECTION_KEYS.map(() => true), "all twelve sections have text");
      // histories
      const seen = Object.fromEntries(AGENTS.map((agent) => [agent, []]));
      for (const snap of log) {
        for (const agent of AGENTS) {
          const state = snap.agents[agent];
          const list = seen[agent];
          if (state && list[list.length - 1] !== state) list.push(state);
        }
      }
      for (const agent of AGENTS) {
        const list = seen[agent];
        expect(list.every((state, index) => index === 0 || STATE_ORDER.indexOf(state) > STATE_ORDER.indexOf(list[index - 1])), `${agent} only moves forward (${list.join(" > ")})`);
        equal(list[list.length - 1], "completed", `${agent} ends filed`);
        expect(list.includes("in_progress"), `${agent} was seen in session (${list.join(" > ")})`);
      }
      expect(log.some((snap) => ["Market", "Sentiment", "News", "Fundamentals"].every((agent) => snap.agents[agent] === "in_progress")), "the four analysts were in session at the same time");
      // order of filing: analysts, debate, verdict, plan, risk, decision
      const firstSeen = {};
      log.forEach((snap, index) => {
        for (const key of SECTION_KEYS) if (snap.filled[key] && firstSeen[key] === undefined) firstSeen[key] = index;
      });
      const stage = (keys) => ({ first: Math.min(...keys.map((key) => firstSeen[key])), last: Math.max(...keys.map((key) => firstSeen[key])) });
      const stages = [stage(SECTION_KEYS.slice(0, 4)), stage(["bull_case", "bear_case"]), stage(["research_decision"]), stage(["trader_plan"]), stage(SECTION_KEYS.slice(8, 11)), stage(["final_decision"])];
      for (let i = 1; i < stages.length; i += 1) expect(stages[i].first >= stages[i - 1].last, `stage ${i + 1} files after stage ${i} (${JSON.stringify(stages)})`);
      // what a screen reader was told
      const said = [...new Set(log.map((snap) => snap.said).filter(Boolean))];
      expect(said.some((text) => /filed by/.test(text)), `filings are announced (${said.slice(0, 4).join(" / ")})`);
      expect(said.some((text) => text.includes(`The ${NOUN} is ${LABELS.OVERWEIGHT.short}`) || /The analysis is complete/.test(text)), `the end is announced (${said.slice(-3).join(" / ")})`);
      expect(await page.$(".run p.visually-hidden[role=status][aria-live=polite]"), "run progress has a polite live region");
      // the reader was not moved
      expect(done.scrollY >= 300, `the page stayed where the reader was (${done.scrollY})`);
      includes(await page.$eval(".filed-bar", (node) => node.textContent), "The memo is filed", "filed bar");
      includes(await page.$eval(".filed-bar", (node) => node.textContent), `${SCALE_NAME}: ${LABELS.OVERWEIGHT.short}`, `filed bar names the ${NOUN}`);
      await page.click(".filed-bar button");
      await page.waitForSelector(".verdict");
      equal(await page.evaluate(() => Math.round(window.scrollY)), 0, "the finished memo opens at its head");
    });
    polling = false;
    await poller;

    const checkVerdict = async (code, target = page) => {
      const word = LABELS[code].short;
      const verdict = await target.evaluate(() => ({
        word: document.querySelector(".verdict-word").textContent.replace(/\s+/g, " ").trim(),
        steps: [...document.querySelectorAll(".ruler .ruler-step")].map((step) => ({ label: step.textContent.trim(), on: step.classList.contains("is-on"), current: step.getAttribute("aria-current") })),
        size: parseFloat(getComputedStyle(document.querySelector(".verdict-word")).fontSize),
        body: parseFloat(getComputedStyle(document.body).fontSize),
        facts: Object.fromEntries([...document.querySelectorAll(".facts > div")].map((row) => [row.querySelector("dt").textContent.trim(), row.querySelector("dd").textContent.replace(/\s+/g, " ").trim()])),
        ticker: document.querySelector(".run-ticker").textContent.trim(),
        company: (document.querySelector(".run-company") || {}).textContent,
        notice: document.querySelector(".run-foot .memo-notice").textContent,
        memoNotice: document.querySelector(".memo > .memo-notice").textContent,
        memoDisclaimer: (document.querySelector(".memo > .memo-disclaimer") || {}).textContent || "",
        long: (document.querySelector(".verdict-long") || {}).textContent || "",
        scaleLabel: document.querySelector(".verdict > .label").textContent.trim(),
        scaleNote: document.querySelector(".verdict .scale-note").textContent.replace(/\s+/g, " "),
        footer: document.querySelector(".footer").textContent,
      }));
      equal(verdict.word, `${SCALE_NAME}: ${word}`, "verdict word");
      equal(verdict.scaleLabel, SCALE_NAME, "the scale is named above the word");
      if (LABELS[code].long !== word) equal(verdict.long, LABELS[code].long, "the long form under the word");
      includes(verdict.scaleNote, "not a recommendation to buy, sell or hold", "the scale is explained as a model opinion");
      equal(verdict.steps.map((step) => step.label), SCALE_WORDS, "the five-step ruler");
      equal(verdict.steps.filter((step) => step.on).map((step) => step.label), [word], "the marker on the ruler");
      equal(verdict.steps.filter((step) => step.current === "true").map((step) => step.label), [word], "aria-current on the ruler");
      expect(verdict.size >= verdict.body * 2.2, `the ${NOUN} is set large (${verdict.size}px against ${verdict.body}px body)`);
      return verdict;
    };

    await check("run: the verdict heads the finished memo", async () => {
      const verdict = await checkVerdict("OVERWEIGHT");
      equal(verdict.ticker, "NWR.DEMO", "ticker");
      includes(verdict.company, "(fictional)", "company marked fictional");
      for (const fact of ["Analysis date", "Models", "Depth", "Elapsed", "Cost"]) expect(verdict.facts[fact], `the verdict states the ${fact.toLowerCase()} (${JSON.stringify(verdict.facts)})`);
      includes(verdict.facts.Cost, "$0.00", "cost");
      includes(verdict.notice, "Generated by AI models. Not investment advice.", "memo notice at the head");
      includes(verdict.notice, "Sample run", "sample label at the head");
      includes(verdict.memoNotice, "Generated by AI models. Not investment advice.", "memo notice at the foot of the memo");
      includes(verdict.memoDisclaimer, "AI-generated research, not investment advice", "the report disclaimer closes the memo");
      includes(verdict.footer, META.notices.footer, "footer disclaimer");
      // decision first, then the record
      equal(await page.$$eval(".memo .memo-part-head", (nodes) => nodes.map((n) => [...n.children].map((child) => child.textContent.trim()).join(" "))), ["Decision", "I Analyst Team", "II Research Team", "III Trading Team", "IV Risk Management"], "parts of the filed memo");
      const filled = (await page.evaluate(readRun, SECTION_KEYS)).filled;
      equal(Object.values(filled), SECTION_KEYS.map(() => true), "all twelve sections are in the filed memo");
      equal((await page.$$(".rail .contents a")).length, 12, "the section index lists twelve sections");
      await shot(page, "run-replayed-finished-1440");
    });

    // -- a finished run --------------------------------------------------------
    await check("finished run: verdict, section index, deep link to a section", async () => {
      await page.goto(`${server.url}?speed=${SPEED}#/runs/${FLAGSHIP}`);
      await page.waitForSelector(".verdict");
      const verdict = await checkVerdict("OVERWEIGHT");
      equal(verdict.facts["Analysis date"], "2026-12-17", "analysis date");
      includes(verdict.facts.Models, "recorded sample", "models of a sample run");
      equal(await page.title(), "NWR.DEMO 2026-12-17 \u00b7 Counterthesis", "page title");
      expect(await page.$(".run-kicker .tag:has-text('Sample')"), "sample tag");
      expect(await page.$(".run-kicker .tag:has-text('Pinned')"), "pinned tag");
      // memo typography: the memo is serif, at a reading measure
      const type = await page.evaluate(() => {
        const prose = document.querySelector("#s-final_decision .prose p");
        return { font: getComputedStyle(prose).fontFamily, width: Math.round(prose.getBoundingClientRect().width), size: parseFloat(getComputedStyle(prose).fontSize) };
      });
      includes(type.font, "Plex Serif", "memo typeface");
      expect(type.width / type.size <= 46, `the memo keeps a reading measure (${type.width}px at ${type.size}px)`);
      // the index jumps to a section and marks it
      await page.click(".rail .contents a:has-text('Bear Case')");
      await page.waitForFunction(() => /s=bear_case/.test(window.location.hash));
      await page.waitForFunction(() => {
        const top = document.getElementById("s-bear_case").getBoundingClientRect().top;
        return top >= 0 && top < window.innerHeight * 0.5;
      });
      equal(await page.evaluate(() => document.activeElement.id), "h-bear_case", "focus moves to the section heading");
      await page.waitForFunction(() => { const link = document.querySelector(".rail .contents a[aria-current=location]"); return link && /Bull Case|Bear Case/.test(link.textContent); });
      // a link to one section opens there
      await page.goto(`${server.url}?speed=${SPEED}#/runs/${FLAGSHIP}?s=trader_plan`);
      await page.reload();
      await page.waitForSelector("#s-trader_plan");
      await page.waitForFunction(() => {
        const top = document.getElementById("s-trader_plan").getBoundingClientRect().top;
        return top >= 0 && top < window.innerHeight * 0.5;
      });
    });

    await check("finished run: the spread sets thesis and counterthesis side by side, with rounds", async () => {
      await page.goto(`${server.url}?speed=${SPEED}#/runs/${FLAGSHIP}`);
      await page.waitForSelector(".spread.voices-2");
      const debate = await page.evaluate(() => {
        const spread = document.querySelector(".spread.voices-2");
        const heads = [...spread.querySelectorAll(".spread-head")].map((head) => ({ title: head.querySelector(".spread-title").textContent.trim(), box: head.getBoundingClientRect() }));
        return {
          titles: heads.map((head) => head.title),
          sameRow: Math.abs(heads[0].box.top - heads[1].box.top) <= 2 && heads[1].box.left > heads[0].box.right - 2,
          rounds: [...spread.querySelectorAll(".round-mark")].map((node) => node.textContent.trim()),
          turns: spread.querySelectorAll(".turn:not(.is-empty)").length,
          switchShown: getComputedStyle(spread.querySelector(".spread-switch")).display !== "none",
        };
      });
      equal(debate.titles, ["Thesis", "Counterthesis"], "the two voices");
      expect(debate.sameRow, "thesis and counterthesis face each other");
      expect(debate.rounds.length >= 1 && debate.rounds[0] === "Round 1", `rounds are marked (${debate.rounds.join(", ")})`);
      equal(debate.turns, debate.rounds.length * 2, "a turn for each voice in each round");
      expect(!debate.switchShown, "no voice switch while the columns fit");
      const risk = await page.evaluate(() => {
        const spread = document.querySelector(".spread.voices-3");
        const heads = [...spread.querySelectorAll(".spread-head")].map((head) => ({ title: head.querySelector(".spread-title").textContent.trim(), box: head.getBoundingClientRect() }));
        return { titles: heads.map((head) => head.title), sameRow: heads.every((head) => Math.abs(head.box.top - heads[0].box.top) <= 2) && new Set(heads.map((head) => Math.round(head.box.left))).size === 3 };
      });
      equal(risk.titles, ["Aggressive", "Conservative", "Neutral"], "the three risk voices");
      expect(risk.sameRow, "the risk voices form a three-column spread");
    });

    await check("finished run: price chart with the entry marked, readable by keyboard and as a table", async () => {
      await page.waitForSelector(".chart svg.chart-plot");
      const chart = await page.evaluate(() => ({
        line: document.querySelector(".chart-plot .chart-line").getAttribute("d").length,
        entry: Boolean(document.querySelector(".chart-plot .chart-entry")),
        reference: Boolean(document.querySelector(".chart-plot .chart-reference")),
        notes: document.querySelector(".chart-notes").textContent.replace(/\s+/g, " "),
        role: document.querySelector(".chart-plot").getAttribute("role"),
        value: document.querySelector(".chart-plot").getAttribute("aria-valuetext"),
      }));
      expect(chart.line > 100, "the price line is drawn");
      expect(chart.reference, "the analysis date is marked");
      includes(chart.notes, "Analysis date 2026-12-17", "chart notes");
      // the flagship run was made on the last session of the sample prices: its entry has not traded
      expect(!chart.entry, "no entry mark before the entry has traded");
      includes(chart.notes, "It has not traded yet", "chart notes say the entry has not traded");
      await page.focus(".chart-plot");
      await page.keyboard.press("ArrowLeft");
      await page.keyboard.press("ArrowLeft");
      const moved = await page.$eval(".chart-plot", (node) => node.getAttribute("aria-valuetext"));
      expect(moved !== chart.value && /^\d{4}-\d{2}-\d{2}, close /.test(moved), `arrow keys read the chart day by day (${chart.value} then ${moved})`);
      includes(await page.$eval(".chart-readout", (node) => node.textContent), moved.slice(0, 10), "the readout follows the cursor");
      await page.click(".chart-table summary");
      expect((await page.$$(".chart-table tbody tr")).length >= 20, "the prices are also given as a table");
      // an older run: the entry, the first close after the analysis date, is marked
      await page.goto(`${server.url}?speed=${SPEED}#/runs/${OLDER}`);
      await page.waitForSelector(".chart svg.chart-plot .chart-entry");
      const older = await page.evaluate(() => ({ reference: Boolean(document.querySelector(".chart-plot .chart-reference")), notes: document.querySelector(".chart-notes").textContent.replace(/\s+/g, " ") }));
      expect(older.reference, "the analysis date is marked on the older run");
      expect(/Entry \d+\.\d{2} on 2026-12-11, the first close after the analysis date/.test(older.notes), `chart notes give the entry close and date (${older.notes})`);
      await page.goto(`${server.url}?speed=${SPEED}#/runs/${FLAGSHIP}`);
      await page.waitForSelector(".verdict");
    });

    await check("finished run: the tape is folded and loads the record on request", async () => {
      const tape = page.locator(".tape.is-filed");
      await tape.scrollIntoViewIfNeeded();
      equal(await page.$eval(".tape-toggle", (node) => node.getAttribute("aria-expanded")), "false", "the tape of a finished run starts folded");
      await page.click(".tape-toggle");
      await page.waitForSelector(".tape-line");
      await page.waitForFunction(() => /\d+ lines/.test(document.querySelector(".tape-count").textContent));
      const lines = await page.$$eval(".tape-line", (nodes) => nodes.map((n) => n.textContent.replace(/\s+/g, " ").trim()));
      expect(lines.length >= 100, `the whole record is on the tape (${lines.length} lines)`);
      expect(lines.some((line) => /TOOL get_stock_data symbol=NWR\.DEMO/.test(line)), "tool calls with arguments");
      expect(lines.some((line) => new RegExp(`CALL ${escapeRegExp(LABELS.OVERWEIGHT.short)}`).test(line)), `the ${NOUN} is on the tape (${lines.filter((line) => / CALL /.test(line)).join(" | ")})`);
      // selected and copied, the tape reads as it does on screen
      const copied = await page.evaluate(() => {
        const lines = [...document.querySelectorAll(".tape-line")].slice(0, 12);
        const range = document.createRange();
        range.setStartBefore(lines[0]);
        range.setEndAfter(lines[lines.length - 1]);
        const selection = window.getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        const text = selection.toString();
        selection.removeAllRanges();
        return text.replace(/\n$/, "").split("\n");
      });
      equal(copied.length, 12, "copied lines");
      expect(copied.every((line) => /^\d{2}:\d{2}:\d{2} {2}[A-Z]+ {2}\S/.test(line)), `a copied line is "time  TAG  text" (${JSON.stringify(copied.slice(0, 3))})`);
      // wrap lines is a toggle that is remembered
      await page.click(".tape-mid button:has-text('Wrap lines')");
      expect(await page.$eval(".tape-log", (node) => node.classList.contains("is-wrapped")), "lines wrap on request");
      await page.click(".tape-mid button:has-text('Wrap lines')");
    });

    await check("finished run: note, pin and delete are refused politely in the demo; exports download", async () => {
      await page.evaluate(() => window.scrollTo(0, 0));
      // note
      const note = page.locator(".rail .note");
      await note.locator("textarea").fill("Checked against my own model.");
      includes(await note.locator(".note-status").textContent(), "Not saved yet", "note status while editing");
      await note.locator("button[type=submit]").click();
      await page.waitForFunction(() => /read-only demo/.test(document.querySelector(".rail .note .note-status").textContent));
      // pin
      equal(await page.$eval(".run-actions button[aria-pressed]", (node) => node.getAttribute("aria-pressed")), "true", "pin state");
      await page.click(".run-actions button[aria-pressed]");
      await page.waitForSelector(".notices .notice");
      includes(await noticeText(page), "This is a read-only demo", "pin in the demo");
      await clearNotices(page);
      // exports
      const save = async (label) => {
        const [download] = await Promise.all([page.waitForEvent("download"), page.click(`.export-group button:has-text("${label}")`)]);
        const file = await download.path();
        return { name: download.suggestedFilename(), text: fs.readFileSync(file, "utf8") };
      };
      const md = await save("Markdown");
      expect(/^counterthesis-NWR\.DEMO-2026-12-17.*\.md$/.test(md.name), `markdown file name (${md.name})`);
      expect(md.text.startsWith("<!-- ai-generated: true; generator: Counterthesis "), `the markdown export starts with the AI marker (${md.text.slice(0, 80)})`);
      includes(md.text, "# NWR.DEMO: decision memo", "markdown export title");
      includes(md.text, `**${SCALE_NAME}:** ${LABELS.OVERWEIGHT.short}`, `markdown export states the ${NOUN}`);
      includes(md.text, `> ${META.notices.disclaimer}`, "markdown export carries the disclaimer");
      includes(md.text.trimEnd().split("\n").pop(), "AI-generated research, not investment advice", "markdown export ends with the report disclaimer");
      for (const title of ["Market & Technicals", "Bull Case", "Bear Case", "Trader Plan", "Portfolio Manager Decision", "Cost and usage"]) includes(md.text, `## ${title}`, "markdown export sections");
      const json = await save("JSON");
      expect(/\.json$/.test(json.name), `json file name (${json.name})`);
      const parsed = JSON.parse(json.text);
      equal(parsed.format, "counterthesis.run/v1", "json export format");
      equal([parsed.run.id, parsed.run.ticker, parsed.run.rating, parsed.run.rating_label, parsed.run.sections.length], [FLAGSHIP, "NWR.DEMO", "OVERWEIGHT", LABELS.OVERWEIGHT.short, 12], "json export run");
      expect(parsed.ai && parsed.ai.ai_generated === true, "json export carries the AI marker");
      includes(parsed.disclaimer, "AI-generated research, not investment advice", "json export carries the report disclaimer");
      expect(await page.$(".export-group button:has-text('HTML') .tag:has-text('Pro')"), "the HTML export is marked Pro");
      await page.click(".export-group button:has-text('HTML')");
      await page.waitForSelector(".notices .notice");
      includes(await noticeText(page), "HTML memo", "html export in the demo");
      await clearNotices(page);
      // delete
      await page.click(".run-actions button:has-text('Delete')");
      await page.waitForSelector("dialog[open]");
      includes(await page.$eval("dialog[open]", (node) => node.textContent), "cannot be undone", "delete dialog");
      await page.click("dialog[open] button:has-text('Keep it')");
      await closed(page, "Keep it closes the dialog");
      await page.click(".run-actions button:has-text('Delete')");
      await page.click("dialog[open] .button-primary");
      await page.waitForSelector(".notices .notice");
      includes(await noticeText(page), "This is a read-only demo", "delete in the demo");
      await clearNotices(page);
      expect(await page.$(".verdict"), "the run is still there");
      // analyse again goes back to the Desk with the ticker filled in
      await page.click(".run-actions a:has-text('Analyse again')");
      await page.waitForSelector("form.composer");
      await page.waitForFunction(() => document.querySelector("input[name=ticker]").value === "NWR.DEMO");
    });

    // -- other end states ----------------------------------------------------
    await check("run states: failed, cancelled, no rating, missing", async () => {
      await page.goto(`${server.url}?speed=${SPEED}#/runs/${FAILED}`);
      await page.waitForSelector(".run-head.is-live .callout");
      const failed = await page.evaluate(() => ({ kicker: document.querySelector(".run-kicker .label").textContent, state: document.querySelector(".run-state").textContent.trim(), callout: document.querySelector(".callout").textContent.replace(/\s+/g, " "), code: (document.querySelector(".callout code") || {}).textContent, actions: [...document.querySelectorAll(".run-actions .button")].map((b) => b.textContent.replace(/\s+/g, " ").trim()), verdict: Boolean(document.querySelector(".verdict")) }));
      equal(failed.kicker, "Analysis failed", "failed kicker");
      equal(failed.state, "Failed", "failed state word");
      includes(failed.callout, "This run failed before a memo was filed", "failed callout");
      expect(failed.code && failed.code.length > 2, `the error code is shown (${failed.code})`);
      equal(failed.actions, ["Run again", "Delete"], "actions on a failed run");
      expect(!failed.verdict, "a failed run has no verdict");
      await shot(page, "run-failed-1440");
      await page.click(".run-actions button:has-text('Run again')");
      await page.waitForFunction((id) => /^#\/runs\/run_/.test(window.location.hash) && !window.location.hash.includes(id), FAILED);
      // the new run, once it has replaced the failed one on screen
      await page.waitForFunction(() => {
        const state = document.querySelector(".run-state");
        return Boolean(state && /Queued|In session/.test(state.textContent) && document.querySelector(".run-ticker") && document.querySelector(".rail .docket"));
      });
      equal(await page.$eval(".run-ticker", (node) => node.textContent.trim()), "NWR.DEMO", "Run again starts a run for the same ticker");

      await page.goto(`${server.url}?speed=${SPEED}#/runs/${CANCELLED}`);
      await page.waitForSelector(".run-head.is-live .callout");
      const cancelled = await page.evaluate(() => ({ state: document.querySelector(".run-state").textContent.trim(), callout: document.querySelector(".callout").textContent.replace(/\s+/g, " "), cost: [...document.querySelectorAll(".tape .totals > div")].map((row) => row.textContent.replace(/\s+/g, " ").trim()).find((row) => row.startsWith("Cost")), actions: [...document.querySelectorAll(".run-actions .button")].map((b) => b.textContent.replace(/\s+/g, " ").trim()) }));
      equal(cancelled.state, "Cancelled", "cancelled state word");
      includes(cancelled.callout, "This run was cancelled", "cancelled callout");
      includes(cancelled.cost, "cost unknown", "a run without a price reads cost unknown");
      equal(cancelled.actions, ["Run again", "Delete"], "actions on a cancelled run");

      await page.goto(`${server.url}?speed=${SPEED}#/runs/${UNRATED}`);
      await page.waitForSelector(".verdict");
      const unrated = await page.evaluate(() => ({ word: document.querySelector(".verdict-word").textContent.replace(/\s+/g, " ").trim(), on: document.querySelectorAll(".ruler .is-on").length, steps: document.querySelectorAll(".ruler .ruler-step").length }));
      equal(unrated.word, `${SCALE_NAME}: ${LABELS.none.long}`, "a completed run without a rating");
      equal([unrated.steps, unrated.on], [5, 0], "the ruler is shown without a marker");
      await shot(page, "run-norating-1440");

      const allowed = /Failed to load resource.*404/;
      desk.watch.allow(allowed);
      await page.goto(`${server.url}?speed=${SPEED}#/runs/run_000000000000`);
      await page.waitForSelector("text=This run is not on file");
      expect(await page.$("a:has-text('Open History')"), "a missing run offers the way to History");
      await sleep(200);
      desk.watch.disallow(allowed);
    });

    // -- untrusted text --------------------------------------------------------
    await check("markdown: agent text is sanitised (no scripts, styles, forms, remote images; links open safely)", async () => {
      await page.goto(`${server.url}#/`);
      await page.waitForSelector(".masthead");
      const result = await page.evaluate(async () => {
        const { renderMarkdown } = await import(new URL("js/markdown.js", document.baseURI).href);
        // One block each, so that every line is parsed on its own terms.
        const hostile = [
          "# Title",
          "<script>window.__pwned = 1</script>",
          "<img src=x onerror=\"window.__pwned = 2\">",
          "<style>body { display: none }</style>",
          "<form action=\"https://evil.example/\"><input name=q><button>go</button></form>",
          "<iframe src=\"https://evil.example/\"></iframe>",
          "<p style=\"position:fixed;inset:0\" onclick=\"window.__pwned = 3\" class=\"masthead\" id=\"main\">styled</p>",
          "Some <b onmouseover=\"window.__pwned = 4\">bold</b> text and <svg onload=\"window.__pwned = 6\"></svg> inline.",
          "[a link](https://example.com/report) and [bad](javascript:window.__pwned=5) and [data](data:text/html;base64,PHNjcmlwdD4xPC9zY3JpcHQ+) and [mail](mailto:desk@example.com)",
          "![remote](https://evil.example/pixel.png) ![inline](data:image/png;base64,iVBORw0KGgo=) ![svg](data:image/svg+xml;base64,PHN2Zz48L3N2Zz4=)",
          "<a href=\"https://example.com\" target=\"_self\" rel=\"opener\">raw anchor</a>",
          "| Measure | Value |\n| --- | --- |\n| Revenue | 1,420 |\n| Margin | 12.5% |",
          "- [ ] task",
        ].join("\n\n");
        const host = document.createElement("div");
        host.append(renderMarkdown(hostile, { baseLevel: 4 }));
        document.body.append(host);
        await new Promise((resolve) => setTimeout(resolve, 150));
        const out = {
          pwned: window.__pwned || 0,
          tags: [...new Set([...host.querySelectorAll("*")].map((n) => n.tagName.toLowerCase()))].sort(),
          attrs: [...new Set([...host.querySelectorAll("*")].flatMap((n) => [...n.attributes].map((a) => a.name)))].sort(),
          links: [...host.querySelectorAll("a")].map((a) => ({ href: a.getAttribute("href"), target: a.target, rel: a.rel })),
          images: [...host.querySelectorAll("img")].map((img) => img.getAttribute("src").slice(0, 22)),
          omitted: [...host.querySelectorAll(".prose-omitted")].map((node) => node.textContent),
          text: host.textContent,
          tableWrapped: [...host.querySelectorAll("table")].every((table) => table.parentElement.classList.contains("table-scroll")),
          numeric: [...host.querySelectorAll("td.num, th.num")].length,
          headings: [...host.querySelectorAll("h1,h2,h3,h4,h5,h6")].map((h) => h.tagName),
          inputs: host.querySelectorAll("input, button, select, textarea, form").length,
        };
        host.remove();
        return out;
      });
      equal(result.pwned, 0, "no script ran");
      for (const tag of ["script", "style", "form", "input", "button", "iframe", "object", "embed", "svg"]) expect(!result.tags.includes(tag), `no <${tag}> survives (${result.tags.join(", ")})`);
      for (const attr of result.attrs) expect(["href", "target", "rel", "src", "alt", "class", "title", "align", "loading", "decoding"].includes(attr), `unexpected attribute ${attr}`);
      expect(!result.attrs.some((attr) => attr.startsWith("on") || attr === "style" || attr === "id"), `no handlers, styles or ids (${result.attrs.join(", ")})`);
      equal(result.links.map((link) => link.href), ["https://example.com/report", "mailto:desk@example.com"], "only http(s) and mailto links survive");
      expect(result.links.every((link) => link.target === "_blank" && ["noopener", "noreferrer", "nofollow"].every((word) => link.rel.split(" ").includes(word))), `links open in a new tab with noopener noreferrer nofollow (${JSON.stringify(result.links)})`);
      equal(result.images, ["data:image/png;base64,"], "only inline bitmaps survive as images");
      equal(result.omitted.length, 2, "the remote image and the SVG image are replaced by a note");
      includes(result.text, "<script>window.__pwned = 1</script>", "raw HTML is shown as text, not run");
      includes(result.text, "raw anchor", "a raw anchor is shown as text");
      expect(result.tableWrapped, "tables scroll inside their own container");
      expect(result.numeric >= 2, "figure columns are marked for tabular alignment");
      equal(result.headings, ["H4"], "headings are shifted into the page outline");
      equal(result.inputs, 0, "no form controls");
    });

    await check("formatting helpers: money, tokens, durations, dates", async () => {
      const out = await page.evaluate(async () => {
        const f = await import(new URL("js/format.js", document.baseURI).href);
        return {
          money: [f.money(0), f.money(0.0412), f.money(1.5), f.money(1234.5), f.money(null), f.money(undefined)],
          range: [f.moneyRange(0.0505, 0.2523), f.moneyRange(null, null)],
          int: [f.int(1234567), f.int(0)],
          compact: [f.compact(950), f.compact(15300), f.compact(2400000)],
          duration: [f.duration(0), f.duration(42), f.duration(185), f.duration(3725)],
          clock: [f.clock(0), f.clock(75), f.clock(3725)],
          iso: [f.isISODate("2026-12-17"), f.isISODate("2026-02-30"), f.isISODate("17/12/2026")],
          backdated: [f.isBackdated("2026-12-17", new Date("2026-12-18T10:00:00Z")), f.isBackdated("2026-11-01", new Date("2026-12-18T10:00:00Z"))],
          words: [f.listWords(["a"]), f.listWords(["a", "b"]), f.listWords(["a", "b", "c"])],
          rounds: [f.rounds(1), f.rounds(3)],
          plural: [f.plural(1, "day", "days"), f.plural(14, "day", "days")],
        };
      });
      equal(out.money.slice(0, 4), ["$0.00", "$0.04", "$1.50", "$1,234.50"], "money");
      equal(out.money.slice(4), [null, null], "money without a value");
      equal(out.range[1], null, "money range without values");
      expect(/^\$0\.05\s?(to|\u2013)\s?\$0\.25$/.test(out.range[0]), `money range (${out.range[0]})`);
      equal(out.int, ["1,234,567", "0"], "whole numbers");
      expect(/^950$/.test(out.compact[0]) && /^15\.3\s?k$/i.test(out.compact[1]) && /^2\.4\s?m$/i.test(out.compact[2]), `compact token counts (${out.compact.join(", ")})`);
      expect(out.duration.every((text) => typeof text === "string" && text.length > 0), `durations (${out.duration.join(", ")})`);
      equal(out.clock, ["00:00", "01:15", "1:02:05"], "clock");
      equal(out.iso, [true, false, false], "date checks");
      equal(out.backdated[1], true, "an old date is backdated");
      equal(out.words, ["a", "a and b", "a, b and c"], "lists in words");
      equal(out.rounds, ["1 round", "3 rounds"], "rounds");
      equal(out.plural, ["1 day", "14 days"], "plurals");
    });

    // -- keyboard ----------------------------------------------------------------
    await check("keyboard: skip link first, visible focus ring, every Desk control reachable", async () => {
      await page.goto(`${server.url}?speed=${SPEED}#/`);
      await page.waitForSelector("form.composer");
      await page.waitForSelector(".desk-recent .runs-table tbody tr");
      await page.evaluate(() => { document.activeElement && document.activeElement.blur(); window.scrollTo(0, 0); });
      await page.keyboard.press("Tab");
      const skip = await page.evaluate(() => ({ text: document.activeElement.textContent.trim(), visible: document.activeElement.getBoundingClientRect().top >= 0 && document.activeElement.getBoundingClientRect().height > 10 }));
      equal(skip.text, "Skip to content", "first tab stop");
      expect(skip.visible, "the skip link shows itself when focused");
      await page.keyboard.press("Enter");
      equal(await page.evaluate(() => document.activeElement.id), "main", "the skip link moves focus to the content");
      // walk the whole page with Tab and collect what gets focus
      await page.evaluate(() => { document.activeElement.blur(); window.scrollTo(0, 0); });
      const stops = [];
      for (let i = 0; i < 90; i += 1) {
        await page.keyboard.press("Tab");
        const stop = await page.evaluate(() => {
          const node = document.activeElement;
          if (!node || node === document.body) return null;
          const style = getComputedStyle(node);
          // a hidden radio or checkbox draws its ring on the face next to it
          const face = node.matches("input.visually-hidden") ? node.nextElementSibling : node;
          const faceStyle = getComputedStyle(face);
          const ring = (parseFloat(faceStyle.outlineWidth) > 0 && faceStyle.outlineStyle !== "none") || faceStyle.boxShadow !== "none";
          const box = face.getBoundingClientRect();
          return { what: `${node.tagName.toLowerCase()}${node.name ? `[name=${node.name}]` : ""}${node.type ? `[type=${node.type}]` : ""}`, text: (node.getAttribute("aria-label") || node.textContent || node.value || "").replace(/\s+/g, " ").trim().slice(0, 40), ring, onScreen: box.bottom > 0 && box.top < window.innerHeight && box.width > 0, visibility: style.visibility };
        });
        if (!stop) break;
        if (stops.length && stop.what === stops[0].what && stop.text === stops[0].text) break;
        stops.push(stop);
      }
      const names = stops.map((stop) => `${stop.what} ${stop.text}`);
      for (const wanted of ["input[name=ticker]", "input[name=trade_date]", "input[name=depth]", "input[type=checkbox]", "select[name=provider]", "select[name=output_language]", "button[type=submit] Start analysis", "a NWR.DEMO", "button[type=button] Load the sample workspace"]) {
        expect(names.some((name) => name.includes(wanted)), `Tab reaches ${wanted} (${names.join(" | ").slice(0, 900)})`);
      }
      const noRing = stops.filter((stop) => !stop.ring).map((stop) => `${stop.what} ${stop.text}`);
      equal(noRing, [], "controls without a visible focus ring");
      const offScreen = stops.filter((stop) => !stop.onScreen).map((stop) => `${stop.what} ${stop.text}`);
      equal(offScreen, [], "focused controls scrolled out of view or hidden behind the sticky bars");
      // the depth choice works with the arrow keys
      await page.focus("input[name=depth]:checked");
      await page.keyboard.press("ArrowRight");
      equal(await page.$eval("input[name=depth]:checked", (node) => node.value), "3", "arrow keys move the depth choice");
      // the ticker field submits with Enter
      await page.fill("input[name=ticker]", "!!");
      await page.press("input[name=ticker]", "Enter");
      expect(await page.$("input[name=ticker] ~ .field-error"), "Enter submits the form");
    });

    await desk.context.close();

    // -- small screens -------------------------------------------------------
    const phone = await open({ width: 390, height: 844 }, { label: "phone", touch: true });
    await check("phone (390 px): Desk fits, menu works, a sample run shows the progress strip and files the memo", async () => {
      const p = phone.page;
      await p.goto(`${server.url}?speed=${Math.max(SPEED, 8)}#/`);
      await p.waitForSelector("form.composer");
      await p.waitForSelector(".desk-recent .runs-table tbody tr");
      let fit = await fitsWidth(p);
      expect(fit.ok, `the Desk does not scroll sideways (${JSON.stringify(fit)})`);
      // the navigation folds into a menu
      expect(!(await p.locator(".masthead .nav").isVisible()), "the navigation is folded away");
      await p.click(".menu-button");
      expect(await p.locator("#menu-panel .nav-link:has-text('History')").isVisible(), "the menu opens");
      equal(await p.$eval(".menu-button", (node) => node.getAttribute("aria-expanded")), "true", "menu aria-expanded");
      await p.click(".menu-button");
      await shot(p, "desk-390");
      // under a finger the controls are 44 px tall; the compact ones (chips, the menu and theme buttons) 36 px
      expect(await p.evaluate(() => window.matchMedia("(pointer: coarse)").matches), "the test phone has a coarse pointer");
      const heights = await p.$$eval("form.composer input:not(.visually-hidden), form.composer select, form.composer button, form.composer .segmented, form.composer .toggle-face, .masthead .menu-button, .masthead .segmented", (nodes) =>
        nodes.filter((n) => n.getBoundingClientRect().height > 0).map((n) => ({ what: `${n.tagName} ${(n.getAttribute("name") || n.textContent || n.getAttribute("aria-label") || "").trim().slice(0, 20)}`, height: Math.round(n.getBoundingClientRect().height), compact: n.matches(".chip, .button-small, .segmented-small, .menu-button") })));
      expect(heights.length >= 12, `the controls were measured (${heights.length})`);
      equal(heights.filter((item) => item.height < (item.compact ? 36 : 44)).map((item) => `${item.what} ${item.height}px`), [], "controls smaller than their touch size on a phone");
      // run
      await p.click("button:has-text('Watch a sample analysis')");
      await p.waitForSelector(".strip");
      expect(await p.locator(".strip").isVisible(), "the progress strip is shown");
      expect(!(await p.locator(".rail").isVisible()), "the rail is folded away");
      equal(await p.$$eval(".strip .strip-marks svg.mark", (nodes) => nodes.length), 12, "the strip has a mark for every agent");
      expect(/^\d+\/ of 12 filed\.$|^\d+\/\s*of\s*12/.test((await p.$eval(".strip .strip-count", (node) => node.textContent)).replace(/\s+/g, " ")), "the strip counts filed agents");
      await p.waitForFunction(() => document.querySelectorAll(".memo-section[id]").length >= 2, null, { timeout: 30000 });
      await p.evaluate(() => window.scrollTo(0, 500));
      await sleep(300);
      const strip = await p.evaluate(() => ({ position: getComputedStyle(document.querySelector(".strip")).position, top: Math.round(document.querySelector(".strip").getBoundingClientRect().top), header: Math.round(document.querySelector(".masthead").getBoundingClientRect().bottom) }));
      expect(strip.position === "sticky" && Math.abs(strip.top - strip.header) <= 2, `the strip stays under the header while reading (${JSON.stringify(strip)})`);
      await shot(p, "run-live-390");
      await p.click(".strip-bar");
      expect(await p.locator("#strip-docket .docket").isVisible(), "the strip opens to the full docket");
      await p.keyboard.press("Escape");
      await p.waitForSelector("#strip-docket", { state: "hidden", timeout: 2000 }).catch(() => {});
      expect(!(await p.locator("#strip-docket").isVisible()), "Escape closes it");
      fit = await fitsWidth(p);
      expect(fit.ok, `the live run does not scroll sideways (${JSON.stringify(fit)})`);
      await p.evaluate(() => window.scrollTo(0, 0));
      await p.waitForSelector(".verdict", { timeout: 60000 });
      const verdict = await p.evaluate(() => document.querySelector(".verdict-word").textContent.replace(/\s+/g, " ").trim());
      equal(verdict, `${SCALE_NAME}: ${LABELS.OVERWEIGHT.short}`, "the finished memo replaces the live one at the head of the page");
      fit = await fitsWidth(p);
      expect(fit.ok, `the finished memo does not scroll sideways (${JSON.stringify(fit)})`);
      await shot(p, "run-finished-390");
    });

    await check("phone (390 px): the spread stacks with a switch; wide tables scroll inside their own box", async () => {
      const p = phone.page;
      await p.goto(`${server.url}#/runs/${FLAGSHIP}`);
      await p.waitForSelector(".spread.voices-2");
      const spread = p.locator(".spread.voices-2");
      await spread.scrollIntoViewIfNeeded();
      expect(await spread.locator(".spread-switch").isVisible(), "the voice switch is shown when the columns stack");
      equal(await spread.locator(".spread-switch .segmented-option").allTextContents().then((items) => items.map((item) => item.trim())), ["Both", "Thesis", "Counterthesis"], "switch options");
      const stacked = await spread.evaluate((node) => {
        const turns = [...node.querySelectorAll(".turn:not(.is-off)")].map((turn) => turn.getBoundingClientRect());
        return turns.length >= 2 && turns[1].top >= turns[0].bottom - 1;
      });
      expect(stacked, "the turns are stacked in speaking order");
      await spread.locator(".spread-switch input[value='1']").check({ force: true });
      const only = await spread.evaluate((node) => ({ shown: [...node.querySelectorAll(".turn")].filter((turn) => getComputedStyle(turn).display !== "none").map((turn) => [...turn.classList].find((c) => c.startsWith("voice-"))) }));
      expect(only.shown.length >= 1 && only.shown.every((voice) => voice === "voice-1"), `the switch shows one voice (${only.shown.join(", ")})`);
      await spread.locator(".spread-switch input[value='all']").check({ force: true });
      // tables
      const tables = await p.$$eval(".memo .table-scroll", (nodes) => nodes.map((wrap) => ({ wrap: Math.round(wrap.getBoundingClientRect().width), scrolls: wrap.scrollWidth > wrap.clientWidth + 1, overflow: getComputedStyle(wrap).overflowX, focusable: wrap.getAttribute("tabindex") })));
      expect(tables.length >= 1, "the memo has tables");
      expect(tables.every((table) => table.overflow === "auto" && table.wrap <= 390), `tables stay inside the page (${JSON.stringify(tables)})`);
      expect(tables.filter((table) => table.scrolls).every((table) => table.focusable === "0"), "a table that scrolls can be scrolled with the keyboard");
      const fit = await fitsWidth(p);
      expect(fit.ok, `the memo does not scroll sideways (${JSON.stringify(fit)})`);
    });
    await phone.context.close();

    await check("widths 360 px and 1920 px: nothing scrolls sideways", async () => {
      for (const width of [360, 1920]) {
        const view = await open({ width, height: width === 360 ? 740 : 1080 }, { label: `${width}px` });
        for (const route of ["#/", `#/runs/${FLAGSHIP}`, `#/runs/${FAILED}`, "#/history"]) {
          await view.page.goto(`${server.url}${route}`);
          await view.page.waitForSelector(route === "#/" ? ".desk-recent .runs-table tbody tr" : route === "#/history" ? ".runs-table tbody tr" : ".run-head");
          await sleep(250);
          const fit = await fitsWidth(view.page);
          expect(fit.ok, `${route} at ${width}px does not scroll sideways (${JSON.stringify(fit)})`);
          if (width === 1920) {
            const page = await view.page.$eval(".main .page", (node) => Math.round(node.getBoundingClientRect().width));
            expect(page <= 1500, `the page keeps a maximum width at 1920px (${page}px)`);
          }
          await shot(view.page, `${route.replace(/[^a-z0-9]+/gi, "-").replace(/^-|-$/g, "") || "desk"}-${width}`);
        }
        await view.context.close();
      }
    });

    // -- reduced motion ------------------------------------------------------
    await check("reduced motion: the in-session pulse and the settle animation are switched off", async () => {
      const moving = await open({ width: 1280, height: 800 }, { label: "motion" });
      const still = await open({ width: 1280, height: 800 }, { reducedMotion: "reduce", label: "reduced motion" });
      const read = async (view) => {
        await view.page.goto(`${server.url}?speed=2#/`);
        await view.page.waitForSelector("form.composer");
        await view.page.click("button:has-text('Watch a sample analysis')");
        await view.page.waitForSelector(".rail .docket-agent.is-in_progress .mark");
        await view.page.waitForSelector(".memo-pending .mark, .memo-section");
        return view.page.evaluate(() => {
          // Reduced motion cuts every animation and transition to a hundredth of a
          // millisecond; what counts is anything that is still moving after a frame.
          const lasting = (animations) => animations.filter((a) => {
            if (a.playState !== "running") return false;
            const timing = a.effect && a.effect.getComputedTiming();
            return !timing || timing.activeDuration === Infinity || timing.activeDuration > 50;
          }).length;
          return { docket: lasting(document.querySelector(".rail .docket-agent.is-in_progress").getAnimations({ subtree: true })), page: lasting(document.getAnimations()) };
        });
      };
      const withMotion = await read(moving);
      const withoutMotion = await read(still);
      expect(withMotion.docket >= 1, `agents in session have a slow pulse (${JSON.stringify(withMotion)})`);
      equal(withoutMotion.page, 0, "animations that last with prefers-reduced-motion");
      await moving.context.close();
      await still.context.close();
    });

    // -- a sub-path deployment -----------------------------------------------------
    await check("sub-path: the app works under /demo/counterthesis/ with relative URLs only", async () => {
      const sub = await startServer({ config: { mode: "static", apiBase: "/api" }, prefix: "/demo/counterthesis" });
      const view = await browser.newContext({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 1 });
      const p = await view.newPage();
      const subProblems = [];
      await watchPage(p, new URL(sub.url).origin, subProblems, "sub-path");
      const missing = [];
      p.on("response", (response) => {
        if (response.status() >= 400) missing.push(`${response.status()} ${response.url()}`);
      });
      try {
        includes(sub.url, "/demo/counterthesis/", "the test server serves under a prefix");
        await p.goto(`${sub.url}#/`);
        await p.waitForSelector(".desk-recent .runs-table tbody tr");
        await p.click(".desk-recent .runs-table tbody tr a.run-link");
        await p.waitForSelector(".verdict");
        await p.waitForSelector(".chart svg.chart-plot");
        includes(await p.evaluate(() => window.location.pathname), "/demo/counterthesis/", "navigation stays under the prefix");
        const fonts = await p.evaluate(async () => { await document.fonts.ready; return [...document.fonts].filter((font) => font.status === "loaded").map((font) => font.family.replace(/"/g, "")); });
        expect(fonts.some((family) => family.includes("Plex Serif")) && fonts.some((family) => family.includes("Plex Sans")), `the self-hosted fonts load under the prefix (${[...new Set(fonts)].join(", ")})`);
        equal(missing, [], "requests that failed under the prefix");
        equal(subProblems, [], "problems under the prefix");
        expect(sub.requests.every((line) => line.includes("/demo/counterthesis")), "every request stays under the prefix");
      } finally {
        await view.close();
        await sub.close();
      }
    });

    // -- sign-in (password mode), against a small mock of the live API ---------------
    await check("sign-in: a protected install shows the sign-in screen, reports a wrong password, then opens the Desk", async () => {
      let signedIn = false;
      const empty = (res) => {
        res.writeHead(204);
        res.end();
        return true;
      };
      const json = (res, status, body) => {
        res.writeHead(status, { "Content-Type": "application/json" });
        res.end(typeof body === "string" ? body : JSON.stringify(body));
        return true;
      };
      const handler = (req, res, url) => {
        if (!url.pathname.startsWith("/api/")) return false;
        if (url.pathname === "/api/meta") return json(res, 200, { ...META, auth: { required: true, authenticated: signedIn } });
        if (url.pathname === "/api/auth/login" && req.method === "POST") {
          let body = "";
          req.on("data", (chunk) => { body += chunk; });
          req.on("end", () => {
            const password = (JSON.parse(body || "{}").password || "");
            if (password === "open sesame") {
              signedIn = true;
              empty(res);
            } else {
              json(res, 401, { error: { code: "auth_required", message: "That password is not right.", field: "password" } });
            }
          });
          return true;
        }
        if (url.pathname === "/api/auth/logout" && req.method === "POST") {
          signedIn = false;
          return empty(res);
        }
        if (!signedIn) return json(res, 401, { error: { code: "auth_required", message: "Sign in to continue.", field: null } });
        if (url.pathname === "/api/settings") return json(res, 200, SETTINGS);
        if (url.pathname === "/api/runs") return json(res, 200, { items: [], total: 0 });
        return json(res, 404, { error: { code: "not_found", message: "Not found.", field: null } });
      };
      const live = await startServer({ config: { mode: "live", apiBase: "/api" }, handler });
      const view = await browser.newContext({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 1 });
      const p = await view.newPage();
      const liveProblems = [];
      const watch = await watchPage(p, new URL(live.url).origin, liveProblems, "sign-in");
      watch.allow(/Failed to load resource.*401/);
      try {
        await p.goto(`${live.url}#/history`);
        await p.waitForSelector("h1:has-text('Sign in')");
        includes(await p.evaluate(() => window.location.hash), "#/login", "the gate sends the visitor to the sign-in screen");
        expect(!(await p.$(".masthead .nav")), "no navigation before signing in");
        includes(await p.$eval(".footer", (node) => node.textContent), META.notices.footer, "the disclaimer is shown on the sign-in screen");
        expect(await p.$("input[type=password]"), "password field");
        expect(await p.$eval("input[type=password]", (node) => Boolean(node.labels && node.labels.length)), "the password field has a label");
        await shot(p, "login-1280");
        await p.fill("input[type=password]", "wrong");
        await p.click("button[type=submit]");
        await p.waitForSelector(".field-error, [role=alert]");
        includes(await p.$eval(".login", (node) => node.textContent), "That password is not right.", "the server's message is shown");
        await p.fill("input[type=password]", "open sesame");
        await p.click("button[type=submit]");
        await p.waitForSelector("h1:has-text('History')");
        includes(await p.evaluate(() => window.location.hash), "#/history", "after signing in the visitor lands where they were going");
        expect(await p.$(".masthead .nav"), "navigation after signing in");
        await p.click(".masthead-tools button:has-text('Sign out')");
        await p.waitForSelector("h1:has-text('Sign in')");
        await sleep(200);
        equal(liveProblems, [], "problems on the sign-in screen");
      } finally {
        await view.close();
        await live.close();
      }
    });

    // -- the notices before the first real analysis, against a small mock of the live API --
    await check("acknowledgement: a real ticker asks for the notices once, records the answer, then starts the run", async () => {
      const RUN_ID = "run_0123456789ab";
      const state = { acknowledgedAt: null, metaAdmits: true, posts: [], acks: [], streams: 0 };
      const json = (res, status, body) => {
        res.writeHead(status, { "Content-Type": "application/json" });
        res.end(JSON.stringify(body));
        return true;
      };
      const body = (req) => new Promise((resolve) => {
        let text = "";
        req.on("data", (chunk) => { text += chunk; });
        req.on("end", () => resolve(text ? JSON.parse(text) : {}));
      });
      const acknowledgement = () => ({ ...META.notices.acknowledgement, required: state.metaAdmits && !state.acknowledgedAt, acknowledged_at: state.acknowledgedAt });
      const sample = fixture(`runs/${FLAGSHIP}.json`);
      const queued = () => ({
        ...sample, id: RUN_ID, ticker: "AAPL", trade_date: state.posts[state.posts.length - 1].trade_date, status: "queued", source: "manual", is_demo: false, backdated: false,
        rating: null, rating_label: LABELS.none.short, note: "", pinned: false, started_at: null, finished_at: null,
        params: { ...sample.params, ticker: "AAPL", demo: false, analysts: SETTINGS.defaults.analysts, depth: 1, data_sources: ["yahoo"] },
        stats: { llm_calls: 0, tool_calls: 0, tokens_in: 0, tokens_out: 0, est_cost_usd: null, elapsed_s: 0 },
        agents: sample.agents.filter((agent) => agent.agent !== "Sentiment Analyst").map((agent) => ({ ...agent, status: "pending" })),
        sections: [], last_seq: 0, ai: { ...sample.ai, generated_at: undefined }, disclaimer: "",
      });
      const handler = (req, res, url) => {
        if (!url.pathname.startsWith("/api/")) return false;
        if (url.pathname === "/api/meta") {
          return json(res, 200, { ...META, license: { ...META.license, tier: "community", status: "none", trial_days_left: 0 }, providers: META.providers.map((p) => ({ ...p, key_configured: p.needs_key, key_source: p.needs_key ? "env" : null })), notices: { ...META.notices, acknowledgement: acknowledgement() } });
        }
        if (url.pathname === "/api/settings") return json(res, 200, SETTINGS);
        if (url.pathname === "/api/runs" && req.method === "GET") return json(res, 200, { items: [], total: 0 });
        if (url.pathname === "/api/runs/estimate" && req.method === "POST") {
          body(req).then(() => json(res, 200, { est_cost_usd_low: 0.0452, est_cost_usd_high: 0.226, basis: "typical token usage", priced: true }));
          return true;
        }
        if (url.pathname === "/api/acknowledgement" && req.method === "POST") {
          body(req).then((sent) => {
            state.acks.push(sent);
            if (sent.version !== META.notices.version || sent.accepted !== true) return json(res, 400, { error: { code: "validation_error", message: "Accept the current notices.", field: "version" } });
            state.acknowledgedAt = "2026-12-18T09:00:00Z";
            return json(res, 200, { ...META.notices.acknowledgement, required: false, acknowledged_at: state.acknowledgedAt });
          });
          return true;
        }
        if (url.pathname === "/api/runs" && req.method === "POST") {
          body(req).then((sent) => {
            state.posts.push(sent);
            if (!state.acknowledgedAt) return json(res, 409, { error: { code: "acknowledgement_required", message: "Read and accept the notices before the first real analysis. Sample tickers (ending in .DEMO) work without it.", field: null } });
            return json(res, 201, queued());
          });
          return true;
        }
        if (url.pathname === `/api/runs/${RUN_ID}`) return json(res, 200, queued());
        if (url.pathname === `/api/runs/${RUN_ID}/events`) {
          state.streams += 1;
          res.writeHead(200, { "Content-Type": "text/event-stream", "Cache-Control": "no-cache" });
          res.write(": connected\n\n"); // a queued run: nothing to say yet
          return true;
        }
        if (url.pathname.startsWith("/api/quotes/")) return json(res, 404, { error: { code: "not_found", message: "No prices for this ticker.", field: null } });
        return json(res, 404, { error: { code: "not_found", message: "There is nothing at this address.", field: null } });
      };
      const live = await startServer({ config: { mode: "live", apiBase: "/api" }, handler });
      const view = await browser.newContext({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 1 });
      const p = await view.newPage();
      const liveProblems = [];
      const watch = await watchPage(p, new URL(live.url).origin, liveProblems, "acknowledgement");
      watch.allow(/Failed to load resource.*(409|404)/);
      const dialogText = () => p.$eval("dialog[open]", (node) => node.textContent.replace(/\s+/g, " "));
      try {
        // 1. meta says the notices are still to be accepted: the composer asks before it posts
        await p.goto(`${live.url}#/`);
        await p.waitForSelector("form.composer");
        expect(!(await p.$(".demo-banner")), "no demo banner against a live API");
        await p.fill("input[name=ticker]", "AAPL");
        await p.click("button.composer-submit");
        await p.waitForSelector("dialog[open]");
        equal(state.posts.length, 0, "runs posted before the notices are accepted");
        const text = await dialogText();
        includes(text, "Before the first real analysis", "dialog title");
        for (const point of META.notices.acknowledgement.points) includes(text, point, "the server's points are shown in full");
        equal(await p.$$eval("dialog[open] .dialog-points li", (nodes) => nodes.length), META.notices.acknowledgement.points.length, "one list item per point");
        if (SHOTS) await p.screenshot({ path: path.join(SHOTS, "acknowledge-1280.png") });
        await p.click("dialog[open] button:has-text('Not now')");
        await p.waitForFunction(() => !document.querySelector("dialog[open]"));
        equal([state.posts.length, state.acks.length], [0, 0], "Not now sends nothing");
        includes(await p.evaluate(() => window.location.hash), "#/", "Not now stays on the Desk");
        // 2. accept: the answer is recorded, then the run starts
        await p.click("button.composer-submit");
        await p.waitForSelector("dialog[open]");
        await p.click("dialog[open] button:has-text('I accept these notices')");
        await p.waitForFunction((id) => window.location.hash === `#/runs/${id}`, RUN_ID);
        equal(state.acks, [{ version: META.notices.version, accepted: true }], "what was sent to POST /api/acknowledgement");
        equal(state.posts.length, 1, "runs posted after accepting");
        equal([state.posts[0].ticker, state.posts[0].analysts], ["AAPL", SETTINGS.defaults.analysts], "the run that was posted");
        await p.waitForSelector(".rail .docket");
        equal(await p.$eval(".run-state", (node) => node.textContent.trim()), "Queued", "the new run is shown as queued");
        equal(await p.$$eval(".rail .docket-agent", (nodes) => nodes.length), 11, "a run without the sentiment analyst has eleven agents on the docket");
        expect(!(await p.$(".tag:has-text('Sample')")), "a real run is not labelled Sample");
        // 3. a second real run does not ask again
        await p.goto(`${live.url}#/`);
        await p.waitForSelector("form.composer");
        await p.fill("input[name=ticker]", "MSFT");
        await p.click("button.composer-submit");
        await p.waitForFunction((id) => window.location.hash === `#/runs/${id}`, RUN_ID);
        equal([state.posts.length, state.acks.length], [2, 1], "the second run is posted without a second acknowledgement");
        // 4. meta is out of date and the server refuses with 409: the same dialog opens, then the run goes through
        state.acknowledgedAt = null;
        state.metaAdmits = false;
        await p.goto(`${live.url}#/`);
        await p.reload();
        await p.waitForSelector("form.composer");
        await p.fill("input[name=ticker]", "AAPL");
        await p.click("button.composer-submit");
        await p.waitForSelector("dialog[open]");
        equal(state.posts.length, 3, "the run was posted and refused");
        includes(await dialogText(), "Before the first real analysis", "the 409 opens the same dialog");
        await p.click("dialog[open] button:has-text('I accept these notices')");
        await p.waitForFunction((id) => window.location.hash === `#/runs/${id}`, RUN_ID);
        equal([state.posts.length, state.acks.length], [4, 2], "accepting posts the run again");
        await sleep(200);
        equal(liveProblems, [], "problems during the acknowledgement flow");
      } finally {
        await view.close();
        await live.close();
      }
    });

    await check("no console errors, no uncaught errors, no policy violations, no requests to another origin", async () => {
      equal([...new Set(problems)], [], "problems seen during the run");
    });
  } finally {
    await browser.close();
    await server.close();
  }

  if (!report.finish()) process.exitCode = 1;
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
