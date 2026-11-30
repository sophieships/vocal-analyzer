/*
 * The practice cockpit's body, one column: the stage (the take's notices, the guided session's
 * header, the exercise picker, which stays through the recap, then the gauge panel, the
 * microphone's recovery page or the recap, the sequence row, the saved note), then the
 * session context and the blocks the exercise modules add (slots.asideFooter).
 */
import { el } from '../shared/dom-helpers';
import type { PracticeSurface } from './surface';

// The blocks under the stage. The block takes no space while nothing in it shows (practice-layout.css).
function buildExtras(surface: PracticeSurface) {
  const { ui } = surface;
  // Guided-session context: the plan title, where this stage sits, and the server's rationale.
  ui.sessionContext = el('p', {
    class: 'va-practice__session-context',
    attrs: { hidden: '' },
    text: '',
  });
  ui.extras = el('div', { class: 'va-practice__extras', children: [ui.sessionContext] });
  return ui.extras;
}

export function buildHero(surface: PracticeSurface) {
  const { ui } = surface;
  ui.takeRow = el('div', { class: 'va-practice__take' });
  return el('section', {
    class: 'va-practice__body',
    attrs: { 'data-block': 'ring' },
    children: [
      el('div', {
        class: 'va-practice__stage',
        children: [
          ui.noticeSlot,
          ui.sessionBlock,
          ui.exercisePicker,
          ui.gaugePanel,
          surface.microphone.recovery,
          ui.takeRow,
          ui.recapPanel,
        ],
      }),
      buildExtras(surface),
    ],
  });
}
