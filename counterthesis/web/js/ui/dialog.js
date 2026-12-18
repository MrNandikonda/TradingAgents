// A confirmation dialog on the native <dialog> element: the browser traps
// focus, closes on Escape and returns focus to the control that opened it.
import { html, useEffect, useId, useRef } from "../html.js";

export function ConfirmDialog({ open, title, children, confirmLabel, cancelLabel = "Cancel", busy = false, onConfirm, onCancel }) {
  const ref = useRef(null);
  const titleId = useId();
  const bodyId = useId();

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  const cancel = (event) => {
    if (event) event.preventDefault();
    if (!busy) onCancel();
  };

  return html`
    <dialog class="dialog" ref=${ref} aria-labelledby=${titleId} aria-describedby=${bodyId} onCancel=${cancel} onClose=${() => open && onCancel()}>
      <h2 class="dialog-title" id=${titleId}>${title}</h2>
      <div class="dialog-body" id=${bodyId}>${children}</div>
      <div class="dialog-actions">
        <button type="button" class="button" autofocus onClick=${cancel} disabled=${busy}>${cancelLabel}</button>
        <button type="button" class="button button-primary" onClick=${onConfirm} disabled=${busy} aria-busy=${busy ? "true" : null}>${confirmLabel}</button>
      </div>
    </dialog>
  `;
}
