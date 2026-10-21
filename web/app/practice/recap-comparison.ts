/*
 * The recap's comparison line: the take's target-band score against the recent average of
 * comparable earlier takes, or why there is no comparison.
 */
import * as L from '../practice-logic';
import { comparableContexts } from './take-context';
import type { Exercise, PracticeState } from './types';

// Supportive one-liner for the target-band delta vs the recent average. Never
// punitive: a dip reads as "a little under", not a failure.
function recapDeltaText(delta: NonNullable<ReturnType<typeof L.percentDelta>>) {
  var avg = Math.round(delta.average);
  var mag = Math.abs(Math.round(delta.delta));
  if (delta.direction === "up") return "Up " + mag + " points from your recent " + avg + "% average.";
  if (delta.direction === "down") return "A little under your recent " + avg + "% average — some days sit lower, that's normal.";
  return "Right around your recent " + avg + "% average.";
}

export function recapComparisonText(state: PracticeState, percentInTarget: number | null, takeExercise: Exercise | null, targetLoadFailed: boolean) {
  // Delta vs the user's recent average for this exercise (loaded practice
  // records) — supportive framing. Three honest branches: a real comparison,
  // a records-fetch failure (must NOT claim "your first" to someone with
  // months of history), and a genuinely empty log.
  const recap = state.lastSummary!;
  var recentAvg = L.recentPercentAverage(state.practiceRecords.filter(record => comparableContexts(record.context, state.take)), recap.exerciseTitle);
  var delta = L.percentDelta(percentInTarget, recentAvg);
  // Records saved before take contexts existed, or under another setup, are
  // history for this exercise that is never comparable.
  const history = state.practiceRecords.some(record => (recap.exerciseId !== null && record.exercise_id === recap.exerciseId)
    || (record.exercise ?? null) === recap.exerciseTitle);
  // Six honest branches: a real comparison; a band-less take because the
  // TARGET LOAD FAILED (never claim "you target no band" behind a fetch
  // error); a band-less take because the profile targets none; a
  // records-fetch failure (must NOT claim "your first" to someone with
  // history); history with no comparable take; a genuinely empty log.
  return delta
    ? recapDeltaText(delta)
    : (takeExercise && takeExercise.scoring_enabled === false
      ? "This exercise is not scored — the medians above stand on their own."
      : percentInTarget == null
      ? (targetLoadFailed
        ? "Your pitch target couldn't be loaded, so this take wasn't scored against a band — the medians still stand."
        : "No pitch band is targeted, so there's no target-band score — the medians tell the story.")
      : state.practiceRecordsFailed
        ? "Couldn't load your recent takes to compare — the numbers above stand on their own."
        : history
        ? "No earlier take with the same setup yet — this one starts the comparison."
        : "This one's your first for this exercise — future takes will compare against it.");
}
