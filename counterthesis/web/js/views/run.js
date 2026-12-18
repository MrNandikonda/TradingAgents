// The Run screen (#/runs/<id>).
//
// In session: the docket, the memo filling in section by section, the tape
// with the running totals, and a way to cancel. Finished: the verdict at the
// head, the memo with its section index, the price chart, the reader's note,
// the exports. A run that failed or was cancelled keeps its docket and
// whatever was filed, says what happened and offers to run again.
import { api } from "../api/client.js";
import { isTerminal } from "../contracts.js";
import { Icon } from "../icons.js";
import { html, useEffect, useMemo, useRef, useState } from "../html.js";
import { sectionsOf, teamsOf, useMeta } from "../meta.js";
import { usePageTitle } from "../page.js";
import { href, navigate } from "../router.js";
import { noRatingWord, ratingNoun, ratingText, scaleName } from "../rating-words.js";
import { docketOf } from "../run-model.js";
import { useRunSession } from "../run-session.js";
import { notify, notifyError } from "../store.js";
import { ConfirmDialog } from "../ui/dialog.js";
import { Callout, ErrorState, InlineNote, Loading } from "../ui/states.js";
import { Docket, ProgressStrip } from "../run/docket.js";
import { AnalyseAgain, ExportButtons, NoteEditor, PinButton } from "../run/filing.js";
import { FiledHead, LiveHead } from "../run/head.js";
import { Contents, Memo } from "../run/memo.js";
import { contentsOf, outlineOf } from "../run/outline.js";
import { PriceChart } from "../run/price-chart.js";
import { Tape, useElapsed } from "../run/tape.js";

