import { el } from '../shared/dom-helpers';

// Stat cell: a label, one figure in tabular numerals and a caption that says what the figure is
// out of ("68%" / "of voiced time"). `metric` draws the label and figure in that metric's hue;
// `placeholder` marks a figure that has no value yet ("– – – Hz"), drawn faint.
export function statCell(props: {
  label: string;
  value: string;
  caption: string;
  metric?: 'pitch' | 'resonance';
  placeholder?: true;
}): HTMLElement {
  const attrs: Record<string, string> = props.metric ? { 'data-metric': props.metric } : {};
  if (props.placeholder) attrs['data-placeholder'] = '';
  return el('div', {
    class: 'va-stat',
    attrs,
    children: [
      el('p', { class: 'va-stat__label', text: props.label }),
      el('p', { class: 'va-stat__value va-num', text: props.value }),
      el('p', { class: 'va-stat__caption', text: props.caption }),
    ],
  });
}
