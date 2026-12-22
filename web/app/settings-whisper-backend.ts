import * as L from './settings-logic';
import { el } from './shared/dom-helpers';
import { select } from './components/select';
import { settingRow } from './settings-row';

// The installed app's Transcription group in Analysis defaults: the Whisper backend and model
// Selects, each with its save status, and the warning about a saved backend that isn't installed.
// With no backend installed the Selects can do nothing, so a sentence saying so replaces them.
export function transcriptionGroup(rows: {
  backend: HTMLElement;
  onBackend: (value: string) => void;
  model: HTMLElement;
  onModel: (value: string) => void;
}) {
  const backend = select({
    label: 'Whisper backend',
    options: [],
    value: '',
    onChange: rows.onBackend,
  });
  const model = select({ label: 'Whisper model', options: [], value: '', onChange: rows.onModel });
  const warning = el('p', { class: 'va-caption', attrs: { hidden: true } });
  const controls = el('div', {
    class: 'va-settings__group',
    children: [
      settingRow(null, null, backend.root, rows.backend),
      settingRow(null, null, model.root, rows.model),
    ],
  });
  const root = el('div', {
    class: 'va-settings__group',
    attrs: { 'data-native-settings': '', hidden: true },
    children: [el('h3', { class: 'va-setting__label', text: 'Transcription' }), warning, controls],
  });

  // The saved Whisper backend is annotated and warned about, never rewritten. "auto" is
  // unavailable only when every known backend is reported missing (backendAvailability).
  function showStatus(capabilities: unknown, saved: string) {
    const none = !L.backendAvailability(capabilities, 'auto').available;
    controls.hidden = none;
    warning.hidden = L.backendAvailability(capabilities, saved).available;
    warning.textContent = warning.hidden
      ? ''
      : none
        ? 'No Whisper backend is installed on this computer.'
        : 'Your saved Whisper backend (' +
          L.whisperOptionLabel(saved) +
          ") isn't installed on this computer. Install it or pick another.";
  }
  return { root, backend: backend.control, model: model.control, showStatus };
}

// Populate the backend <select>, disabling + annotating any option the server
// reports as not installed. Unlike populateOptions this is capability-aware,
// so it lives apart from the plain model list. The saved value stays selected
// even when disabled — the guard is to surface, not overwrite, an
// now-unavailable saved backend.
export function populateBackendOptions(
  select: HTMLSelectElement,
  backends: string[],
  capabilities: unknown,
  saved: string
) {
  while (select.firstChild) select.removeChild(select.firstChild);
  backends.forEach(function (value) {
    const avail = L.backendAvailability(capabilities, value);
    const label = L.whisperOptionLabel(value);
    // Options can only hold text, so the annotation is appended to the
    // label text via textContent (never innerHTML).
    const text = avail.available ? label : label + ', ' + avail.annotation;
    const opt = el('option', { text: text, attrs: { value: value } });
    if (!avail.available) opt.disabled = true;
    // Keep the saved backend visibly selected even if it is disabled, so the
    // guard never silently drops the user's persisted choice.
    if (value === saved) opt.selected = true;
    select.appendChild(opt);
  });
}
