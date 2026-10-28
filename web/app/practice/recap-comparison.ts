/*
 * The recap's comparisons: the take's time in the band against the recent average of comparable
 * earlier takes, its share on the contour against the last three, the ear's own last ratings, or
 * why there is nothing to compare. Only takes with a comparable context count (#954).
 */
import * as L from '../practice-logic';
import { comparableContexts, contextKey } from './take-context';
import type { Exercise, PracticeState } from './types';

type Records = PracticeState['practiceRecords'];
export interface RecapDelta { kind: 'toward' | 'away' | 'steady' | 'plain'; text: string }

const COUNT = ['', '', 'two ', 'three '];
const lastTakes = (n: number) => 'your last ' + COUNT[n] + (n === 1 ? 'take' : 'takes');
const hz = (value: number) => value.toFixed(1) + ' Hz';

function change(current: number, average: number, more: string, less: string, same: string): RecapDelta {
  const delta = L.percentDelta(current, average)!;
  const points = Math.abs(Math.round(delta.delta));
  if (delta.direction === 'up') return { kind: 'toward', text: points + ' points more ' + more };
  if (delta.direction === 'down') return { kind: 'away', text: points + ' points less ' + less };
  return { kind: 'steady', text: 'About the same ' + same };
}

/** The earlier takes of the recap's exercise, newest first. */
function sameExercise(state: PracticeState): Records {
  const recap = state.lastSummary!;
  return state.practiceRecords.filter(record => (recap.exerciseId !== null && record.exercise_id === recap.exerciseId)
    || (record.exercise ?? null) === recap.exerciseTitle);
}

/** "New target: 185.3 Hz (was 180.0 Hz). …" when the latest earlier take differs from this one only in its Anchor. */
function anchorStep(state: PracticeState): string | null {
  const latest = sameExercise(state)[0], take = state.take;
  const was = latest?.context?.target.anchor_hz, now = take?.target.anchor_hz;
  if (!latest?.context || !take || was == null || now == null || Math.round(was * 10) === Math.round(now * 10)) return null;
  if (contextKey(latest.context, false) !== contextKey(take, false)) return null;
  return 'New target: ' + hz(now) + ' (was ' + hz(was) + '). This is the first take at this target.';
}

/** The time-in-band comparison, or the one line that says why there is none. */
function bandDelta(state: PracticeState, percentInTarget: number | null, takeExercise: Exercise | null, targetLoadFailed: boolean): RecapDelta {
  const recap = state.lastSummary!;
  const comparable = state.practiceRecords.filter(record => comparableContexts(record.context, state.take));
  const average = L.recentPercentAverage(comparable, recap.exerciseTitle);
  if (percentInTarget != null && average != null) {
    const recent = 'your recent ' + Math.round(average) + ' %';
    return change(percentInTarget, average, 'time in your band than ' + recent, 'time in your band than ' + recent, 'time in your band as ' + recent);
  }
  const plain = (text: string): RecapDelta => ({ kind: 'plain', text });
  if (takeExercise && takeExercise.scoring_enabled === false) return plain('This exercise is not scored, so the numbers above stand on their own.');
  if (percentInTarget == null) return plain(targetLoadFailed
    ? "Your pitch target couldn't be loaded, so this take wasn't scored against a band. The medians still stand."
    : "No pitch band is targeted, so there's no time in your band to compare.");
  if (state.practiceRecordsFailed) return plain("Couldn't load your recent takes to compare. The numbers above stand on their own.");
  const step = anchorStep(state);
  if (step) return plain(step);
  return plain(sameExercise(state).length
    ? 'No earlier take with the same setup yet. This one starts the comparison.'
    : "This one's your first for this exercise. Future takes will compare against it.");
}

/** The on-the-contour comparison against the last three comparable takes, when the take has a share. */
function contourDelta(state: PracticeState, adherence: number | null, where: string): RecapDelta | null {
  if (adherence == null) return null;
  const earlier = state.practiceRecords.filter(record => comparableContexts(record.context, state.take)
    && typeof record.exercise_adherence === 'number').slice(0, 3);
  if (!earlier.length) return null;
  const average = earlier.reduce((sum, record) => sum + record.exercise_adherence!, 0) / earlier.length;
  const last = lastTakes(earlier.length);
  return change(adherence, average, where + ' than ' + last, where + ' than ' + last, where + ' as ' + last);
}

export function recapDeltas(state: PracticeState, takeExercise: Exercise | null, targetLoadFailed: boolean, where: string): RecapDelta[] {
  const recap = state.lastSummary!;
  const contour = contourDelta(state, recap.exerciseAdherence, where);
  return [bandDelta(state, recap.summary.percentInTarget, takeExercise, targetLoadFailed), ...(contour ? [contour] : [])];
}

/** "You heard your last three takes as 3, 3 and 4.", from the newest three rated takes of this exercise, oldest first. */
export function earHistory(state: PracticeState): string {
  const ratings = sameExercise(state).map(record => record.self_rating).filter((value): value is number => typeof value === 'number')
    .slice(0, 3).reverse();
  if (!ratings.length) return '';
  const list = ratings.length === 1 ? String(ratings[0]) : ratings.slice(0, -1).join(', ') + ' and ' + ratings.at(-1);
  return ' You heard ' + lastTakes(ratings.length) + ' as ' + list + '.';
}
