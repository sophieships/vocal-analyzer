/*
 * The recap's ear-first gate (S10–S12): the Rating and, until the numbers show, the note that the
 * ear goes first and "Skip to the numbers". The numbers are built and put in the page under the
 * Rating only when a rating or Skip reveals them, once per take. The Rating stays with its choice
 * raised and the ear's history as its caption; choosing again re-rates the take.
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
  const ratingControl = rating({
    question: "How close did that sound to the voice you're building?",
    low: 'Far from it',
    high: 'Very close',
    onRate: (value) => void choose(value).catch(() => {}),
  });
  const skip = button({
    label: 'Skip to the numbers',
    kind: 'quiet',
    onPress: () => void choose(null).catch(() => {}),
  });
  // A failed rating write reports here, beside the rating; an alert, so it is announced.
  let ratingError = el('p', { class: 'va-recap__error', attrs: { role: 'alert', hidden: '' } });
  ui.skipRatingBtn = skip;
  ui.ratingRadios = ratingControl.radios;
  const gate = el('p', { class: 'va-caption', text: 'Rate it by ear before you see the numbers.' });
  ui.ratingBlock = el('div', {
    class: 'va-recap__rate',
    children: [ratingControl.root, gate, skip, ratingError],
  });

  function showError(error: unknown) {
    const shownError = ratingError.cloneNode(false) as HTMLParagraphElement;
    shownError.textContent = errorMessage(error);
    shownError.hidden = false;
    ratingError.replaceWith(shownError);
    ratingError = shownError;
  }

  // Write the rating to the take log row first, so a Save, its retry and recovery after a reload
  // all send it; then reveal the numbers under the Rating the first time. A failed write keeps the
  // numbers out and gives the rating back for another try. Disabling the radios for the write
  // drops their focus, so a rating hands it back to the chosen value; Skip hands it to the numbers.
  function choose(value: number | null, focus = true): Promise<void> {
    if (writing) return writing;
    ratingError.hidden = true;
    ratingControl.setDisabled(true);
    const writer = host.writer();
    writing = (
      writer && state.take
        ? writer.update({
            context: state.take,
            practice: { ...host.practice(), self_rating: value },
          })
        : Promise.resolve()
    )
      .then(
        () => {
          state.selfRating = value;
          ratingControl.setDisabled(false);
          ratingControl.setCaption(value === null ? '' : (earHistory(state) ?? ''));
          if (!shown) {
            shown = true;
            gate.remove();
            skip.remove();
            ui.ratingBlock.after(ui.numbersBlock);
            render();
            host.revealed();
          }
          if (focus) (value === null ? ui.numbersBlock : ratingControl).focus();
        },
        (error) => {
          ratingControl.setDisabled(false);
          ratingControl.set(state.selfRating);
          showError(error);
          throw error;
        }
      )
      .finally(() => {
        writing = null;
      });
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
      ratingControl.setCaption('');
      ratingError.hidden = true;
      ui.ratingBlock.replaceChildren(ratingControl.root, gate, skip, ratingError);
      ui.numbersBlock.remove();
      ui.recapScales.replaceChildren();
      ui.summaryStats.replaceChildren();
      ui.recapDelta.replaceChildren();
      ui.recapLane.replaceChildren();
    },
    /** Reveals the numbers with no rating unless one was given, as Save before rating does; rejects when the write fails. */
    ensureShown: () => (shown ? (writing ?? Promise.resolve()) : choose(state.selfRating, false)),
    shown: () => shown,
    /** The rating write under way, if any. */
    pending: () => writing,
  };
}
