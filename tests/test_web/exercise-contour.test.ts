import assert from 'node:assert/strict';
import test from 'node:test';
import type { ExerciseFrameScore } from '../../web/app/application/generated';
import { ingestExerciseScore } from '../../web/app/practice/exercise-contour';

// A 10 s pitch contour drawn between 160 and 200 Hz on the 560 x 64 strip.
function contour(): Parameters<typeof ingestExerciseScore>[0] {
  return {
    active: true,
    id: 'pitch-stair',
    duration: 10,
    min: 160,
    max: 200,
    within: 0,
    scored: 0,
    points: [],
    lastDot: null,
    reason: null,
  };
}

function pitchScore(within: boolean): ExerciseFrameScore {
  return {
    exercise_id: 'pitch-stair',
    metric: 'pitch_hz',
    timestamp_s: 2.5,
    observed_value: 190,
    target_value: 180,
    error: 10,
    within_target: within,
    score: 0.5,
    reasons: [],
  };
}

test('a pitch frame the voicing gate refused leaves a gap and tallies nothing', () => {
  const c = contour();

  ingestExerciseScore(c, pitchScore(true), false);

  assert.deepEqual(c.points, [null]);
  assert.equal(c.scored, 0);
  assert.equal(c.within, 0);
  assert.equal(c.lastDot, null);
});

test('a scored pitch frame tallies its verdict and plots its observed point', () => {
  const c = contour();

  ingestExerciseScore(c, pitchScore(true), true);
  ingestExerciseScore(c, pitchScore(false), true);

  assert.equal(c.scored, 2);
  assert.equal(c.within, 1);
  // 2.5 s of 10 s is x = 140; 190 Hz is 3/4 of 160-200, so y = 64 - 48 = 16.
  assert.deepEqual(c.points, [
    { x: 140, y: 16 },
    { x: 140, y: 16 },
  ]);
  assert.deepEqual(c.lastDot, { x: 140, y: 16 });
});
