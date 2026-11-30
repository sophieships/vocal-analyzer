/*
 * The recap's comparisons: the take's median pitch against the last comparable take's as distance
 * to the band, its share on the contour against the last three, and the ear's own last ratings.
 * Pitch and contour count only takes with a comparable context (#954); the ratings come from earlier
 * takes of the same exercise.
 */
import * as L from '../practice-logic';
import { exerciseName } from '../recordings-format';
import { comparableContexts } from './take-context';
import type { PracticeState } from './types';

type Records = PracticeState['practiceRecords'];
export interface RecapDelta {
  kind: 'inside' | 'toward' | 'away' | 'steady' | 'plain';
  text: string;
}

const COUNT = ['', '', 'two ', 'three '];
const lastTakes = (n: number) => 'your last ' + COUNT[n] + (n === 1 ? 'take' : 'takes');

function change(
  current: number,
  average: number,
  more: string,
  less: string,
  same: string
): RecapDelta {
  const delta = L.percentDelta(current, average)!;
  const points = Math.abs(Math.round(delta.delta));
  if (delta.direction === 'up') return { kind: 'toward', text: points + ' points more ' + more };
  if (delta.direction === 'down') return { kind: 'away', text: points + ' points less ' + less };
  return { kind: 'steady', text: 'About the same ' + same };
}

/** The earlier takes of the recap's exercise, newest first; a take saved without an id matches by its title as displayed. */
function sameExercise(state: PracticeState): Records {
  const recap = state.lastSummary!;
  const title = exerciseName(recap.exerciseTitle);
  return state.practiceRecords.filter(
    (record) =>
      (recap.exerciseId !== null && record.exercise_id === recap.exerciseId) ||
      exerciseName(record.exercise) === title
  );
}

/** How far `hz` sits outside `band`; 0 inside it. */
const outside = (hz: number, band: L.Band) => Math.max(0, band.low - hz, hz - band.high);

/** The take's median pitch against the newest comparable take's, as distance to `band`; null with no band or no median. */
function pitchDelta(state: PracticeState, band: L.Band | null): RecapDelta | null {
  const median = state.lastSummary!.summary.medianPitch;
  if (!band || median == null) return null;
  if (state.practiceRecordsFailed)
    return { kind: 'plain', text: "Couldn't load your earlier takes." };
  const last = state.practiceRecords.find(
    (record) =>
      comparableContexts(record.context, state.take) && typeof record.median_pitch_hz === 'number'
  );
  if (!last) return { kind: 'plain', text: 'Your first take with this band.' };
  const now = outside(median, band),
    before = outside(last.median_pitch_hz!, band);
  if (!now)
    return before
      ? { kind: 'inside', text: 'Into your band since last time' }
      : { kind: 'steady', text: 'Inside your band, like last time' };
  if (Math.abs(now - before) <= 2) return { kind: 'steady', text: 'About where it was last time' };
  const hz = Math.round(Math.abs(now - before));
  return now < before
    ? { kind: 'toward', text: hz + ' Hz toward your band since last time' }
    : { kind: 'away', text: hz + ' Hz away from your band since last time' };
}

/** The on-the-contour comparison against the last three comparable takes, when the take has a share. */
function contourDelta(
  state: PracticeState,
  adherence: number | null,
  where: string
): RecapDelta | null {
  if (adherence == null) return null;
  const earlier = state.practiceRecords
    .filter(
      (record) =>
        comparableContexts(record.context, state.take) &&
        typeof record.exercise_adherence === 'number'
    )
    .slice(0, 3);
  if (!earlier.length) return null;
  const average =
    earlier.reduce((sum, record) => sum + record.exercise_adherence!, 0) / earlier.length;
  const last = lastTakes(earlier.length);
  return change(
    adherence,
    average,
    where + ' than ' + last,
    where + ' than ' + last,
    where + ' as ' + last
  );
}

/** The pitch comparison against `band`, then the on-the-contour one, each when the take has one. */
export function recapDeltas(
  state: PracticeState,
  band: L.Band | null,
  where: string
): RecapDelta[] {
  return [
    pitchDelta(state, band),
    contourDelta(state, state.lastSummary!.exerciseAdherence, where),
  ].filter((delta): delta is RecapDelta => delta !== null);
}

/** "You heard your last three takes as 3, 3 and 4.", from the newest three rated takes of this exercise, oldest first; null with none. */
export function earHistory(state: PracticeState): string | null {
  const ratings = sameExercise(state)
    .map((record) => record.self_rating)
    .filter((value): value is number => typeof value === 'number')
    .slice(0, 3)
    .reverse();
  if (!ratings.length) return null;
  const list =
    ratings.length === 1
      ? String(ratings[0])
      : ratings.slice(0, -1).join(', ') + ' and ' + ratings.at(-1);
  return 'You heard ' + lastTakes(ratings.length) + ' as ' + list + '.';
}
