// Entry point: draw the app into #app. Everything else follows from the
// route (js/router.js) and the data mode (config.js).
import { App } from "./app.js";
import { html, render } from "./html.js";

const root = document.getElementById("app");
root.replaceChildren();
render(html`<${App} />`, root);
