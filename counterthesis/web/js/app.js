// The app shell: masthead (mark, wordmark, navigation, licence, theme),
// the route's screen, the notice region and the footer disclaimer.
import { api } from "./api/client.js";
import { BRAND_NAME } from "./contracts.js";
import { BrandMark, Icon } from "./icons.js";
import { Component, cx, html, useEffect, useLayoutEffect, useRef, useState } from "./html.js";
import { licenceSummary, loadMeta, noticesOf } from "./meta.js";
import { focusMain } from "./page.js";
import { href, navigate, navigateTo, useRoute } from "./router.js";
import { app, createStore, notifyError, useStore } from "./store.js";
import { THEMES, readTheme, saveTheme } from "./theme.js";
import { InfoDialog } from "./ui/dialog.js";
import { Segmented } from "./ui/fields.js";
import { Notices } from "./ui/notices.js";
import { ErrorState, Loading } from "./ui/states.js";
import { Desk } from "./views/desk.js";
import { History } from "./views/history.js";
import { Login } from "./views/login.js";
import { NotFound, Pending } from "./views/pending.js";
import { Run } from "./views/run.js";

const NAV = [
  { path: "/", label: "Desk" },
  { path: "/history", label: "History" },
  { path: "/scorecard", label: "Track record" },
  { path: "/watchlists", label: "Watchlists" },
  { path: "/settings", label: "Settings" },
];

const THEME_OPTIONS = [
  { value: "system", label: "Theme: follow the system", icon: "monitor" },
  { value: "light", label: "Theme: light", icon: "sun" },
  { value: "dark", label: "Theme: dark", icon: "moon" },
];

function screenFor(route) {
  const [head, id, extra] = route.segments;
  if (!head) return html`<${Desk} route=${route} />`;
  if (head === "runs" && id && !extra) return html`<${Run} key=${id} id=${id} route=${route} />`;
  if (route.segments.length === 1) {
    if (head === "history") return html`<${History} route=${route} />`;
    if (head === "scorecard") return html`<${Pending} screen="scorecard" />`;
    if (head === "watchlists") return html`<${Pending} screen="watchlists" />`;
    if (head === "settings") return html`<${Pending} screen="settings" />`;
  }
  return html`<${NotFound} />`;
}

/** Catches a crash in a screen so the shell (and the way out) stays up. */
class ScreenBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error) {
    // The console is the only log a browser app has.
    console.error(error);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return html`
      <div class="page">
        <${ErrorState}
          title="This screen stopped working"
          error=${{ message: "Something unexpected happened while drawing this screen. Reload the page. If it happens again, the browser console has the details." }}
          onRetry=${() => window.location.reload()}
          retryLabel="Reload"
        />
      </div>
    `;
  }
}

// The switch is drawn twice (masthead and menu), so its value is shared.
const themeChoice = createStore({ theme: readTheme() });

function ThemeSwitch() {
  const theme = useStore(themeChoice, (state) => state.theme);
  const choose = (next) => themeChoice.set({ theme: saveTheme(THEMES.includes(next) ? next : "system") });
  return html`
    <fieldset class="theme-switch">
      <legend class="visually-hidden">Theme</legend>
      <${Segmented} small iconsOnly value=${theme} onChange=${choose} options=${THEME_OPTIONS} />
    </fieldset>
  `;
}

function LicencePill({ meta }) {
  const summary = licenceSummary(meta.license);
  const spoken = `Licence: ${summary.name}${summary.detail ? `, ${summary.detail}` : ""}`;
  return html`
    <a class="licence-pill" href=${href("/settings")} aria-label=${spoken} title="Licence">
      <span>${summary.name}</span>
      ${summary.detail && html`<span class="licence-pill-detail">${summary.detail}</span>`}
    </a>
  `;
}

function NavLinks({ route, onNavigate }) {
  return html`
    <ul class="nav-list">
      ${NAV.map(
        (item) => html`
          <li key=${item.path}>
            <a class="nav-link" href=${href(item.path)} aria-current=${route.path === item.path ? "page" : null} onClick=${onNavigate}>${item.label}</a>
          </li>
        `,
      )}
    </ul>
  `;
}

function Masthead({ meta, route, signedIn }) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const showNav = signedIn;
  const canSignOut = Boolean(meta.auth && meta.auth.required && meta.auth.authenticated);

  useEffect(() => setMenuOpen(false), [route.path]);

  const signOut = async () => {
    setSigningOut(true);
    try {
      await api.logout();
      await loadMeta();
    } catch (err) {
      notifyError(err, "Could not sign out. Try again.");
    } finally {
      setSigningOut(false);
    }
  };

  const signOutButton = canSignOut && html`<button type="button" class="button button-quiet button-small" onClick=${signOut} disabled=${signingOut}>Sign out</button>`;

  return html`
    <header class="masthead">
      <div class="page masthead-inner">
        <a class="brand" href=${href("/")} aria-label=${`${BRAND_NAME}: go to the Desk`} title=${versionLine(meta)}>
          <${BrandMark} />
          <span class="brand-word">${BRAND_NAME}</span>
        </a>
        ${showNav &&
        html`
          <nav class="nav" aria-label="Main">
            <${NavLinks} route=${route} />
          </nav>
        `}
        <div class="masthead-tools">
          ${showNav && html`<${LicencePill} meta=${meta} />`}
          <${ThemeSwitch} />
          ${signOutButton}
        </div>
        <button type="button" class="button button-small menu-button" aria-expanded=${menuOpen ? "true" : "false"} aria-controls="menu-panel" onClick=${() => setMenuOpen(!menuOpen)}>
          <${Icon} name=${menuOpen ? "close" : "menu"} />
          Menu
        </button>
      </div>
      <div class="page menu-panel" id="menu-panel" hidden=${!menuOpen}>
        ${showNav &&
        html`
          <nav aria-label="Main">
            <${NavLinks} route=${route} onNavigate=${() => setMenuOpen(false)} />
          </nav>
        `}
        <div class="menu-panel-tools">
          ${showNav && html`<${LicencePill} meta=${meta} />`}
          <${ThemeSwitch} />
          ${signOutButton}
        </div>
      </div>
    </header>
  `;
}

