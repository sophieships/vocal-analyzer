/*
 * Theme switching for the redesign (dark "console" / light "schematic").
 *
 * Load this SYNCHRONOUSLY in <head>, before the stylesheet and body, so the
 * pre-paint call below sets data-theme before the first paint (no flash of the
 * wrong theme). It also exposes window.vaTheme for a toggle control wired up
 * after DOM ready. Self-contained vanilla JS — no build step.
 */
(function () {
  "use strict";

  var STORAGE_KEY = "va-theme";

  function preferred() {
    try {
      var saved = localStorage.getItem(STORAGE_KEY);
      if (saved === "light" || saved === "dark") {
        return saved;
      }
    } catch (e) {
      /* localStorage may be unavailable (private mode); fall through */
    }
    try {
      if (window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches) {
        return "light";
      }
    } catch (e) {
      /* matchMedia may be unavailable; fall through */
    }
    return "dark";
  }

  function apply(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    // Canvas surfaces can't react to a CSS variable flip on their own — let
    // them re-resolve their palettes and repaint (timeline, charts).
    try {
      window.dispatchEvent(new CustomEvent("va-theme-change", { detail: { theme: theme } }));
    } catch (e) {
      /* CustomEvent may be unavailable in stub environments; best-effort */
    }
  }

  // Pre-paint: synchronous top-level call so the theme is correct before render.
  apply(preferred());

  function set(theme) {
    var next = theme === "light" ? "light" : "dark";
    apply(next);
    try {
      localStorage.setItem(STORAGE_KEY, next);
    } catch (e) {
      /* persistence is best-effort */
    }
    return next;
  }

  function get() {
    return document.documentElement.getAttribute("data-theme") || "dark";
  }

  function toggle() {
    return set(get() === "dark" ? "light" : "dark");
  }

  window.vaTheme = { get: get, set: set, toggle: toggle };
})();
