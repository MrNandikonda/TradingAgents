// Dialogs on the native <dialog> element: the browser traps focus, closes on
// Escape and returns focus to the control that opened it.
//
//   ConfirmDialog   a question with a safe choice and a consequential one
//   InfoDialog      something to read, with one way out
import { cx, html, useEffect, useId, useRef } from "../html.js";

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

/** Something to read (a disclaimer, an explanation). `wide` gives long text
 *  a reading measure. */
export function InfoDialog({ open, title, children, closeLabel = "Close", wide = false, onClose }) {
  const ref = useRef(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  return html`
    <dialog class=${cx("dialog", wide && "dialog-wide")} ref=${ref} aria-labelledby=${titleId} onClose=${() => open && onClose()}>
      <h2 class="dialog-title" id=${titleId} tabindex="-1">${title}</h2>
      <div class="dialog-body">${children}</div>
      <div class="dialog-actions">
        <button type="button" class="button" autofocus onClick=${onClose}>${closeLabel}</button>
      </div>
    </dialog>
  `;
}
