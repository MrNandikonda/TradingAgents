// Form furniture: a labelled field with hint and error, and the two grouped
// controls (segmented choice, toggles). An error is shown at the field it
// belongs to and tied to the control with aria-describedby.
import { Icon } from "../icons.js";
import { cx, html, useId } from "../html.js";

function FieldError({ id, message }) {
  if (!message) return null;
  return html`<p class="field-error" id=${id}><${Icon} name="alert" /><span>${message}</span></p>`;
}

/** A single control with its label. `children` is a function that receives
 *  the attributes to spread on the control:
 *    <${Field} label="Ticker" error=${e}>${(a) => html`<input class="input" ...${a} />`}<//> */
export function Field({ label, hint, error, children, class: className }) {
  const id = useId();
  const hintId = `${id}-hint`;
  const errorId = `${id}-error`;
  const describedBy = [error && errorId, hint && hintId].filter(Boolean).join(" ") || null;
  const render = Array.isArray(children) ? children[0] : children;
  return html`
    <div class=${cx("field", className)}>
      <label class="field-label" for=${id}>${label}</label>
      ${render({ id, "aria-describedby": describedBy, "aria-invalid": error ? "true" : null })}
      <${FieldError} id=${errorId} message=${error} />
      ${hint && html`<p class="field-hint" id=${hintId}>${hint}</p>`}
    </div>
  `;
}

/** A group of controls under one legend (radios, toggles). */
export function FieldGroup({ legend, hint, error, children, class: className, groupRef }) {
  const id = useId();
  const hintId = `${id}-hint`;
  const errorId = `${id}-error`;
  const describedBy = [error && errorId, hint && hintId].filter(Boolean).join(" ") || null;
  return html`
    <fieldset class=${cx("field", "field-group", className)} aria-describedby=${describedBy} ref=${groupRef || null} tabindex="-1">
      <legend class="field-label">${legend}</legend>
      ${children}
      <${FieldError} id=${errorId} message=${error} />
      ${hint && html`<p class="field-hint" id=${hintId}>${hint}</p>`}
    </fieldset>
  `;
}

/** Native select with the app's chevron. */
export function Select({ value, onChange, options, selectRef, class: className, ...attrs }) {
  return html`
    <span class=${cx("select", className)}>
      <select ...${attrs} ref=${selectRef || null} value=${value} onChange=${(event) => onChange(event.target.value)}>
        ${options.map((option) => html`<option key=${option.value} value=${option.value} selected=${option.value === value}>${option.label}</option>`)}
      </select>
      <${Icon} name="chevron-down" />
    </span>
  `;
}

/** Radios drawn as one segmented control.
 *  options: [{ value, label, detail, icon }] */
export function Segmented({ name, value, onChange, options, small = false, iconsOnly = false, class: className }) {
  const groupName = useId();
  return html`
    <span class=${cx("segmented", small && "segmented-small", iconsOnly && "segmented-icons", className)}>
      ${options.map(
        (option) => html`
          <label class="segmented-option" key=${option.value} title=${iconsOnly ? option.label : null}>
            <input
              class="visually-hidden"
              type="radio"
              name=${name || groupName}
              value=${option.value}
              checked=${option.value === value}
              onChange=${() => onChange(option.value)}
            />
            <span class="segmented-face">
              ${option.icon && html`<${Icon} name=${option.icon} />`}
              <span class=${iconsOnly ? "visually-hidden" : null}>${option.label}</span>
              ${option.detail && html`<small>${option.detail}</small>`}
            </span>
          </label>
        `,
      )}
    </span>
  `;
}

/** A checkbox drawn as a labelled box. */
export function Toggle({ label, checked, onChange, disabled = false }) {
  return html`
    <label class="toggle">
      <input class="visually-hidden" type="checkbox" checked=${checked} disabled=${disabled} onChange=${(event) => onChange(event.target.checked)} />
      <span class="toggle-face">
        <span class="toggle-box"><${Icon} name="check" /></span>
        ${label}
      </span>
    </label>
  `;
}
