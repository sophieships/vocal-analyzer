// The live snapshot reference's rules: which saved take Pin uses, and what its caption and
// announcement say (web/app/practice/snapshot-reference.ts).
import assert from 'node:assert/strict';
import test from 'node:test';
import { announcement, caption, pinChoices, shape, type Reference, type SavedTake } from '../../web/app/practice/snapshot-reference';

const LIVE = 'live_lpc_f1_f3_v1';
const hz = { numeral: (v: number) => String(Math.round(v)), unit: () => 'Hz' };
const cm = { numeral: (v: number) => (17500 / v).toFixed(1), unit: () => 'cm' };
const take = (id: string, hzValue: number, timestamp: string, more: Partial<SavedTake> = {}): SavedTake =>
  ({ id, median_dispersion_hz: hzValue, timestamp, dispersion_estimator: LIVE, chain_vowel: null, chain_step: null, ...more });
const none = { vowel: null, step: null };

test('Pin skips a newer take from another estimator for the older compatible one', () => {
  const records = [take('old', 1100, '2026-10-01T10:00:00Z'), take('new', 700, '2026-10-20T10:00:00Z', { dispersion_estimator: 'lpc_v0' })];
  const choices = pinChoices(records, LIVE, none);
  assert.equal(choices.matched?.median_dispersion_hz, 1100);
  assert.equal(choices.reason, '');
});

test('Pin is unavailable, with its reason, when every saved take is from another estimator', () => {
  const choices = pinChoices([take('new', 700, '2026-10-20T10:00:00Z', { dispersion_estimator: 'lpc_v0' })], LIVE, none);
  assert.equal(choices.matched, null);
  assert.equal(choices.other, null);
  assert.equal(choices.reason, 'Pin needs a saved take from the current live estimator.');
  assert.equal(pinChoices([], LIVE, none).reason, 'Pin needs a saved take with a live resonance reading.');
});

test('Pin defaults to the take of the current vowel and step; another task is only an exploration', () => {
  const records = [
    take('ee', 1150, '2026-10-01T10:00:00Z', { chain_vowel: 'ee', chain_step: 2 }),
    take('oo', 900, '2026-10-02T10:00:00Z', { chain_vowel: 'oo', chain_step: 2 }),
  ];
  const ee = pinChoices(records, LIVE, { vowel: 'ee', step: 2 });
  assert.equal(ee.matched?.id, 'ee');
  assert.equal(ee.other?.id, 'oo');
  const step3 = pinChoices(records, LIVE, { vowel: 'ee', step: 3 });
  assert.equal(step3.matched, null);
  assert.equal(step3.other?.id, 'oo');
  assert.equal(step3.reason, 'Pin needs a saved take of ee, step 3.');
});

test('the shown unit leaves eligibility alone: Hz is checked before it is converted', () => {
  const records = [take('a', 1100, '2026-10-01T10:00:00Z')];
  assert.equal(pinChoices(records, LIVE, none).matched?.id, 'a');
  const saved: Reference = { source: 'saved', median: 1100, recordId: 'a', takenAt: 'Oct 1', task: none };
  assert.equal(caption(saved, hz), 'Live snapshot reference · saved take from Oct 1 · no vowel chain · 1100 Hz');
  assert.equal(caption(saved, cm), 'Live snapshot reference · saved take from Oct 1 · no vowel chain · 15.9 cm');
});

test('a live snapshot names the vowel, step and pitch it was taken at, whatever the task is now', () => {
  const ref: Reference = { source: 'live', median: 1180, lo: 1120, hi: 1240, task: { vowel: 'ee', step: 2 }, pitchHz: 181.4 };
  assert.equal(caption(ref, hz), 'Live snapshot reference · ee, step 2 · pitch near 181 Hz · 1180 Hz');
  assert.equal(announcement(ref, hz), 'Set Live snapshot reference · ee, step 2 · pitch near 181 Hz · 1180 Hz; the reading varied over 1120–1240 Hz');
  assert.equal(announcement(ref, cm), 'Set Live snapshot reference · ee, step 2 · pitch near 181 Hz · 14.8 cm; the reading varied over 14.1–15.6 cm');
});

test('an exploration pin says it is not the current task', () => {
  const ref: Reference = { source: 'exploration', median: 900, recordId: 'oo', takenAt: null, task: { vowel: 'oo', step: 2 } };
  assert.equal(caption(ref, hz), 'Exploration, not your current task · saved take · oo, step 2 · 900 Hz');
  assert.equal(announcement({ source: 'none' }, hz), 'Snapshot reference cleared');
});

test('a saved reference draws a tick only; a live one adds the spread arc outside the track', () => {
  const ang = (v: number) => v / 10;
  const geometry = { cx: 150, cy: 150, r: 120 };
  const saved = shape({ source: 'saved', median: 900, recordId: 'a', takenAt: null, task: none }, ang, geometry);
  // 90 degrees from the top is due right: the tick spans r - 15 to r + 15 on y = 150.
  assert.deepEqual(saved, { arc: '', tick: { x1: '255.0', y1: '150.0', x2: '285.0', y2: '150.0' } });
  const live = shape({ source: 'live', median: 900, lo: 0, hi: 900, task: none, pitchHz: null }, ang, geometry);
  assert.match(live!.arc, /^M 282(\.0+)? 150/);
  assert.equal(shape({ source: 'none' }, ang, geometry), null);
});
