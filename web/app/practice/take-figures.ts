/*
 * The take's figures on the Practice screen outside the recap's numbers block: the gauges'
 * readouts and live regions and the contour share. From Stop until the rating or Skip they hold
 * no pitch, resonance or percentage number (U1-03). They are emptied, not blurred: blurred text
 * stays in the accessibility tree.
 */
import { setText } from '../shared/dom-helpers';
import { renderExerciseContour } from './exercise-contour';
import type { PracticeState, PracticeUI } from './types';

export function createTakeFigures(host: { state: PracticeState; ui: PracticeUI }) {
  const { state, ui } = host;
  let held = false;

  // Every gauge idle, with its spoken readout and that readout's throttle cleared.
  function idleGauges() {
    state.gauges.forEach(function (g) {
      g.renderIdle(false);
      g._lastReadout = '';
      g._lastReadoutMs = 0;
      if (g.live) g.live.textContent = '';
    });
  }

  // Stop, or a take the server ends: empty every holder until the rating or Skip.
  function hold() {
    held = true;
    idleGauges();
    setText(ui.contourPct, '');
  }

  // The rating or Skip shows the take's figures beside the recap again.
  function show() {
    if (!held) return;
    held = false;
    renderExerciseContour(state.contour, ui);
  }

  return {
    held: () => held,
    release() {
      held = false;
    },
    idleGauges,
    hold,
    show,
  };
}
