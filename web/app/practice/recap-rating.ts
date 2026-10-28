/*
 * The recap's ear-first gate (S10–S12): the Rating, "Skip to the numbers", and the line that
 * replaces them once the numbers show ("Your ear: 4 of 5. … Change"). The numbers are built and put
 * in the page only when a rating or Skip reveals them, once per take; Change re-rates the take
 * with the numbers in view.
 */
import type { PracticeRecordCreate2 } from '../application/generated';
import { button } from '../components/button';
import { rating } from '../components/rating';
import { el, errorMessage } from '../shared/dom-helpers';
import type { TakeWriter } from '../application/take-log';
import { earHistory } from './recap-comparison';
import type { PracticeState, PracticeUI } from './types';

export interface RecapRatingHost {
  state: PracticeState;
  ui: PracticeUI;
  writer(): TakeWriter | null;
  /** The take's record fields, with every stopped module's fields null. */
  practice(): Partial<PracticeRecordCreate2>;
  /** After the numbers are in the page. */
  revealed(): void;
}

export function createRecapRating(host: RecapRatingHost) {
  const { state, ui } = host;
  let shown = false;
  let render = () => {};
  let writing: Promise<void> | null = null;
  const ratingControl = rating({ question: "How close did that sound to the voice you're building?",
    caption: 'Go with your first impression after listening.', low: 'Far from it', high: 'Very close',
    onRate: value => void choose(value).catch(() => {}) });
  const skip = button({ label: 'Skip to the numbers', kind: 'quiet', onPress: () => void choose(null).catch(() => {}) });
  // A failed rating write reports here, beside the rating; an alert, so it is announced.
  let ratingError = el('p', { class: 'va-recap__error', attrs: { role: 'alert', hidden: '' } });
  ui.skipRatingBtn = skip;
  ui.ratingRadios = ratingControl.radios;
  ui.ratingBlock = el('div', { class: 'va-recap__rate', children: [
    ratingControl.root,
    el('p', { class: 'va-caption', text: "Your ear goes first. The numbers follow once you've rated." }),
    skip,
    ratingError,
  ] });
  const earText = el('p', { class: 'va-recap__ear-text', attrs: { tabindex: '-1' } });
  const change = button({ label: 'Change', kind: 'quiet', dense: true, onPress: () => {
    earLine.replaceWith(ratingControl.root);
    ratingControl.set(state.selfRating);
    ratingControl.focus();
  } });
  const earLine = el('div', { class: 'va-recap__ear', children: [earText, change] });

  function showEar() {
    earText.textContent = state.selfRating === null ? 'You skipped the rating.'
      : 'Your ear: ' + state.selfRating + ' of 5.' + earHistory(state);
    change.textContent = state.selfRating === null ? 'Rate it' : 'Change';
  }

  function showError(error: unknown) {
    const shownError = ratingError.cloneNode(false) as HTMLParagraphElement;
    shownError.textContent = errorMessage(error);
    shownError.hidden = false;
    ratingError.replaceWith(shownError);
    ratingError = shownError;
  }

  // Write the rating to the take log row first, so a Save, its retry and recovery after a reload
  // all send it; then reveal the numbers, or after Change, show the new rating in the line. A
  // failed write keeps the numbers out and gives the rating back for another try.
  function choose(value: number | null, focus = true): Promise<void> {
    if (writing) return writing;
    ratingError.hidden = true;
    ratingControl.setDisabled(true);
    const writer = host.writer();
    writing = (writer && state.take ? writer.update({ context: state.take, practice: { ...host.practice(), self_rating: value } }) : Promise.resolve())
      .then(() => {
        state.selfRating = value;
        ratingControl.setDisabled(false);
        showEar();
        if (!shown) {
          shown = true;
          render();
          ui.numbersBlock.prepend(earLine);
          ui.ratingBlock.replaceWith(ui.numbersBlock);
          ui.recapIntro.hidden = true;
          host.revealed();
        } else ratingControl.root.replaceWith(earLine);
        if (focus) earText.focus();
      }, error => {
        ratingControl.setDisabled(false);
        ratingControl.set(state.selfRating);
        showError(error);
        throw error;
      })
      .finally(() => { writing = null; });
    return writing;
  }

  return {
    /** A fresh recap: no rating, the numbers out of the page, and `draw` to build them on reveal. */
    reset(draw: () => void) {
      shown = false;
      render = draw;
      state.selfRating = null;
      ratingControl.set(null);
      ratingControl.setDisabled(false);
      ratingError.hidden = true;
      if (!ui.ratingBlock.contains(ratingControl.root)) ui.ratingBlock.prepend(ratingControl.root);
      if (ui.numbersBlock.isConnected) ui.numbersBlock.replaceWith(ui.ratingBlock);
      earLine.remove();
      ui.recapIntro.hidden = false;
      ui.recapScales.replaceChildren();
      ui.summaryStats.replaceChildren();
      ui.recapDelta.replaceChildren();
    },
    /** Reveals the numbers with no rating unless one was given, as Save before rating does; rejects when the write fails. */
    ensureShown: () => (shown ? writing ?? Promise.resolve() : choose(state.selfRating, false)),
    shown: () => shown,
    /** The rating write under way, if any. */
    pending: () => writing,
  };
}
