// Theme preference: "system" (follow the OS), "light" or "dark".
//
// tokens.css keys the dark palette off prefers-color-scheme unless the root
// element carries data-theme. js/theme-boot.js applies the saved choice before
// first paint; this module reads, saves and changes it afterwards.
const KEY = "ct.theme";

export const THEMES = ["system", "light", "dark"];

export function readTheme() {
  try {
    const saved = window.localStorage.getItem(KEY);
    return saved === "light" || saved === "dark" ? saved : "system";
  } catch (err) {
    return "system";
  }
}

export function applyTheme(theme) {
  const root = document.documentElement;
  if (theme === "light" || theme === "dark") root.setAttribute("data-theme", theme);
  else root.removeAttribute("data-theme");
}

export function saveTheme(theme) {
  const value = THEMES.includes(theme) ? theme : "system";
  try {
    if (value === "system") window.localStorage.removeItem(KEY);
    else window.localStorage.setItem(KEY, value);
  } catch (err) {
    /* Storage can be blocked. The choice then lasts for this page only. */
  }
  applyTheme(value);
  return value;
}
