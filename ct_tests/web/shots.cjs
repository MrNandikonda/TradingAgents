#!/usr/bin/env node
// Takes screenshots of the app in static mode for visual review.
//
//   node ct_tests/web/shots.cjs [outDir] [filter]
//
// Writes PNG files named <screen>-<width>-<theme>.png. Screens are defined in
// SCREENS below; `filter` keeps the screens whose name contains it.
"use strict";

const path = require("path");
const fs = require("fs");
const { chromium } = require("playwright");
const { startServer } = require("./serve.cjs");

const OUT = path.resolve(process.argv[2] || path.join(__dirname, "..", "..", ".ct-shots"));
const FILTER = process.argv[3] || "";
const SIZES = (process.env.CT_SIZES || "1440x900,1024x768,390x844").split(",").map((s) => s.split("x").map(Number));
const THEMES = (process.env.CT_THEMES || "light,dark").split(",");

const FLAGSHIP = "run_a1f3c05b9e21";

// Each screen: a name, a hash route, and optional steps before the shot.
const SCREENS = [
  { name: "desk", route: "#/" },
  { name: "desk-filled", route: "#/", prepare: async (page) => {
      await page.fill('input[name="ticker"]', "NWR.DEMO");
      await page.fill('input[name="trade_date"]', "2026-11-02");
      await page.waitForTimeout(900);
    } },
  { name: "run-finished", route: `#/runs/${FLAGSHIP}`, wait: ".verdict" },
  { name: "run-finished-full", route: `#/runs/${FLAGSHIP}`, wait: ".verdict", fullPage: true },
  { name: "run-live", route: "#/", live: true },
  { name: "run-failed", route: "#/runs/run_9a4c7e2b5d80", wait: ".run-head" },
  { name: "run-cancelled", route: "#/runs/run_3f0b5c8e1a62", wait: ".run-head" },
  { name: "run-norating", route: "#/runs/run_c6e1049a8f3b", wait: ".verdict" },
  { name: "run-missing", route: "#/runs/run_000000000000", wait: ".state-block" },
  { name: "history", route: "#/history", wait: ".runs-table" },
  { name: "settings", route: "#/settings" },
  { name: "notfound", route: "#/nowhere" },
];

async function main() {
  fs.mkdirSync(OUT, { recursive: true });
  const server = await startServer({ config: { mode: "static", apiBase: "/api" } });
  const browser = await chromium.launch();
  const problems = [];
  try {
    for (const screen of SCREENS.filter((s) => s.name.includes(FILTER))) {
      for (const [width, height] of SIZES) {
        for (const theme of THEMES) {
          const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1, colorScheme: theme, reducedMotion: "reduce" });
          const page = await context.newPage();
          page.on("console", (message) => {
            if (message.type() === "error") problems.push(`${screen.name} ${width} ${theme}: ${message.text()}`);
          });
          page.on("pageerror", (error) => problems.push(`${screen.name} ${width} ${theme}: ${error.message}`));
          const speed = screen.live ? "?speed=1" : "";
          await page.goto(`${server.url}${speed}${screen.route}`);
          await page.waitForSelector(".masthead");
          if (screen.live) {
            await page.click("text=Watch a sample analysis");
            await page.waitForSelector(".docket");
            await page.waitForTimeout(Number(process.env.CT_LIVE_WAIT || 30000));
          }
          if (screen.wait) await page.waitForSelector(screen.wait, { timeout: 10000 }).catch(() => problems.push(`${screen.name}: ${screen.wait} never appeared`));
          if (screen.prepare) await screen.prepare(page);
          await page.waitForTimeout(350);
          const file = path.join(OUT, `${screen.name}-${width}-${theme}.png`);
          await page.screenshot({ path: file, fullPage: Boolean(screen.fullPage) });
          await context.close();
        }
      }
    }
  } finally {
    await browser.close();
    await server.close();
  }
  console.log(`Screenshots in ${OUT}`);
  if (problems.length) {
    console.log("Console problems:");
    for (const line of [...new Set(problems)]) console.log(`  ${line}`);
    process.exitCode = 1;
  }
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
