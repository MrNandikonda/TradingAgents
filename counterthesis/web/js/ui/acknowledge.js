// The first-run acknowledgement (API.md, "Notices, acknowledgement and
// presentation rules"). An install accepts the notices once, before its first
// real analysis; until then the server starts sample analyses only. The
// points are the server's own words (meta.notices.acknowledgement.points).
import { api } from "../api/client.js";
import { Icon } from "../icons.js";
import { html, useEffect, useId, useRef, useState } from "../html.js";
import { acknowledgementOf, loadMeta } from "../meta.js";

/**
 * open         show the dialog
 * onAccepted   the acceptance is recorded (meta has been reloaded)
 * onCancel     the reader chose not to accept now
 */
export function AcknowledgeDialog({ open, meta, onAccepted, onCancel }) {
  const ref = useRef(null);
  const titleId = useId();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const ack = acknowledgementOf(meta);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      setProblem("");
      dialog.showModal();
    }
    if (!open && dialog.open) dialog.close();
  }, [open]);

  const accept = async () => {
    if (busy) return;
    setBusy(true);
    setProblem("");
    try {
      await api.acknowledge(ack.version);
      await loadMeta();
      onAccepted();
    } catch (err) {
      setProblem(err.message || "The acceptance was not recorded. Try again.");
    } finally {
      setBusy(false);
    }
  };

  const cancel = (event) => {
    if (event) event.preventDefault();
    if (!busy) onCancel();
  };

  return html`
    <dialog class="dialog dialog-wide" ref=${ref} aria-labelledby=${titleId} onCancel=${cancel} onClose=${() => open && onCancel()}>
      <h2 class="dialog-title" id=${titleId} tabindex="-1" autofocus>Before the first real analysis</h2>
      <div class="dialog-body">
        <p>Read these notices and accept them once for this install. Sample tickers work without this step.</p>
        ${ack.points.length > 0 && html`<ol class="dialog-points">${ack.points.map((point, index) => html`<li key=${index}>${point}</li>`)}</ol>`}
        ${problem && html`<p class="field-error" role="alert"><${Icon} name="alert" /><span>${problem}</span></p>`}
      </div>
      <div class="dialog-actions">
        <button type="button" class="button" onClick=${cancel} disabled=${busy}>Not now</button>
        <button type="button" class="button button-primary" onClick=${accept} disabled=${busy} aria-busy=${busy ? "true" : null}>
          ${busy ? "Recording" : "I accept these notices"}
        </button>
      </div>
    </dialog>
  `;
}
