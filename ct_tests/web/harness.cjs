// Shared pieces of the browser tests: a small check runner, assertions, and a
// page watcher that records what must never happen (console errors, uncaught
// errors, Content-Security-Policy violations, requests to another origin).
"use strict";

function createReport(title) {
  const results = [];
  const started = Date.now();
  console.log(title);

  async function check(name, fn) {
    const at = Date.now();
    try {
      await fn();
      results.push({ name, ok: true });
      console.log(`  ok    ${name}  (${Date.now() - at} ms)`);
    } catch (error) {
      results.push({ name, ok: false, error });
      const text = String((error && error.message) || error);
      console.log(`  FAIL  ${name}\n        ${text.split("\n").join("\n        ")}`);
    }
  }

  function finish() {
    const failed = results.filter((item) => !item.ok);
    const seconds = ((Date.now() - started) / 1000).toFixed(1);
    console.log(`\n${results.length - failed.length} of ${results.length} checks passed in ${seconds} s.`);
    if (failed.length) console.log(`Failed: ${failed.map((item) => item.name).join("; ")}`);
    return failed.length === 0;
  }

  return { check, finish, results };
}

function expect(condition, message) {
  if (!condition) throw new Error(message);
}

function equal(actual, expected, what) {
  const a = JSON.stringify(actual);
  const e = JSON.stringify(expected);
  if (a !== e) throw new Error(`${what}: expected ${e}, got ${a}`);
}

function includes(text, part, what) {
  if (!String(text).includes(part)) throw new Error(`${what}: expected to find ${JSON.stringify(part)} in ${JSON.stringify(String(text).slice(0, 300))}`);
}

/**
 * Record everything on `page` that counts as a defect.
 *   origin    the only origin the app may talk to
 *   problems  array the findings are pushed to
 *   label     prefix for the findings
 * Returns { allow(pattern), disallow(pattern) }: a test that provokes an HTTP
 * error on purpose (a missing run, a rejected form) allows the browser's own
 * "Failed to load resource" line for it.
 */
async function watchPage(page, origin, problems, label = "") {
  const allowed = [];
  const tag = label ? `${label}: ` : "";
  const note = (text) => {
    if (allowed.some((pattern) => pattern.test(text))) return;
    problems.push(`${tag}${text}`);
  };

  // Runs before any page script; not subject to the page's own policy.
  await page.addInitScript(() => {
    window.__cspViolations = [];
    document.addEventListener("securitypolicyviolation", (event) => {
      window.__cspViolations.push(`${event.violatedDirective} blocked ${event.blockedURI || "inline"} at ${event.sourceFile || "?"}:${event.lineNumber || 0}`);
    });
  });

  page.on("console", (message) => {
    if (message.type() === "error") note(`console error: ${message.text()}`);
  });
  page.on("pageerror", (error) => note(`uncaught error: ${error.message}`));
  page.on("request", (request) => {
    const url = request.url();
    if (url.startsWith("data:") || url.startsWith("blob:") || url.startsWith("about:")) return;
    let target;
    try {
      target = new URL(url);
    } catch (err) {
      return;
    }
    if (target.origin !== origin) note(`request to another origin: ${url}`);
  });

  return {
    allow(pattern) {
      allowed.push(pattern);
    },
    disallow(pattern) {
      const index = allowed.indexOf(pattern);
      if (index !== -1) allowed.splice(index, 1);
    },
    /** CSP violations the page itself reported so far. */
    async cspViolations() {
      try {
        return await page.evaluate(() => window.__cspViolations || []);
      } catch (err) {
        return [];
      }
    },
  };
}

/** True when nothing on the page is wider than the window. */
async function fitsWidth(page) {
  return page.evaluate(() => {
    const doc = document.documentElement;
    return { ok: doc.scrollWidth <= window.innerWidth + 1, scrollWidth: doc.scrollWidth, innerWidth: window.innerWidth };
  });
}

/**
 * What the Run screen shows right now. Runs in the page:
 *   const snap = await page.evaluate(readRun, sectionKeys);
 * `keys` are the section keys to look for (contracts.py SECTIONS).
 */
function readRun(keys) {
  const text = (node) => (node ? node.textContent.replace(/\s+/g, " ").trim() : "");
  const agents = {};
  for (const item of document.querySelectorAll(".rail .docket-agent")) {
    const name = item.querySelector(".docket-agent-name");
    const state = [...item.classList].find((c) => c.startsWith("is-"));
    if (name && state) agents[name.childNodes[0].textContent.trim()] = state.slice(3);
  }
  const filled = {};
  for (const key of keys) {
    const head = document.getElementById(`s-${key}`);
    if (!head) {
      filled[key] = false;
    } else if (head.classList.contains("spread-head")) {
      const voice = [...head.classList].find((c) => c.startsWith("voice-"));
      const turns = head.closest(".spread").querySelectorAll(`.turn.${voice}:not(.is-empty) .prose`);
      filled[key] = [...turns].some((node) => node.textContent.trim().length > 40);
    } else {
      const prose = head.querySelector(".prose");
      filled[key] = Boolean(prose && prose.textContent.trim().length > 40);
    }
  }
  const totals = {};
  for (const row of document.querySelectorAll(".tape .totals > div")) {
    const full = row.querySelector(".totals-full");
    totals[text(row.querySelector("dt"))] = text(full || row.querySelector("dd"));
  }
  return {
    hash: window.location.hash,
    kicker: text(document.querySelector(".run-kicker .label")),
    state: text(document.querySelector(".run-state")),
    stage: text(document.querySelector(".run-stage")),
    agents,
    filled,
    tapeLines: document.querySelectorAll(".tape-line").length,
    totals,
    said: text(document.querySelector(".run p.visually-hidden[role=status]")),
    filedBar: Boolean(document.querySelector(".filed-bar")),
    verdict: Boolean(document.querySelector(".verdict")),
    scrollY: Math.round(window.scrollY),
  };
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

module.exports = { createReport, expect, equal, includes, watchPage, fitsWidth, readRun, sleep };
