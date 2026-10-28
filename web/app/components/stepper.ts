import { el } from '../shared/dom-helpers';

const STATE_WORDS = { done: 'done', current: 'current step', upcoming: 'upcoming' } as const;

// Stepper: one static segment per step, each Done, Current or Upcoming; never a progress fill.
// The current step carries aria-current="step".
export function stepper(props: { label: string; steps: string[]; current: number }): HTMLElement {
  return el('ol', { class: 'va-stepper', attrs: { 'aria-label': props.label }, children: props.steps.map((step, i) => {
    const state = i < props.current ? 'done' : i === props.current ? 'current' : 'upcoming';
    const item = el('li', { class: 'va-stepper__step', attrs: { 'data-state': state }, children: [
      el('span', { class: 'va-stepper__segment', attrs: { 'aria-hidden': 'true' } }),
      el('span', { class: 'va-stepper__label', text: step }),
      el('span', { class: 'sr-only', text: ', ' + STATE_WORDS[state] }),
    ] });
    if (state === 'current') item.setAttribute('aria-current', 'step');
    return item;
  }) });
}
