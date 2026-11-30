/*
 * The guided session's header (PRACTICE.md decision 12): a Stepper of the stages above a title
 * and a caption that say where the session is. Between takes they read "Today's session" and
 * "1 of 4 done"; while a take runs, "2 of 4: Resonance target" and "Drill, 0:48 of 2:00". The
 * whole header is one button that opens the session sheet.
 */
import { icon } from '../components/icons';
import { stepper } from '../components/stepper';
import { el, setText } from '../shared/dom-helpers';

export interface SessionHeaderModel {
  stages: string[];
  done: boolean[];
  /** The current stage's index, or -1 once every stage is done. */
  current: number;
  title: string;
  caption: string;
}

export function sessionHeader(onOpen: (opener: HTMLButtonElement) => void) {
  const title = el('span', { class: 'va-session-header__title' });
  const caption = el('span', { class: 'va-session-header__caption' });
  // A list cannot sit inside a button, so the button's hit area is stretched over the Stepper.
  const open: HTMLButtonElement = el('button', {
    class: 'va-session-header__open',
    attrs: { type: 'button', 'aria-haspopup': 'dialog' },
    on: { click: () => onOpen(open) },
    children: [
      el('span', { class: 'va-session-header__text', children: [title, caption] }),
      icon('chevron-down'),
    ],
  });
  const steps = el('div', { class: 'va-session-header__steps' });
  const root = el('div', { class: 'va-session-header', children: [steps, open] });
  let drawn = '';
  return {
    root,
    open,
    render(model: SessionHeaderModel) {
      const key = JSON.stringify([model.stages, model.done, model.current]);
      if (key !== drawn) {
        drawn = key;
        steps.replaceChildren(
          stepper({
            label: "Today's session",
            steps: model.stages,
            current: model.current,
            done: model.done,
          })
        );
      }
      setText(title, model.title);
      setText(caption, model.caption);
    },
  };
}
