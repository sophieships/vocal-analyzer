import type { ExerciseDefinitionView, SegmentView } from '../application/generated';
import { statCell } from '../components/stat-cell';
import { liveState, median, type Band } from '../practice-logic';
import { RESONANCE_F1_F3_NAME } from '../settings-logic';
import { el } from '../shared/dom-helpers';
import { resonanceText } from './resonance-unit';

// Count capture time, including packets between paints. A gap or return to the band
// clears the warning immediately, even while the gauge holds its last reading.
export function pitchDrift(
  previous: number,
  seconds: number,
  pitch: number | null,
  band: Band | null
) {
  return pitch != null && Number.isFinite(pitch) && band && liveState(pitch, band) !== 'in'
    ? previous + seconds
    : 0;
}

export function contrastPrompt() {
  const prompt = el('p', { attrs: { 'aria-live': 'polite', tabindex: '-1' } });
  const next = el('button', {
    class: 'va-btn va-btn--secondary va-btn--dense',
    text: 'Switch to B',
    attrs: { type: 'button' },
  });
  const root = el('div', {
    class: 'va-contrast',
    attrs: { hidden: '' },
    children: [prompt, next],
  });
  return {
    root,
    next,
    show(segment: SegmentView, first: boolean) {
      root.hidden = false;
      next.hidden = !first;
      prompt.textContent = [segment.title, segment.instruction].join(' · ');
      // A held Enter must not activate Stop when the switch disappears.
      if (!first) prompt.focus({ preventScroll: true });
    },
  };
}

// Keep packet observations separate from the rolling gauge, whose window can span A and B.
export function contrastTake(exercise: ExerciseDefinitionView | null) {
  const sequence = exercise?.sequences?.find((item) => item.id === 'darker-brighter');
  if (!sequence) return null;
  const parts = sequence.segments.map(({ title }) => ({
    title,
    pitch: [] as number[],
    resonance: [] as number[],
  }));
  return {
    add(index: number | null, pitch: number | null, resonance: number | null) {
      const part = index == null ? null : parts[index];
      if (!part) return;
      if (pitch != null) part.pitch.push(pitch);
      if (resonance != null) part.resonance.push(resonance);
    },
    cells(unit: string) {
      return parts.map((part) => {
        const pitch = median(part.pitch);
        const resonance = median(part.resonance);
        return statCell({
          label: part.title!,
          value: resonance == null ? '—' : resonanceText(resonance, unit),
          caption: pitch == null ? 'Pitch unavailable' : 'Pitch ' + Math.round(pitch) + ' Hz',
        });
      });
    },
    caption:
      RESONANCE_F1_F3_NAME +
      ' and pitch are live medians for each part. A dash means no resonance reading.',
  };
}
