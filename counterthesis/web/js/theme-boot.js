// Applies the saved theme before first paint. Loaded as a classic script from
// <head> (the Content-Security-Policy forbids inline scripts). Keep it tiny and
// dependency-free; js/theme.js owns everything else about themes.
(function () {
  try {
    var saved = window.localStorage.getItem("ct.theme");
    if (saved === "light" || saved === "dark") {
      document.documentElement.setAttribute("data-theme", saved);
    }
  } catch (err) {
    /* Storage can be blocked; the system theme then applies. */
  }
})();