/** "Counterthesis 0.1.0, built on TradingAgents 0.2.3": shown as the brand
 *  link's tooltip. */
function versionLine(meta) {
  const brand = (meta && meta.brand) || {};
  const engine = (meta && meta.engine) || {};
  const name = `${brand.name || BRAND_NAME}${brand.version ? ` ${brand.version}` : ""}`;
  return engine.name ? `${name}, built on ${engine.name}${engine.version ? ` ${engine.version}` : ""}` : name;
}

// The compact disclaimer stays in view on every screen; the full text is one
// click away (API.md, "Notices").
function Footer({ meta }) {
  const ref = useRef(null);
  const [open, setOpen] = useState(false);
  const notices = noticesOf(meta);
  // Sticky bars above the footer (the tape) need to know how tall it is.
  useLayoutEffect(() => {
    const node = ref.current;
    if (!node) return undefined;
    const root = document.documentElement;
    const report = () => {
      const sticky = window.getComputedStyle(node).position === "sticky";
      root.style.setProperty("--footer-h", sticky ? `${node.offsetHeight}px` : "0px");
    };
    report();
    const observer = new ResizeObserver(report);
    observer.observe(node);
    window.addEventListener("resize", report);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", report);
      root.style.removeProperty("--footer-h");
    };
  }, []);

  return html`
    <footer class="footer" ref=${ref}>
      <div class="page footer-inner">
        <p class="footer-disclaimer">
          ${notices.footer}${" "}
          <button type="button" class="link-button footer-more" aria-haspopup="dialog" onClick=${() => setOpen(true)}>Full disclaimer</button>
        </p>
      </div>
    </footer>
    <${InfoDialog} open=${open} title="Disclaimer" wide onClose=${() => setOpen(false)}>
      <p>${notices.disclaimer}</p>
      ${notices.notAffiliated && html`<p>${notices.notAffiliated}</p>`}
      ${notices.noTelemetry && html`<p>${notices.noTelemetry}</p>`}
    <//>
  `;
}

function BootScreen({ error }) {
  return html`
    <div class="boot" role=${error ? null : "status"}>
      <${BrandMark} />
      <p class="boot-name">${BRAND_NAME}</p>
      ${error
        ? html`<${ErrorState} title="The app could not start" error=${error} onRetry=${() => { app.set({ boot: "loading", bootError: null }); loadMeta(); }} />`
        : html`<p class="boot-note">Opening the committee room.</p>`}
    </div>
  `;
}

export function App() {
  const boot = useStore(app, (state) => state.boot);
  const bootError = useStore(app, (state) => state.bootError);
  const meta = useStore(app, (state) => state.meta);
  const pageTitle = useStore(app, (state) => state.pageTitle);
  const route = useRoute();
  const lastPath = useRef(null);

  useEffect(() => {
    api.onUnauthorized(() => loadMeta());
    loadMeta();
  }, []);

  const authRequired = Boolean(meta && meta.auth && meta.auth.required);
  const signedIn = Boolean(meta) && (!authRequired || Boolean(meta.auth.authenticated));
  const onLogin = route.path === "/login";

  // The sign-in gate: keep the wanted route in ?next= and come back to it.
  useEffect(() => {
    if (!meta) return;
    if (!signedIn && !onLogin) {
      navigate("/login", { query: route.path === "/" ? null : { next: window.location.hash.replace(/^#/, "") }, replace: true });
    } else if (signedIn && onLogin) {
      const next = route.query.next && route.query.next.startsWith("/") && !route.query.next.startsWith("/login") ? route.query.next : "/";
      navigateTo(next, { replace: true });
    }
  }, [meta, signedIn, onLogin]);

  // A new screen starts at the top, with focus at the start of its content.
  useEffect(() => {
    if (lastPath.current !== null && lastPath.current !== route.path) {
      if (!route.query.s) window.scrollTo(0, 0);
      focusMain();
    }
    lastPath.current = route.path;
  }, [route.path]);

  if (boot !== "ready" || !meta) return html`<${BootScreen} error=${boot === "error" ? bootError : null} />`;

  let screen;
  if (!signedIn) screen = onLogin ? html`<${Login} meta=${meta} />` : html`<div class="page"><${Loading} label="Opening the sign-in screen." /></div>`;
  else if (onLogin) screen = html`<div class="page"><${Loading} /></div>`;
  else screen = screenFor(route);

  return html`
    <div class="app">
      <button type="button" class="button skip-link" onClick=${focusMain}>Skip to content</button>
      <${Masthead} meta=${meta} route=${route} signedIn=${signedIn} />
      ${api.readOnly &&
      html`
        <div class="demo-banner">
          <p class="page demo-banner-inner">
            <strong>Read-only demo.</strong>
            <span>Sample data about fictional companies. Nothing you change here is saved.</span>
          </p>
        </div>
      `}
      <main class="main" id="main" tabindex="-1">
        <${ScreenBoundary} key=${route.path}>${screen}<//>
      </main>
      <${Footer} meta=${meta} />
      <${Notices} />
      <p class="visually-hidden" role="status" aria-live="polite">${pageTitle ? `${pageTitle} screen` : ""}</p>
    </div>
  `;
}
