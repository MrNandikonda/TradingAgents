// What the reader can do with a filed memo: pin it, annotate it, export it,
// print it, analyse the ticker again, delete it.
import { api, saveBlob } from "../api/client.js";
import { exportFilename } from "../api/export.js";
import { timeOfDay } from "../format.js";
import { Icon } from "../icons.js";
import { html, useEffect, useId, useState } from "../html.js";
import { hasFeature } from "../meta.js";
import { href } from "../router.js";
import { notify, notifyError } from "../store.js";

const PRO_HTML = "The printable HTML memo is a Pro export. It needs a Pro licence or an active trial; the Markdown and JSON exports are free.";

export function PinButton({ model, actions }) {
  const [busy, setBusy] = useState(false);
  const toggle = async () => {
    if (busy) return;
    setBusy(true);
    try {
      await actions.patch({ pinned: !model.pinned });
    } catch (err) {
      notifyError(err, "The pin was not saved. Try again.");
    } finally {
      setBusy(false);
    }
  };
  return html`
    <button type="button" class="button button-small" aria-pressed=${model.pinned ? "true" : "false"} onClick=${toggle} disabled=${busy} title="Pinned calls stay at the top of lists">
      <${Icon} name="pin" />
      ${model.pinned ? "Pinned" : "Pin"}
    </button>
  `;
}

export function ExportButtons({ model, meta }) {
  const [busy, setBusy] = useState("");
  const proHtml = hasFeature(meta, "export_html");

  const download = async (format) => {
    if (busy) return;
    if (format === "html" && !proHtml) {
      notify(PRO_HTML);
      return;
    }
    setBusy(format);
    try {
      const file = await api.exportRun(model.id, format, exportFilename(model, format));
      saveBlob(file.blob, file.filename);
    } catch (err) {
      if (err.status === 402) notify(PRO_HTML);
      else notifyError(err, "The export did not download. Try again.");
    } finally {
      setBusy("");
    }
  };

  const button = (format, label, extra) => html`
    <button type="button" class="button button-small" onClick=${() => download(format)} disabled=${busy === format} aria-busy=${busy === format ? "true" : null}>
      <${Icon} name="download" />
      ${label}${extra}
    </button>
  `;

  return html`
    <div class="export-group" role="group" aria-label="Export the memo">
      <span class="label">Export</span>
      ${button("md", "Markdown")}
      ${button("json", "JSON")}
      ${button("html", "HTML", html` <span class="tag">Pro</span>`)}
      <button type="button" class="button button-small" onClick=${() => window.print()}>
        <${Icon} name="print" />
        Print
      </button>
    </div>
  `;
}

export function AnalyseAgain({ model }) {
  return html`
    <a class="button button-small" href=${href("/", { ticker: model.ticker, from: model.id })}>
      <${Icon} name="refresh" />
      Analyse again
    </a>
  `;
}

/** The reader's own note on a run. Saved on request, never while typing. */
export function NoteEditor({ model, actions }) {
  const id = useId();
  const [text, setText] = useState(model.note || "");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [problem, setProblem] = useState("");
  const dirty = text !== (model.note || "");

  // A note saved elsewhere (another tab, the API) replaces an untouched draft.
  useEffect(() => {
    setText(model.note || "");
  }, [model.note]);

  const save = async (event) => {
    event.preventDefault();
    if (busy || !dirty) return;
    setBusy(true);
    setProblem("");
    setStatus("");
    try {
      await actions.patch({ note: text });
      setStatus(`Saved at ${timeOfDay(new Date())}.`);
    } catch (err) {
      setProblem(err.message || "The note was not saved. Try again.");
    } finally {
      setBusy(false);
    }
  };

  return html`
    <form class="note" onSubmit=${save}>
      <label class="label rail-title" for=${id}>Your note</label>
      <textarea
        class="textarea"
        id=${id}
        rows="3"
        maxlength="4000"
        placeholder="What you made of this call, for your own record."
        aria-describedby=${`${id}-status`}
        value=${text}
        onInput=${(event) => {
          setText(event.target.value);
          setStatus("");
        }}
      ></textarea>
      <div class="note-foot">
        <button type="submit" class="button button-small" disabled=${busy || !dirty}>${busy ? "Saving" : "Save note"}</button>
        <p class="note-status" id=${`${id}-status`} role="status">${problem ? html`<${Icon} name="alert" /> ${problem}` : status || (dirty ? "Not saved yet." : "")}</p>
      </div>
    </form>
  `;
}
