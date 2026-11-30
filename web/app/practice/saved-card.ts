/*
 * The saved take's card (PRACTICE-RESONANCE.md, The saved take's card): the body of the finished
 * notice that replaces the saved take's progress notice once its result is read. It shows the
 * take's Resonance (F1–F3) summary in the unit Settings shows, or, when the result could not be
 * read, says so with Retry.
 */
import type { Contracts } from '../application/contracts';
import { durationText } from '../application/audio-length';
import { button } from '../components/button';
import { PLACEHOLDER } from '../components/live-gauge';
import { statCell } from '../components/stat-cell';
import { clock } from '../recordings-format';
import { el } from '../shared/dom-helpers';
import { RESONANCE_F1_F3_NAME as LABEL, resonanceUnitLabel } from '../settings-logic';
import { resonanceText } from './resonance-unit';

// "2:21" from a minute up, "42 s" under it.
function supportText(seconds: number) {
  const whole = Math.round(seconds);
  return whole < 60 ? durationText(whole) : clock(whole);
}

function unavailableCaption(reason: string | null | undefined) {
  return reason === 'short_support'
    ? 'Too little voice to measure: under half a second.'
    : 'Not measured for this take.';
}

/** The take's Resonance (F1–F3) as a Stat cell in `unit`; a session without the summary reads "Not measured for this take.". */
export function savedResonance(session: Contracts['Session'], unit: string): HTMLElement {
  const summary = session.result?.resonance_f1_f3?.summary;
  if (summary && summary.value_hz != null) {
    return statCell({
      label: LABEL,
      metric: 'resonance',
      value: resonanceText(summary.value_hz, unit),
      caption: 'The middle value over ' + supportText(summary.support_s) + ' of your voice.',
    });
  }
  return statCell({
    label: LABEL,
    metric: 'resonance',
    placeholder: true,
    value: PLACEHOLDER + ' ' + resonanceUnitLabel(unit),
    caption: unavailableCaption(summary?.unavailable_reason),
  });
}

/** The body shown when the take's result could not be read; Retry reads it again. */
export function savedResonanceFailed(onRetry: () => void): HTMLElement {
  return el('div', {
    class: 'va-saved-card__failed',
    children: [
      el('p', { text: "Couldn't load the take's resonance." }),
      button({ label: 'Retry', kind: 'secondary', dense: true, onPress: onRetry }),
    ],
  });
}
