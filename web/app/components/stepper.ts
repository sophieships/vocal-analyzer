import { el } from '../shared/dom-helpers';

const STATE_WORDS = { done: 'done', current: 'current step', upcoming: 'upcoming' } as const;

interface StepperProps {
  label: string;
  steps: string[];
  /** The current step's index; -1 when no step is current, as when every step is done. */
  current: number;
  /** Which steps are done, when that is not simply the steps before the current one: a guided
   *  session's stages can be taken out of order. */
  done?: readonly boolean[];
}

// Stepper: one static segment per step, each Done, Current or Upcoming; never a progress fill.
// The current step carries aria-current="step".
export function stepper(props: StepperProps): HTMLElement {
  return el('ol', {
    class: 'va-stepper',
    attrs: { 'aria-label': props.label },
    children: props.steps.map((step, i) => {
      const done = props.done ? props.done[i] === true : i < props.current;
      const state = i === props.current ? 'current' : done ? 'done' : 'upcoming';
      const item = el('li', {
        class: 'va-stepper__step',
        attrs: { 'data-state': state },
        children: [
          el('span', { class: 'va-stepper__segment', attrs: { 'aria-hidden': 'true' } }),
          el('span', { class: 'va-stepper__label', text: step }),
          el('span', { class: 'va-visually-hidden', text: ', ' + STATE_WORDS[state] }),
        ],
      });
      if (state === 'current') item.setAttribute('aria-current', 'step');
      return item;
    }),
  });
}
