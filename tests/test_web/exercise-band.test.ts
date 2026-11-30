import assert from 'node:assert/strict';
import test from 'node:test';
import { exerciseBand } from '../../web/app/practice-logic';

type ExerciseArg = Parameters<typeof exerciseBand>[0];
const exercise = (fields: object) => fields as ExerciseArg;

test('an Hz tolerance widens the target span by the tolerance in Hz', () => {
  assert.deepEqual(
    exerciseBand(exercise({ targets: [{ value: 380 }, { value: 420 }], tolerance: 10 })),
    { low: 370, high: 430 }
  );
  assert.deepEqual(
    exerciseBand(
      exercise({ targets: [{ value: 180 }, { value: 200 }], tolerance: 10, tolerance_unit: 'hz' })
    ),
    { low: 170, high: 210 }
  );
});

test('a cents tolerance widens the target span by a frequency ratio', () => {
  // 100 cents is a semitone, a ratio of 2^(1/12) = 1.059463:
  // 180 / 1.059463 = 169.897 and 200 * 1.059463 = 211.893.
  const band = exerciseBand(
    exercise({
      targets: [{ value: 200 }, { value: 180 }, { value: 190 }],
      tolerance: 100,
      tolerance_unit: 'cents',
    })
  );
  assert.ok(band);
  assert.ok(Math.abs(band.low - 169.897) < 0.001, `low edge ${band.low}`);
  assert.ok(Math.abs(band.high - 211.893) < 0.001, `high edge ${band.high}`);
});
