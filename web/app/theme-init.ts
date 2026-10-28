import {apply, appearance, preferred} from './theme';

apply(preferred());
// With no saved theme (Appearance "System"), the page follows the device's setting as it changes.
try {
  window.matchMedia("(prefers-color-scheme: light)").addEventListener("change", function () {
    if (appearance() === "system") apply(preferred());
  });
} catch (e) {
  /* matchMedia may be unavailable; the theme read at load stays */
}
