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

function intervals(...shifts: number[]) {
  return shifts.flatMap((shift) => held(180, shift, 5));
}

test('paired intervals recover a constant ratio through shared drift in both orders', () => {
  const a = intervals(-12, -6, 0, 6);
  const b = intervals(-7.6, -1.3, 5, 11.3);
  assert.equal(compareVowels(a, b).reason, 'unstable');
  assert.equal(compareVowels(a, b, 'paired').shiftPct?.toFixed(2), '5.00');
  assert.equal(compareVowels(b, a, 'paired').shiftPct?.toFixed(2), '-4.76');
  assert.equal(compareVowels(a, a, 'paired').shiftPct, 0);
  assert.equal(compareVowels(a, held(202, 0), 'paired').reason, 'pitch');
});

test('paired support requires 300 ms at matching offsets and half of each voiced hold', () => {
  const a = [...held(180, 0, 15), ...held(180, 0, 5, 'low')];
  const b = [{ pitch: null, match: null }, ...held(180, 5, 19)];
  assert.equal(compareVowels(a, b).shiftPct, 5);
  assert.equal(compareVowels(a, b, 'paired').reason, 'support');
  assert.equal(compareVowels(a, held(180, 5, 30), 'paired').shiftPct, 5);
  assert.equal(compareVowels(a, held(180, 5, 31), 'paired').reason, 'support');
});

test('paired intervals reject opposing trends and changes of direction', () => {
  const a = intervals(-9, -3, 3, 9);
  const b = intervals(9, 3, -3, -9);
  assert.equal(compareVowels(a, b, 'paired').reason, 'unstable');
  assert.equal(compareVowels(b, a, 'paired').reason, 'unstable');
  assert.equal(compareVowels(held(180, 0), intervals(-6, 6, -6, 6), 'paired').reason, 'unstable');
});
