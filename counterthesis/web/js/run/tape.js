// The tape: the timestamped record of tool calls and messages, in the tape
// face. Newest at the bottom; it follows the newest line unless the reader
// scrolls up. While a run is in session the tape is docked at the bottom of
// the window with the running totals; for a finished run it is a section at
// the end of the memo that loads the record on request.
import { clock, compact, int, money, timeOfDay } from "../format.js";
import { Icon } from "../icons.js";
import { cx, html, useEffect, useLayoutEffect, useRef, useState } from "../html.js";
import { Loading } from "../ui/states.js";

const WRAP_KEY = "ct.tape.wrap";
const OPEN_KEY = "ct.tape.open";
const END_SLACK = 28; // px from the newest line that still counts as reading it

function readFlag(key) {
  try {
    const saved = window.localStorage.getItem(key);
    return saved === "1" ? true : saved === "0" ? false : null;
  } catch (err) {
    return null;
  }
}

function saveFlag(key, value) {
  try {
    window.localStorage.setItem(key, value ? "1" : "0");
  } catch (err) {
    /* The choice then lasts for this page only. */
  }
}

// A docked tape starts open where there is room for it and the reader has
// not closed it before; the tape of a finished run starts closed.
function startsOpen(docked) {
  if (!docked) return false;
  const saved = readFlag(OPEN_KEY);
  if (saved !== null) return saved;
  return window.matchMedia("(min-width: 960px) and (min-height: 700px)").matches;
}

/** Seconds on the clock: the last reported figure plus the time since, while
 *  the run is in session. */
export function useElapsed(model, clockAt) {
  const running = model.status === "running";
  const [, setTick] = useState(0);
  useEffect(() => {
    if (!running) return undefined;
    const timer = setInterval(() => setTick((n) => n + 1), 1000);
    return () => clearInterval(timer);
  }, [running]);
  if (!running) return Number(model.stats.elapsed_s) || 0;
  return (Number(clockAt.elapsed) || 0) + Math.max(0, (Date.now() - clockAt.at) / 1000);
}

/** Running totals: model calls, tool calls, tokens in and out, cost, elapsed. */
export function Totals({ model, elapsed, class: className }) {
  const stats = model.stats || {};
  const cost = money(stats.est_cost_usd);
  return html`
    <dl class=${cx("totals", className)}>
      <div class="is-minor"><dt>Model calls</dt><dd>${int(stats.llm_calls)}</dd></div>
      <div class="is-minor"><dt>Tool calls</dt><dd>${int(stats.tool_calls)}</dd></div>
      <div class="is-minor">
        <dt>Tokens in</dt>
        <dd><span class="totals-full">${int(stats.tokens_in)}</span><span class="totals-short" aria-hidden="true">${compact(stats.tokens_in)}</span></dd>
      </div>
      <div class="is-minor">
        <dt>Tokens out</dt>
        <dd><span class="totals-full">${int(stats.tokens_out)}</span><span class="totals-short" aria-hidden="true">${compact(stats.tokens_out)}</span></dd>
      </div>
      <div><dt>Cost</dt><dd>${cost === null ? "cost unknown" : html`${cost}<span class="totals-unit"> est.</span>`}</dd></div>
      <div><dt>Elapsed</dt><dd>${clock(elapsed)}</dd></div>
    </dl>
  `;
}

// One line of the tape. The columns are separated by real spaces and the
// template has no other white space, so a line that is selected and copied
// reads exactly as it does on screen.
function Line({ line }) {
  const gap = "  ";
  // prettier-ignore
  return html`<div class=${cx("tape-line", `is-${line.tag.toLowerCase()}`)}><time class="tape-time" datetime=${line.ts}>${timeOfDay(line.ts)}</time>${gap}<span class="tape-tag">${line.tag}</span>${gap}<span class="tape-text">${line.subject && html`<b>${line.subject}</b>`}${line.subject && line.text ? gap : ""}${line.text}</span></div>`;
}

function tailText(line) {
  if (!line) return "";
  return `${timeOfDay(line.ts)}  ${line.tag}  ${[line.subject, line.text].filter(Boolean).join("  ")}`;
}

/**
 * docked   true while the run is in session (sticky at the bottom)
 * tape     { lines, earlier, trimmed } from the run session
 * onLoad   loads the record of a finished run
 */
