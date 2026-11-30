import { el } from './shared/dom-helpers';

/**
 * A Settings row: a label and optional help text beside the row's control and its save status. A control
 * that carries its own label (a Select, a Field) passes a null label and stacks over its help.
 */
export function settingRow(
  label: string | null,
  help: string | null,
  control: HTMLElement,
  status?: HTMLElement
) {
  const helpText = help ? el('p', { class: 'va-caption', text: help }) : null;
  const controls = el('div', { class: 'va-setting__control', children: [control, status || null] });
  if (!label)
    return el('div', { class: 'va-setting va-setting--stacked', children: [controls, helpText] });
  return el('div', {
    class: 'va-setting',
    children: [
      el('div', {
        class: 'va-setting__text',
        children: [el('div', { class: 'va-setting__label', text: label }), helpText],
      }),
      controls,
    ],
  });
}

export function optionLabel(options: { value: string; label: string }[]) {
  return function (value: string) {
    const match = options.find(function (option) {
      return option.value === value;
    });
    return match ? match.label : value;
  };
}

export function populateOptions(
  select: HTMLSelectElement,
  values: string[],
  labeler?: (value: string) => string
) {
  if (!select) return;
  while (select.firstChild) select.removeChild(select.firstChild);
  values.forEach(function (value) {
    select.appendChild(
      el('option', { text: labeler ? labeler(value) : value, attrs: { value: value } })
    );
  });
}
