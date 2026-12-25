import { el } from '../shared/dom-helpers';

interface SearchFieldProps {
  /** The field's accessible name, e.g. "Search recordings". */
  label: string;
  /** What the search covers, e.g. "Search names or dates". */
  placeholder: string;
  value?: string;
  onInput(value: string): void;
}

// Search field: a 44 px field with a `line` edge. The browser's own clear control stays. Event:
// onInput(value) on every change.
export function searchField(props: SearchFieldProps) {
  const input = el('input', {
    class: 'va-search__input',
    attrs: {
      type: 'search',
      'aria-label': props.label,
      placeholder: props.placeholder,
      autocomplete: 'off',
      spellcheck: 'false',
    },
    on: { input: () => props.onInput(input.value) },
  });
  input.value = props.value ?? '';
  return {
    root: el('div', { class: 'va-search', attrs: { role: 'search' }, children: [input] }),
    input,
    /** Empties the field and reports the empty value. */
    clear() {
      input.value = '';
      props.onInput('');
    },
  };
}
