// takeQuality (web/app/practice-logic.ts): a take is poor when under 40% of it had voice or when
// more than 2% of it clipped; clipping is named first.
import assert from 'node:assert/strict';
import test from 'node:test';
import { takeQuality } from '../../web/app/practice-logic';

const quality = (durationS: number, voicedS: number, clippingFraction: number) =>
  takeQuality({ durationS, voicedS, clippingFraction });

test('a mostly voiced take without much clipping is fine', () => {
  assert.deepEqual(quality(30, 25, 0), { kind: 'fine', reason: null });
  assert.equal(quality(100, 40, 0).kind, 'fine');
  assert.equal(quality(30, 25, 0.02).kind, 'fine');
  assert.equal(quality(0, 0, 0).kind, 'fine', 'a zero-length take has no share to judge');
});

test('under 40% voiced names the voicing it measured, not silence', () => {
  assert.equal(quality(100, 39, 0).kind, 'little-voice');
  assert.equal(quality(100, 39.9, 0).kind, 'little-voice');
  assert.equal(quality(40, 10, 0).reason, 'Less than half of this take was voiced.');
  assert.equal(quality(10, 0, 0).reason, 'No voiced sound was found in this take.');
});

test('clipping is named before too little voice', () => {
  assert.deepEqual(quality(30, 25, 0.06), {
    kind: 'clipping',
    reason: 'The microphone clipped often in this take; move it back or lower the gain.',
  });
  assert.equal(quality(40, 10, 0.06).kind, 'clipping');
});
