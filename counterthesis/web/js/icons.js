// The icon set: 16 px stroke icons drawn on one grid with one stroke, square
// caps and mitred joins (the same hand as the bracket mark). Icons are
// decoration by default (aria-hidden); pass `label` when an icon stands alone.
//
//   <${Icon} name="pin" />
//   <${Icon} name="close" label="Dismiss" />
import { cx, html } from "./html.js";

const PATHS = {
  menu: ["M2.5 4.5h11", "M2.5 8h11", "M2.5 11.5h11"],
  close: ["M4 4l8 8", "M12 4l-8 8"],
  check: ["M3 8.5l3.2 3.2L13 4.5"],
  "chevron-down": ["M4 6l4 4 4-4"],
  "chevron-up": ["M4 10l4-4 4 4"],
  "chevron-right": ["M6 4l4 4-4 4"],
  "arrow-left": ["M13 8H3.5", "M7 4L3 8l4 4"],
  "arrow-right": ["M3 8h9.5", "M9 4l4 4-4 4"],
  "arrow-down": ["M8 2.5v10", "M4 9l4 4 4-4"],
  external: ["M6.5 3.5h-3v9h9v-3", "M9.5 3.5h3v3", "M12.5 3.5l-5 5"],
  download: ["M8 2.5v8", "M4.5 7.5L8 11l3.5-3.5", "M3 13.5h10"],
  print: ["M4.5 6V2.5h7V6", "M4.5 11.5h-2V6h11v5.5h-2", "M4.5 9.5h7v4h-7z"],
  trash: ["M3 4.5h10", "M6.5 4.5v-2h3v2", "M4.5 4.5l.5 9h6l.5-9"],
  pin: ["M5.5 2.5h5", "M6.5 2.5v4l-2 3h7l-2-3v-4", "M8 9.5v4"],
  sun: ["M8 5.25a2.75 2.75 0 1 0 0 5.5 2.75 2.75 0 0 0 0-5.5z", "M8 1.5V3", "M8 13v1.5", "M1.5 8H3", "M13 8h1.5", "M3.4 3.4l1.1 1.1", "M11.5 11.5l1.1 1.1", "M3.4 12.6l1.1-1.1", "M11.5 4.5l1.1-1.1"],
  moon: ["M13 9.6A5.5 5.5 0 0 1 6.4 3 5.5 5.5 0 1 0 13 9.6z"],
  monitor: ["M2.5 3.5h11v7h-11z", "M8 10.5v3", "M5.5 13.5h5"],
  alert: ["M8 2.5l6 10.5H2z", "M8 6.5v3", "M8 11.1v.4"],
  info: ["M8 2.5a5.5 5.5 0 1 0 0 11 5.5 5.5 0 0 0 0-11z", "M8 7.5V11", "M8 5v.4"],
  refresh: ["M13 8a5 5 0 1 1-1.5-3.6", "M13 2.5V5h-2.5"],
  stop: ["M4.5 4.5h7v7h-7z"],
  play: ["M5.5 3.5l7 4.5-7 4.5z"],
  key: ["M5.5 8a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z", "M7.3 8.7l5.2-5.2", "M10.5 5.5l1.5 1.5", "M12.5 3.5l1 1"],
  wrap: ["M2.5 4h11", "M2.5 8h8.5a2 2 0 0 1 0 4H9", "M10.5 10.5L9 12l1.5 1.5", "M2.5 12h3.5"],
  plus: ["M8 3v10", "M3 8h10"],
  table: ["M2.5 3.5h11v9h-11z", "M2.5 6.5h11", "M2.5 9.5h11", "M6.5 3.5v9"],
  doc: ["M4 2.5h5.5L12 5v8.5H4z", "M9.5 2.5V5H12", "M6 8h4", "M6 10.5h4"],
};

export function Icon({ name, label, class: className }) {
  const paths = PATHS[name] || [];
  return html`
    <svg
      class=${cx("icon", className)}
      viewBox="0 0 16 16"
      width="16"
      height="16"
      fill="none"
      stroke="currentColor"
      stroke-width="1.5"
      stroke-linecap="square"
      stroke-linejoin="miter"
      role=${label ? "img" : null}
      aria-label=${label || null}
      aria-hidden=${label ? null : "true"}
      focusable="false"
    >
      ${paths.map((d) => html`<path d=${d} />`)}
    </svg>
  `;
}

/** The brand mark from logo.svg: two brackets and the point they argue over. */
export function BrandMark({ class: className }) {
  return html`
    <svg class=${cx("brand-mark", className)} viewBox="0 0 32 32" width="24" height="24" fill="none" aria-hidden="true" focusable="false">
      <path class="brand-mark-thesis" d="M5 14V5h9" stroke-width="3.2" stroke-linecap="square" />
      <path class="brand-mark-counter" d="M27 18v9h-9" stroke-width="3.2" stroke-linecap="square" />
      <circle class="brand-mark-point" cx="16" cy="16" r="2.8" />
    </svg>
  `;
}
