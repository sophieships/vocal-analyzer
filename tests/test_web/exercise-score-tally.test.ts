import assert from 'node:assert/strict';
import test from 'node:test';
import { accumulateExerciseScore, onContourPercent } from '../../web/app/practice-logic';

test('a narrow moving contour frame keeps its observed value but is not tallied', () => {
  const tally = { scored: 0, within: 0 };
  const narrow = {
    metric: 'pitch_hz',
    observed_value: 180,
    within_target: false,
    error: null,
    reason: 'steps too close to score',
  };
  assert.equal(accumulateExerciseScore(tally, narrow, true), false);
  assert.equal(onContourPercent(tally.within, tally.scored), null);
  // The same frame without a reason is an ordinary miss.
  assert.equal(accumulateExerciseScore(tally, { ...narrow, reason: null }, true), true);
  assert.deepEqual(tally, { scored: 1, within: 0 });
});
