import { saveStatus } from './components/save-status';
import { select } from './components/select';
import catalogs from './application/catalog.json';
import type { ReadingPassage } from './application/generated';
import { loadedValue, patchPreferences, saveChange } from './settings-save';
import { settingRow } from './settings-row';
import { el } from './shared/dom-helpers';

const defaults = catalogs.preferences.reading_passage as ReadingPassage;
const maxLength = catalogs.reading_passage_max_length;

export function buildReadingPassage(refresh: () => void) {
  let shown = defaults;
  const status = saveStatus();
  const choice = select({
    label: 'Reading passage',
    options: [
      { value: 'standard', label: 'Standard' },
      { value: 'custom', label: 'Custom' },
    ],
    value: shown.mode,
    onChange: (mode) => save({ ...shown, mode }),
  });
  const input = el('textarea', {
    class: 'va-field__input va-reading-passage-input',
    attrs: { id: 'custom-reading-passage', rows: 4, 'aria-describedby': 'reading-passage-help' },
  });
  const message = el('p', {
    class: 'va-field__message',
    attrs: { id: 'reading-passage-error', role: 'alert', hidden: true },
    text: `Enter ${maxLength} characters or fewer.`,
  });
  const editor = el('div', {
    class: 'va-field',
    children: [
      el('label', {
        class: 'va-field__label',
        text: 'Custom passage text',
        attrs: { for: input.id },
      }),
      el('div', { class: 'va-field__box', children: [input] }),
      message,
      el('p', {
        class: 'va-caption',
        attrs: { id: 'reading-passage-help' },
        text: `Up to ${maxLength} characters. Leave blank to use the standard passage.`,
      }),
    ],
  });

  function showError(invalid: boolean) {
    message.hidden = !invalid;
    input.setAttribute('aria-invalid', String(invalid));
    input.setAttribute(
      'aria-describedby',
      invalid ? 'reading-passage-help reading-passage-error' : 'reading-passage-help'
    );
  }

  function show(value: ReadingPassage) {
    shown = value;
    choice.control.value = value.mode;
    editor.hidden = value.mode !== 'custom';
    input.value = value.text;
    showError(false);
    refresh();
  }

  function save(value: ReadingPassage) {
    void saveChange(status, {
      value,
      read: () => shown,
      show,
      save: () => patchPreferences({ reading_passage: value }),
      inEffect: () => 'Practice still uses your previous passage setting.',
    });
  }

  input.onchange = () => {
    const text = input.value;
    const invalid = [...text].length > maxLength;
    showError(invalid);
    if (!invalid) save({ ...shown, text });
  };
  editor.hidden = shown.mode !== 'custom';

  return {
    root: settingRow(
      null,
      null,
      el('div', { class: 'va-field', children: [choice.root, editor] }),
      status.root
    ),
    load(value = defaults) {
      if (loadedValue(status, value)) show(value);
    },
    isCustom: () => shown.mode === 'custom' && !!shown.text.trim(),
  };
}
