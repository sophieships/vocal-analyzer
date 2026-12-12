import assert from 'node:assert/strict';
import test from 'node:test';
import { compareVowels } from '../../benchmarks/contrast-vowels';

function held(pitch: number, shift: number, count = 20, confidence = 'high') {
  return Array.from({ length: count }, () => ({ pitch, match: { confidence, shift_pct: shift } }));
}

test('the trial compares calibrated vowels in either order and ignores off-note frames', () => {
  const a = held(180, -4);
  const b = [...held(185, 8, 15, 'moderate'), ...held(215, -9, 10)];
  assert.equal(compareVowels(a, a).shiftPct, 0);
  assert.equal(compareVowels(a, b).shiftPct, 12.5);
  assert.equal(compareVowels(b, a).shiftPct?.toFixed(2), '-11.11');
});

test('an apparent change gets a specific retry cue when evidence is missing', () => {
  const a = held(180, 0);
  const noMatch = { pitch: 180, match: null };
  const cases = [
    { b: held(180, 5, 14), reason: 'short' },
    { b: held(202, 5), reason: 'pitch' },
    { b: [...held(160, 5, 10), ...held(200, 5, 10)], reason: 'pitch' },
    { b: held(180, 5, 20, 'low'), reason: 'support' },
    { b: [...held(180, 5, 14), noMatch], reason: 'support' },
    { b: [...held(180, -5, 10), ...held(180, 5, 10)], reason: 'unstable' },
  ];
  for (const { b, reason } of cases) {
    const result = compareVowels(a, b);
    assert.equal(result.shiftPct, null);
    assert.equal(result.reason, reason);
    assert.ok(result.retry);
  }
});
