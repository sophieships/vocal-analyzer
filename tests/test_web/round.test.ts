import assert from 'node:assert/strict';
import test from 'node:test';
import { roundLikePython } from '../../web/app/application/round';

test('formant indexes round half steps to even and adjacent positions to the nearest frame', () => {
  const positions = [-1.5, -0.25, -0, 0.49999999999999994, 0.5, 0.5000000000000001, 1.5, 2.5];
  assert.deepEqual(
    positions.map((p) => roundLikePython(p, 0)),
    [-2, -0, 0, 0, 0, 1, 2, 2]
  );
});
