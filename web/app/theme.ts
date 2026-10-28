export type Theme = 'light' | 'dark';
/** Settings' Appearance: a saved theme, or "system" when none is saved and the device decides. */
export type Appearance = 'system' | Theme;

var STORAGE_KEY = "va-theme";

export function appearance(): Appearance {
  try {
    var saved = localStorage.getItem(STORAGE_KEY);
    if (saved === "light" || saved === "dark") {
      return saved;
    }
  } catch (e) {
    /* localStorage may be unavailable (private mode); fall through */
  }
  return "system";
}

export function preferred(): Theme {
  var saved = appearance();
  if (saved !== "system") return saved;
  try {
    if (window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches) {
      return "light";
    }
  } catch (e) {
    /* matchMedia may be unavailable; fall through */
  }
  return "dark";
}

export function apply(theme: Theme) {
  document.documentElement.setAttribute("data-theme", theme);
  // Canvas surfaces can't react to a CSS variable flip on their own — let
  // them re-resolve their palettes and repaint (timeline, charts).
  try {
    window.dispatchEvent(new CustomEvent("va-theme-change", { detail: { theme: theme } }));
  } catch (e) {
    /* CustomEvent may be unavailable in stub environments; best-effort */
  }
}

export function set(theme: Theme) {
  const next: Theme = theme === "light" ? "light" : "dark";
  // Saved before it applies, so a va-theme-change listener reads the new appearance.
  try {
    localStorage.setItem(STORAGE_KEY, next);
  } catch (e) {
    /* persistence is best-effort */
  }
  apply(next);
  return next;
}

/** Saves Settings' Appearance; "system" forgets the saved theme and follows the device. */
export function setAppearance(choice: Appearance) {
  if (choice !== "system") return set(choice);
  try {
    localStorage.removeItem(STORAGE_KEY);
  } catch (e) {
    /* persistence is best-effort */
  }
  apply(preferred());
  return get();
}

export function get(): Theme {
  return document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark";
}

export function toggle() {
  return set(get() === "dark" ? "light" : "dark");
}

export const theme = {get, set, toggle, appearance, setAppearance};
