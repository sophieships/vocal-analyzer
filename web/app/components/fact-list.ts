import { el, type Inline, inlineNodes } from '../shared/dom-helpers';

export interface Fact {
  label: string;
  text: Inline;
}

// Fact list: short labeled facts, such as Size, Kept and Privacy, as a description list.
// `className` sets the layout: stacked in first run, label beside value in a sheet.
export function factList(facts: Fact[], className: string): HTMLElement {
  return el('dl', {
    class: className,
    children: facts.map((fact) =>
      el('div', {
        children: [
          el('dt', { class: 'va-label', text: fact.label }),
          el('dd', { class: 'va-body', children: inlineNodes(fact.text) }),
        ],
      })
    ),
  });
}