export function Tape({ model, tape, elapsed, docked, live, onLoad }) {
  const [open, setOpen] = useState(() => startsOpen(docked));
  const [wrap, setWrap] = useState(() => readFlag(WRAP_KEY) === true);
  const [detached, setDetached] = useState(false);
  const log = useRef(null);
  const frame = useRef(null);
  const following = useRef(true);
  const placed = useRef(null); // where the last automatic scroll left the log
  const lines = tape.lines;
  const last = lines[lines.length - 1];
  const first = lines.length ? lines[0].seq : null;

  const toEnd = (node) => {
    node.scrollTop = node.scrollHeight;
    placed.current = { top: node.scrollTop, height: node.clientHeight, first, wrap };
  };

  // Follow the newest line, unless the reader has scrolled up to read.
  useLayoutEffect(() => {
    const node = log.current;
    if (!node || !open) {
      placed.current = null;
      return;
    }
    // New lines can arrive in the same frame as the reader's scroll, before
    // its scroll event. If the log is no longer where it was last placed
    // (same lines above, same size), the reader moved it: stop following.
    const mark = placed.current;
    if (following.current && mark && mark.first === first && mark.wrap === wrap && mark.height === node.clientHeight && node.scrollTop < mark.top - END_SLACK) {
      following.current = false;
      setDetached(true);
    }
    if (following.current) toEnd(node);
  }, [lines.length, open, wrap, tape.earlier]);

  const onScroll = () => {
    const node = log.current;
    if (!node) return;
    const atEnd = node.scrollHeight - node.scrollTop - node.clientHeight < END_SLACK;
    following.current = atEnd;
    setDetached(!atEnd);
  };

  const jump = () => {
    const node = log.current;
    if (!node) return;
    following.current = true;
    toEnd(node);
    setDetached(false);
  };

  const toggle = () => {
    const next = !open;
    setOpen(next);
    if (docked) saveFlag(OPEN_KEY, next);
    if (next) {
      following.current = true;
      setDetached(false);
      if (!live && tape.earlier === "none") onLoad();
    }
  };

  const toggleWrap = () => {
    const next = !wrap;
    setWrap(next);
    saveFlag(WRAP_KEY, next);
  };

  // What is docked at the bottom of the window covers the page behind it:
  // the rail and the scroll position need to know how tall it is.
  useLayoutEffect(() => {
    const node = frame.current;
    if (!docked || !node) return undefined;
    const root = document.documentElement;
    const report = () => root.style.setProperty("--dock-h", `${node.offsetHeight}px`);
    report();
    const observer = new ResizeObserver(report);
    observer.observe(node);
    return () => {
      observer.disconnect();
      root.style.removeProperty("--dock-h");
    };
  }, [docked]);

  const count = lines.length;
  const loading = tape.earlier === "loading";
  const missing = tape.earlier === "missing" && count === 0;

  return html`
    <section class=${cx("tape", docked ? "is-docked" : "is-filed", open ? "is-open" : "is-closed")} aria-labelledby="tape-title" ref=${frame}>
      <div class=${cx("tape-frame", docked && "page")}>
        <div class="tape-bar">
          <h2 class="tape-title label" id="tape-title">Tape</h2>
          <button type="button" class="button button-small tape-toggle" aria-expanded=${open ? "true" : "false"} aria-controls="tape-body" onClick=${toggle}>
            <${Icon} name=${open === docked ? "chevron-down" : "chevron-up"} />
            ${open ? "Hide" : "Show"}<span class="visually-hidden"> the tape</span>
          </button>
          <div class="tape-mid">
            ${open
              ? html`
                  <p class="tape-count mono">
                    ${loading ? "Reading the record." : `${int(count)} ${count === 1 ? "line" : "lines"}`}${tape.trimmed > 0 ? `, ${int(tape.trimmed)} earlier lines dropped to save memory` : ""}
                  </p>
                  <button type="button" class="button button-quiet button-small" aria-pressed=${wrap ? "true" : "false"} onClick=${toggleWrap}>
                    <${Icon} name="wrap" />
                    <span class="tape-button-text">Wrap lines</span>
                  </button>
                  <button type="button" class="button button-quiet button-small tape-jump" onClick=${jump} disabled=${!detached}>
                    <${Icon} name="arrow-down" />
                    <span class="tape-button-text">Jump to latest</span>
                  </button>
                `
              : html`<p class="tape-tail mono" aria-hidden="true">${live ? tailText(last) || "Waiting for the first line." : "Every tool call and message of this run, in order."}</p>`}
          </div>
          <${Totals} model=${model} elapsed=${elapsed} />
        </div>
        <div class="tape-body" id="tape-body" hidden=${!open}>
          <div class=${cx("tape-log", "mono", wrap && "is-wrapped")} role="log" aria-live="off" aria-label="Tape: tool calls and messages, oldest first" tabindex="0" ref=${log} onScroll=${onScroll}>
            ${missing && html`<p class="tape-note">The tape of this run was not kept. The memo above is the full record.</p>`}
            ${loading && count === 0 && html`<div class="tape-note"><${Loading} label="Reading the record." /></div>`}
            ${!missing && !loading && count === 0 && html`<p class="tape-note">${live ? "Nothing on the tape yet." : "This run left nothing on the tape."}</p>`}
            ${lines.map((line) => html`<${Line} key=${line.seq} line=${line} />`)}
          </div>
        </div>
      </div>
    </section>
  `;
}
