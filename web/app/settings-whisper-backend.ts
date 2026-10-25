import * as L from './settings-logic';
import { el } from './shared/dom-helpers';

// Populate the backend <select>, disabling + annotating any option the server
// reports as not installed. Unlike populateOptions this is capability-aware,
// so it lives apart from the plain model list. The saved value stays selected
// even when disabled — the guard is to surface, not overwrite, an
// now-unavailable saved backend.
export function populateBackendOptions(select: HTMLSelectElement, backends: string[], capabilities: unknown,
  saved: string) {
  while (select.firstChild) select.removeChild(select.firstChild);
  backends.forEach(function (value) {
    var avail = L.backendAvailability(capabilities, value);
    var label = L.whisperOptionLabel(value);
    // Options can only hold text, so the annotation is appended to the
    // label text via textContent (never innerHTML).
    var text = avail.available ? label : label + " — " + avail.annotation;
    var opt = el("option", { text: text, attrs: { value: value } });
    if (!avail.available) opt.disabled = true;
    // Keep the saved backend visibly selected even if it is disabled, so the
    // guard never silently drops the user's persisted choice.
    if (value === saved) opt.selected = true;
    select.appendChild(opt);
  });
}
