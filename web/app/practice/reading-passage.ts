import type { ReadingPassage } from '../application/generated';
import type { Exercise, PracticeState } from './types';
import { CUSTOM_PASSAGE_ID } from './segments-logic';

const sentences = new Intl.Segmenter('und', { granularity: 'sentence' });
let custom: { base: Exercise; text: string; exercise: Exercise } | undefined;

/** The selected exercise with its current supplied text, before a take freezes it. */
export function selectedExercise(state: PracticeState, passage?: ReadingPassage): Exercise | null {
  const base = state.exercisesById[state.exercise] ?? null;
  if (base?.kind !== 'phrase_read') return base;
  const text = passage?.mode === 'custom' ? passage.text.trim() : '';
  if (!text) return base;
  if (custom?.base === base && custom.text === text) return custom.exercise;

  if (custom?.text !== text) state.segmentCursors.delete(CUSTOM_PASSAGE_ID);
  const [first, ...rest] = Array.from(sentences.segment(text), ({ segment }, index) => ({
    id: `line-${index + 1}`,
    text: segment.trim(),
    advance: 'manual' as const,
  }));
  const exercise: Exercise = {
    ...base,
    sequences: [
      {
        id: CUSTOM_PASSAGE_ID,
        title: 'Custom passage',
        start: 'first',
        end: 'wrap',
        segments: [first, ...rest],
      },
    ],
  };
  custom = { base, text, exercise };
  return exercise;
}
