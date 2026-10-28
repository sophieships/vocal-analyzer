import * as L from './settings-logic';
import { el } from './shared/dom-helpers';
import { select } from './components/select';
import { settingRow } from './settings-row';

// The installed app's Transcription group in Analysis defaults: the Whisper backend and model
// Selects, each with its save status, and the warning about a saved backend that isn't installed.
export function transcriptionGroup(rows: { backend: HTMLElement; onBackend: (value: string) => void;
  model: HTMLElement; onModel: (value: string) => void }) {
  const backend = select({ label: "Whisper backend", options: [], value: "", onChange: rows.onBackend });
  const model = select({ label: "Whisper model", options: [], value: "", onChange: rows.onModel });
  const warning = el("p", { class: "va-caption", attrs: { hidden: true } });
  const root = el("div", { class: "va-settings__group", attrs: { "data-native-settings": "", hidden: true }, children: [
    el("h3", { class: "va-setting__label", text: "Transcription" }),
    settingRow(null,
      "Auto chooses the fastest available backend on this machine: MLX on native Apple Silicon when installed, faster-whisper elsewhere.",
      backend.root, rows.backend),
    warning,
    settingRow(null,
      "Small is the default quality/speed balance for word timestamps. Smaller models are faster; larger models are heavier.",
      model.root, rows.model),
  ] });
  return { root, backend: backend.control, model: model.control, warning };
}

// The saved Whisper backend is annotated and warned about, never rewritten. When even "auto"
// is unavailable (backendAvailability fails open, so every known backend is reported
// missing), nothing on this machine can transcribe, which the warning says instead.
export function showBackendWarning(warning: HTMLElement, installed: boolean, capabilities: unknown, saved: string) {
  const unavailable = installed && !L.backendAvailability(capabilities, saved).available;
  warning.hidden = !unavailable;
  warning.textContent = !unavailable ? ""
    : !L.backendAvailability(capabilities, "auto").available
      ? "No Whisper backend is installed on this machine — transcription is unavailable."
      : "Your saved Whisper backend (" + L.whisperOptionLabel(saved)
        + ") isn't installed on this machine — install it or pick another.";
}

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
