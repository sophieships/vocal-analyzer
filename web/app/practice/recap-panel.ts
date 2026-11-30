/*
 * The recap that replaces the gauges after Stop (PRACTICE.md decision 11; PRACTICE-SCREENS.md
 * §Recap). Read order is decision order: the take's line (phones only), the player, the Rating
 * (recap-rating.ts), and once rated or skipped, the numbers under the Rating; then the next take's
 * target (#932). Discard and Save and analyze sit in the transport. It takes focus when Review the
 * take opens it after an interruption.
 */
import { actionBar } from '../components/action-bar';
import { takePlayer } from '../components/take-player';
import { clock } from '../recordings-format';
import { el } from '../shared/dom-helpers';
import type { createRecapDecision } from './recap-decision';
import type { PracticeUI } from './types';

export function buildRecap(ui: PracticeUI, decision: ReturnType<typeof createRecapDecision>) {
  ui.summaryHeadline = el('p', { class: 'va-recap__take' });
  ui.recapPlayer = takePlayer({ clock: (seconds) => clock(seconds) ?? '0:00' });
  // Why a poor take was poor, said with no number, before the rating.
  ui.takeQualityNote = el('p', { class: 'va-caption', attrs: { hidden: '' } });
  ui.recapDelta = el('div', { class: 'va-recap__deltas' });
  // Out of the page until the rating or Skip; tabindex -1 so Skip can hand it focus.
  ui.numbersBlock = el('div', {
    class: 'va-recap__numbers',
    attrs: { tabindex: '-1' },
    children: [
      el('div', {
        class: 'va-recap__figures',
        children: [
          (ui.recapScales = el('div', { class: 'va-recap__standing' })),
          (ui.summaryStats = el('div', { class: 'va-recap__stats' })),
        ],
      }),
      (ui.recapNumbers = el('div')),
      (ui.recapAfterNumbers = el('div')),
      (ui.recapLane = el('div')),
    ],
  });
  ui.summaryActions = actionBar({
    label: 'The finished take',
    className: 'va-action-bar--recap',
    discard: { label: 'Discard', onPress: () => void decision.discard() },
    recover: { label: 'Save and analyze', kind: 'secondary', onPress: decision.save },
  });
  [ui.discardBtn, ui.saveBtn] = Array.from(ui.summaryActions.querySelectorAll('button'));
  ui.transport.setActions(ui.summaryActions);
  // Saving a take in a guided session also advances the ladder; say so.
  ui.saveHint = el('p', {
    class: 'va-caption',
    style: 'display:none',
    text: 'Saving moves you to the next stage.',
  });
  // Save and Discard failures report here, at the end of the recap. An alert, so it is announced.
  ui.saveError = el('p', {
    class: 'va-recap__error',
    style: 'display:none',
    attrs: { role: 'alert' },
  });
  return el('section', {
    class: 'va-recap',
    attrs: { 'data-block': 'summary', tabindex: '-1', 'aria-label': 'Take recap' },
    style: 'display:none',
    children: [
      ui.summaryHeadline,
      ui.recapPlayer.root,
      ui.takeQualityNote,
      (ui.recapHeadline = el('div')),
      ui.ratingBlock,
      // The next take's target, with Keep before the reveal.
      (ui.recapDecision = el('div')),
      ui.saveHint,
      ui.saveError,
    ],
  });
}
