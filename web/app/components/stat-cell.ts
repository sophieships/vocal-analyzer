import { el } from '../shared/dom-helpers';

// Stat cell: a label, one figure in tabular numerals and a caption that says what the figure is
// out of ("68 %" / "of voiced time"). `metric` draws the label and figure in that metric's hue.
export function statCell(props: { label: string; value: string; caption: string; metric?: 'pitch' | 'resonance' }): HTMLElement {
  const attrs: Record<string, string> = props.metric ? { 'data-metric': props.metric } : {};
  return el('div', { class: 'va-stat', attrs, children: [
    el('p', { class: 'va-stat__label', text: props.label }),
    el('p', { class: 'va-stat__value va-num', text: props.value }),
    el('p', { class: 'va-stat__caption', text: props.caption }),
  ] });
}
