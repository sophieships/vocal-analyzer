import type { ExerciseDefinitionView, SegmentView } from '../application/generated';
import { statCell } from '../components/stat-cell';
import { liveState, median, type Band } from '../practice-logic';
import { RESONANCE_F1_F3_NAME } from '../settings-logic';
import { el } from '../shared/dom-helpers';
import { contrastNote, noteRetry } from './contrast-note';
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
  const parts = sequence.segments.map(({ id, title }) => ({
    id,
    title,
    pitch: [] as number[],
    pitchedS: 0,
    resonance: [] as number[],
  }));
  const [a, b] = parts;
  let first: ReturnType<typeof contrastNote> | undefined;
  // Pitch packets lag the switch. Wait for the first frame attributed to B to freeze A.
  const firstNote = () => (first ??= contrastNote(a.pitch, a.pitchedS));
  return {
    addPitch(index: number, pitch: number, seconds: number) {
      const part = parts[index];
      part.pitch.push(pitch);
      part.pitchedS += seconds;
    },
    addResonance(value: number, captureEnd: number, currentId: string, boundary: number) {
      // The LPC median retains 30 ms frames ending up to 300 ms before this hop ends.
      if (currentId === a.id || captureEnd <= boundary + 1e-9) a.resonance.push(value);
      else if (captureEnd >= boundary + 0.33 - 1e-9) b.resonance.push(value);
    },
    note() {
      const window = firstNote();
      return typeof window === 'string' ? null : window;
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
    get caption() {
      const match = contrastNote(b.pitch, b.pitchedS, firstNote());
      const caption = RESONANCE_F1_F3_NAME + ' and pitch are live medians for each part.';
      const missing = parts.some((part) => !part.resonance.length);
      const tip = typeof match === 'string' ? ' ' + noteRetry[match] : '';
      return caption + (missing ? ' A dash means no resonance reading.' : '') + tip;
    },
  };
}