function prefersReducedMotion() {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** Scroll to a memo section and put keyboard focus on its heading. */
function jumpTo(key) {
  const target = document.getElementById(`s-${key}`);
  if (!target) return false;
  target.scrollIntoView({ block: "start", behavior: prefersReducedMotion() ? "auto" : "smooth" });
  const heading = document.getElementById(`h-${key}`);
  if (heading) heading.focus({ preventScroll: true });
  return true;
}

/** The section the reader is in, for the contents list: the last one whose
 *  head has passed the upper third of the window. */
function useCurrentSection(keys, enabled) {
  const [current, setCurrent] = useState(null);
  const joined = keys.join(" ");
  useEffect(() => {
    if (!enabled || !joined) {
      setCurrent(null);
      return undefined;
    }
    const order = joined.split(" ");
    let frame = 0;
    const read = () => {
      frame = 0;
      const line = window.innerHeight * 0.3;
      let best = null;
      let bestTop = -Infinity;
      for (const key of order) {
        const node = document.getElementById(`s-${key}`);
        if (!node) continue;
        const top = node.getBoundingClientRect().top;
        // Voices of a spread start level: the first one named wins.
        if (top <= line && top > bestTop) {
          best = key;
          bestTop = top;
        }
      }
      setCurrent(best);
    };
    const schedule = () => {
      if (!frame) frame = window.requestAnimationFrame(read);
    };
    read();
    window.addEventListener("scroll", schedule, { passive: true });
    window.addEventListener("resize", schedule);
    return () => {
      window.cancelAnimationFrame(frame);
      window.removeEventListener("scroll", schedule);
      window.removeEventListener("resize", schedule);
    };
  }, [joined, enabled]);
  return current;
}

function RunView({ session, meta, route }) {
  const { model, actions } = session;
  const [filedView, setFiledView] = useState(model.status === "completed");
  const [ask, setAsk] = useState(""); // "cancel" | "delete" | ""
  const [busy, setBusy] = useState("");
  const wasLive = session.liveAtOpen;
  const deepLinked = useRef(false);
  const elapsed = useElapsed(model, session.clock);

  usePageTitle(`${model.ticker} ${model.trade_date}`);

  const teams = teamsOf(meta);
  const sections = sectionsOf(meta);
  const docket = useMemo(() => docketOf(model, teams, sections), [model.agents, model.sections, teams, sections]);
  const completed = model.status === "completed";
  const filed = completed && filedView;
  const live = !isTerminal(model.status);
  const parts = useMemo(() => outlineOf(model, docket, sections, { decisionFirst: filed }), [model.sections, model.agents, docket, sections, filed]);
  const contents = useMemo(() => contentsOf(parts), [parts]);
  const current = useCurrentSection(contents.flatMap((part) => part.items.map((item) => item.key)), filed);

  // The committee finished while this screen was open. If the reader is at
  // the head of the page the finished memo replaces the live one at once;
  // if they are reading further down, nothing moves until they ask.
  useEffect(() => {
    if (completed && wasLive && !filedView && window.scrollY < 160) setFiledView(true);
  }, [completed]);

  // A link to one section (#/runs/<id>?s=<key>) opens at that section.
  useEffect(() => {
    if (deepLinked.current || !route.query.s) return;
    if (jumpTo(route.query.s)) deepLinked.current = true;
  }, [route.query.s, model.sections]);

  const jump = (key) => {
    navigate(`/runs/${model.id}`, { query: { s: key }, replace: true });
    jumpTo(key);
  };

  const openFiled = () => {
    setFiledView(true);
    window.scrollTo(0, 0);
    const title = document.getElementById("run-title");
    if (title) title.focus({ preventScroll: true });
  };

  const confirmCancel = async () => {
    setBusy("cancel");
    try {
      await actions.cancel();
      setAsk("");
    } catch (err) {
      setAsk("");
      notifyError(err, "The run could not be cancelled. Try again.");
    } finally {
      setBusy("");
    }
  };

  const confirmDelete = async () => {
    setBusy("delete");
    try {
      await actions.remove();
      setAsk("");
      notify(`${model.ticker} ${model.trade_date} was deleted.`);
      navigate("/");
    } catch (err) {
      setAsk("");
      notifyError(err, "The run could not be deleted. Try again.");
    } finally {
      setBusy("");
    }
  };

  const runAgain = async () => {
    if (busy) return;
    setBusy("rerun");
    try {
      const next = await actions.rerun();
      navigate(`/runs/${next.id}`);
    } catch (err) {
      notifyError(err, "The new run did not start. Try again from the Desk.");
    } finally {
      setBusy("");
    }
  };

  const deleteButton = html`
    <button type="button" class="button button-small button-quiet" onClick=${() => setAsk("delete")}>
      <${Icon} name="trash" />
      Delete
    </button>
  `;
  const runAgainButton = html`
    <button type="button" class="button button-small" onClick=${runAgain} disabled=${busy === "rerun"} aria-busy=${busy === "rerun" ? "true" : null}>
      <${Icon} name="refresh" />
      ${busy === "rerun" ? "Starting" : "Run again"}
    </button>
  `;

  const docked = !filed && (live || wasLive);
  const tape = html`<${Tape} model=${model} tape=${session.tape} elapsed=${elapsed} docked=${docked} live=${live || wasLive} onLoad=${actions.loadTape} />`;

  let head;
  if (filed) {
    head = html`
      <${FiledHead}
        model=${model}
        meta=${meta}
        chart=${html`<${PriceChart} ticker=${model.ticker} tradeDate=${model.trade_date} isDemo=${model.is_demo} />`}
        actions=${html`
          <${PinButton} model=${model} actions=${actions} />
          <${ExportButtons} model=${model} meta=${meta} />
          <${AnalyseAgain} model=${model} />
          ${deleteButton}
        `}
      />
    `;
  } else {
    const lost = live && (session.conn === "lost" || session.conn === "reconnecting");
    head = html`
      <${LiveHead}
        model=${model}
        meta=${meta}
        docket=${docket}
        actions=${live
          ? html`
              <button type="button" class="button button-small" onClick=${() => setAsk("cancel")} disabled=${session.cancelRequested}>
                <${Icon} name="stop" />
                ${session.cancelRequested ? "Cancelling" : "Cancel run"}
              </button>
            `
          : completed
            ? null
            : html`${runAgainButton}${deleteButton}`}
      >
        ${session.cancelRequested && live && html`<${InlineNote} role="status">Cancelling. The committee stops when the model call in progress returns.<//>`}
        ${lost && html`<${InlineNote} icon="alert" role="status">The connection to the server dropped. Reconnecting; the run itself carries on.<//>`}
        ${model.status === "failed" &&
        html`
          <${Callout} tone="problem" title="This run failed before a memo was filed" role="alert">
            <p>${model.error || "The server did not record a reason."}</p>
            ${model.error_code && html`<p class="quiet">Code: <code>${model.error_code}</code></p>`}
            <p class="quiet">Whatever was filed before it stopped is kept below. Running again starts a new analysis with the same ticker, date and settings.</p>
          <//>
        `}
        ${model.status === "cancelled" &&
        html`
          <${Callout} tone="info" title="This run was cancelled">
            <p>No ${ratingNoun()} was filed. What the committee had written before it stopped is kept below.</p>
          <//>
        `}
      <//>
    `;
  }

  return html`
    <div class=${`page run ${filed ? "is-filed" : "is-live"}`}>
      ${head}
      ${completed &&
      !filed &&
      html`
        <div class="filed-bar" role="status">
          <p><strong>The memo is filed.</strong> ${scaleName()}: ${model.rating ? ratingText(model.rating) : noRatingWord()}.</p>
          <button type="button" class="button button-primary button-small" onClick=${openFiled}>Open the finished memo</button>
        </div>
      `}
      <div class="run-body">
        <aside class="rail">
          ${filed
            ? html`
                <${Contents} contents=${contents} runId=${model.id} onJump=${jump} current=${current} />
                <${NoteEditor} model=${model} actions=${actions} />
              `
            : html`<${Docket} docket=${docket} runId=${model.id} onJump=${jump} />`}
        </aside>
        <div class="run-main">
          ${filed
            ? html`
                <details class="contents-fold">
                  <summary><span class="label">Contents</span><${Icon} name="chevron-down" /></summary>
                  <${Contents} contents=${contents} runId=${model.id} onJump=${jump} current=${current} headingId="contents-fold-title" />
                </details>
              `
            : !completed && html`<${ProgressStrip} model=${model} docket=${docket} onJump=${jump} />`}
          <${Memo} model=${model} parts=${parts} live=${!filed && (live || wasLive)} />
          ${filed && html`<div class="note-fold"><${NoteEditor} model=${model} actions=${actions} /></div>`}
          ${!docked && tape}
        </div>
      </div>
      <p class="visually-hidden" role="status" aria-live="polite">${session.said}</p>
    </div>
    ${docked && tape}

    <${ConfirmDialog} open=${ask === "cancel"} title="Cancel this run?" confirmLabel=${busy === "cancel" ? "Cancelling" : "Cancel run"} cancelLabel="Keep running" busy=${busy === "cancel"} onConfirm=${confirmCancel} onCancel=${() => setAsk("")}>
      <p>The committee stops when the model call in progress returns. What has been filed so far is kept.</p>
      ${!model.is_demo && html`<p>Tokens already used are still billed by your model provider.</p>`}
    <//>
    <${ConfirmDialog} open=${ask === "delete"} title="Delete this run?" confirmLabel=${busy === "delete" ? "Deleting" : "Delete run"} cancelLabel="Keep it" busy=${busy === "delete"} onConfirm=${confirmDelete} onCancel=${() => setAsk("")}>
      <p>The memo for ${model.ticker} on ${model.trade_date}, its tape and your note are removed from this install. This cannot be undone.</p>
      ${live && html`<p>The run is still in session; it is cancelled first.</p>`}
    <//>
  `;
}

export function Run({ id, route }) {
  const meta = useMeta();
  const session = useRunSession(id);
  usePageTitle(session.phase === "ready" ? null : "Run");

  if (session.phase === "error") {
    const missing = session.error && session.error.status === 404;
    return html`
      <div class="page">
        <${ErrorState}
          title=${missing ? "This run is not on file" : "The run did not load"}
          error=${missing ? { message: "It may have been deleted, or the link is out of date." } : session.error}
          onRetry=${missing ? null : session.actions && session.actions.retry}
        >
          <a class="button" href=${href("/history")}>Open History</a>
          <a class="button button-quiet" href=${href("/")}>Go to the Desk</a>
        <//>
      </div>
    `;
  }
  if (session.phase !== "ready" || !session.model || !session.actions) {
    return html`<div class="page"><${Loading} label="Opening the run." /></div>`;
  }
  return html`<${RunView} session=${session} meta=${meta} route=${route} />`;
}
