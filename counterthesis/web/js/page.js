// Page-level manners for a single-page app: the document title, and a place
// to move keyboard focus when the screen changes.
import { BRAND_NAME } from "./contracts.js";
import { useEffect } from "./html.js";
import { app } from "./store.js";

/** Set the document title for the current screen ("Desk · Counterthesis")
 *  and tell screen readers which screen opened. */
export function usePageTitle(title) {
  useEffect(() => {
    if (!title) return;
    document.title = `${title} \u00b7 ${BRAND_NAME}`;
    if (app.get().pageTitle !== title) app.set({ pageTitle: title });
  }, [title]);
}

/** Move focus to the main region (after a route change or a skip link). */
export function focusMain() {
  const main = document.getElementById("main");
  if (main) main.focus({ preventScroll: true });
}
