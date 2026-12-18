// One import for views: Preact, its hooks and the htm template tag.
//
//   import { html, useState } from "../html.js";
//   const Hello = ({ name }) => html`<p class="hello">Hello, ${name}.</p>`;
//
// There is no build step: htm parses the templates in the browser.
import { h, render, Fragment, Component, createContext } from "../vendor/preact.module.js";
import htm from "../vendor/htm.module.js";

export {
  useCallback,
  useContext,
  useEffect,
  useErrorBoundary,
  useId,
  useLayoutEffect,
  useMemo,
  useReducer,
  useRef,
  useState,
} from "../vendor/preact-hooks.module.js";

export const html = htm.bind(h);
export { h, render, Fragment, Component, createContext };

/** Join class names, skipping anything falsy: cx("a", cond && "b"). */
export function cx(...parts) {
  return parts.filter(Boolean).join(" ");
}
