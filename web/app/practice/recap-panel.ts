/*
 * The recap that replaces the gauges after Stop (PRACTICE.md decision 11; S10–S12). Read order is
 * decision order: the take, Listen back first with the player, the Rating (recap-rating.ts), and
 * once rated or skipped, the numbers in the Rating's place; then the next take's target (#932) and
 * the action bar's Discard and Save and analyze. It takes focus when Review the take opens it after
 * an interruption.
 */
import { actionBar } from '../components/action-bar';
import { takePlayer } from '../components/take-player';
import { clock } from '../recordings-format';
import { el } from '../shared/dom-helpers';
import type { createRecapDecision } from './recap-decision';
import type { PracticeUI } from './types';

export function buildRecap(ui: PracticeUI, decision: ReturnType<typeof createRecapDecision>) {
  ui.summaryHeadline = el('p', { class: 'va-recap__take' });
  ui.recapIntro = el('div', { class: 'va-recap__intro', children: [
    el('h2', { class: 'va-section', text: 'Listen back first' }),
    el('p', { class: 'va-caption', text: 'Hear it before you see anything about it.' }),
  ] });
  ui.recapPlayer = takePlayer({ clock: seconds => clock(seconds) ?? '0:00' });
  // Why a poor take was poor, said with no number, before the rating.
  ui.takeQualityNote = el('p', { class: 'va-caption', attrs: { hidden: '' } });
  ui.recapDelta = el('div', { class: 'va-recap__deltas' });
  // Out of the page until the rating or Skip.
  ui.numbersBlock = el('div', { class: 'va-recap__numbers', children: [
    el('div', { class: 'va-recap__figures', children: [
      ui.recapScales = el('div', { class: 'va-recap__standing' }),
      ui.summaryStats = el('div', { class: 'va-recap__stats' }),
    ] }),
    ui.recapNumbers = el('div'),
    ui.recapAfterNumbers = el('div'),
    ui.recapLane = el('div'),
  ] });
  ui.summaryActions = actionBar({ label: 'The finished take', className: 'va-action-bar--recap',
    discard: { label: 'Discard', onPress: () => void decision.discard() },
    recover: { label: 'Save and analyze', kind: 'secondary', onPress: decision.save } });
  [ui.discardBtn, ui.saveBtn] = Array.from(ui.summaryActions.querySelectorAll('button'));
  // Saving a take in a guided session also advances the ladder; say so.
  ui.saveHint = el('p', { class: 'va-caption', style: 'display:none', text: 'Saving files this take and moves you to the next stage.' });
  // Save and Discard failures report here, under the buttons the user just clicked. An alert, so it is announced.
  ui.saveError = el('p', { class: 'va-recap__error', style: 'display:none', attrs: { role: 'alert' } });
  return el('section', { class: 'va-recap', attrs: { 'data-block': 'summary', tabindex: '-1', 'aria-label': 'Take recap' }, style: 'display:none', children: [
    ui.summaryHeadline,
    ui.recapIntro,
    ui.recapPlayer.root,
    ui.takeQualityNote,
    ui.recapHeadline = el('div'),
    ui.ratingBlock,
    // The next take's target, with Keep before the reveal: beside the Save it applies to.
    ui.recapDecision = el('div'),
    ui.summaryActions,
    ui.saveHint,
    ui.saveError,
  ] });
}
