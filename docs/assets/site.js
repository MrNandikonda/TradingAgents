// The site's only script: the theme toggle and the mobile menu. Every page
// reads and works without it. It is loaded from <head> as a classic script so
// the saved theme is applied before the first paint.
(function () {
  var root = document.documentElement;
  var KEY = "ct.theme"; // the same key as the app, so the demo opens in the same theme
  root.classList.add("js");

  function saved() {
    try {
      var value = window.localStorage.getItem(KEY);
      return value === "light" || value === "dark" ? value : null;
    } catch (err) {
      return null; // storage can be blocked; the system theme then applies
    }
  }

  function shown() {
    var set = root.getAttribute("data-theme");
    if (set === "light" || set === "dark") return set;
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  var choice = saved();
  if (choice) root.setAttribute("data-theme", choice);

  document.addEventListener("DOMContentLoaded", function () {
    var toggle = document.querySelector("[data-theme-toggle]");
    if (toggle) {
      var describe = function () {
        toggle.setAttribute("aria-label", "Switch to the " + (shown() === "dark" ? "light" : "dark") + " theme");
      };
      toggle.addEventListener("click", function () {
        var next = shown() === "dark" ? "light" : "dark";
        root.setAttribute("data-theme", next);
        try {
          window.localStorage.setItem(KEY, next);
        } catch (err) {
          /* the choice then lasts for this page only */
        }
        describe();
      });
      describe();
    }

    var button = document.querySelector("[data-menu-button]");
    if (button) {
      var setOpen = function (open) {
        button.setAttribute("aria-expanded", open ? "true" : "false");
        root.classList.toggle("menu-open", open);
      };
      button.addEventListener("click", function () {
        setOpen(button.getAttribute("aria-expanded") !== "true");
      });
      document.addEventListener("keydown", function (event) {
        if (event.key === "Escape" && button.getAttribute("aria-expanded") === "true") {
          setOpen(false);
          button.focus();
        }
      });
    }
  });
})();
