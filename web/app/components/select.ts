import { el } from '../shared/dom-helpers';
import { uniqueId } from './ids';
import { icon } from './icons';

interface SelectProps<Value extends string> {
  label: string;
  options: Array<{ value: Value; label: string }>;
  value: Value;
  onChange(value: Value): void;
}

// Select: a native <select> drawn as a 44 px field with a chevron; the chosen option is always
// shown whole. `control` is the <select>, for a caller whose options change after it loads.
// Event: onChange(value).
export function select<Value extends string>(
  props: SelectProps<Value>
): { root: HTMLElement; control: HTMLSelectElement } {
  const id = uniqueId('va-select');
  const control = el('select', {
    class: 'va-select',
    attrs: { id },
    children: props.options.map((option) =>
      el('option', { text: option.label, attrs: { value: option.value } })
    ),
  });
  control.value = props.value;
  control.addEventListener('change', () => props.onChange(control.value as Value));
  const root = el('div', {
    class: 'va-field',
    children: [
      el('label', { class: 'va-field__label', text: props.label, attrs: { for: id } }),
      el('span', { class: 'va-select-box', children: [control, icon('chevron-down')] }),
    ],
  });
  return { root, control };
}
