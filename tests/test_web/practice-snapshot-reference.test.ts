// The live snapshot reference's rules: which saved take Pin uses, what its caption and
// announcement say, and which gauge mark it becomes (web/app/practice/snapshot-reference.ts).
import assert from 'node:assert/strict';
import test from 'node:test';
import {
  announcement,
  caption,
  mark,
  pinChoices,
  type Reference,
  type SavedTake,
} from '../../web/app/practice/snapshot-reference';

const LIVE = 'live_lpc_f1_f3_v1';
const hz = { numeral: (v: number) => String(Math.round(v)), unit: () => 'Hz' };
const cm = { numeral: (v: number) => (17500 / v).toFixed(1), unit: () => 'cm' };
const take = (
  id: string,
  hzValue: number,
  timestamp: string,
  more: Partial<SavedTake> = {}
): SavedTake => ({
  id,
  median_dispersion_hz: hzValue,
  timestamp,
  dispersion_estimator: LIVE,
  chain_vowel: null,
  chain_step: null,
  ...more,
});
const none = { vowel: null, step: null };

test('Pin skips a newer take from another estimator for the older compatible one', () => {
  const records = [
    take('old', 1100, '2026-10-01T10:00:00Z'),
    take('new', 700, '2026-10-20T10:00:00Z', { dispersion_estimator: 'lpc_v0' }),
  ];
  const choices = pinChoices(records, LIVE, none);
  assert.equal(choices.matched?.median_dispersion_hz, 1100);
  assert.equal(choices.reason, '');
});

test('Pin is unavailable, with its reason, when every saved take is from another estimator', () => {
  const choices = pinChoices(
    [take('new', 700, '2026-10-20T10:00:00Z', { dispersion_estimator: 'lpc_v0' })],
    LIVE,
    none
  );
  assert.equal(choices.matched, null);
  assert.equal(choices.other, null);
  assert.equal(choices.reason, 'Pin needs a saved take from the current live estimator.');
  assert.equal(
    pinChoices([], LIVE, none).reason,
    'Pin needs a saved take with a live resonance reading.'
  );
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
  const saved: Reference = {
    source: 'saved',
    median: 1100,
    recordId: 'a',
    takenAt: 'Oct 1',
    task: none,
    audio: true,
  };
  assert.equal(
    caption(saved, hz),
    'The live snapshot reference is 1100 Hz from a saved take on Oct 1 (no vowel chain).'
  );
  assert.equal(
    caption(saved, cm),
    'The live snapshot reference is 15.9 cm from a saved take on Oct 1 (no vowel chain).'
  );
  assert.equal(
    caption({ ...saved, takenAt: null }, hz),
    'The live snapshot reference is 1100 Hz from a saved take (no vowel chain).'
  );
});

test('a live snapshot names the vowel, step and pitch it was taken at, whatever the task is now', () => {
  const ref: Reference = {
    source: 'live',
    median: 1180,
    lo: 1120,
    hi: 1240,
    task: { vowel: 'ee', step: 2 },
    pitchHz: 181.4,
  };
  assert.equal(
    caption(ref, hz),
    'The live snapshot reference (ee, step 2) is 1180 Hz at a pitch near 181 Hz.'
  );
  assert.equal(
    caption({ ...ref, task: none, pitchHz: null }, hz),
    'The live snapshot reference (no vowel chain) is 1180 Hz.'
  );
  assert.equal(
    announcement(ref, hz),
    'Snapshot set. The live snapshot reference (ee, step 2) is 1180 Hz at a pitch near 181 Hz. The reading varied over 1120–1240 Hz.'
  );
  assert.equal(
    announcement(ref, cm),
    'Snapshot set. The live snapshot reference (ee, step 2) is 14.8 cm at a pitch near 181 Hz. The reading varied over 14.1–15.6 cm.'
  );
});

test('an exploration pin says it is not the current task', () => {
  const ref: Reference = {
    source: 'exploration',
    median: 900,
    recordId: 'oo',
    takenAt: null,
    task: { vowel: 'oo', step: 2 },
    audio: true,
  };
  assert.equal(
    caption(ref, hz),
    'This exploration uses 900 Hz from a saved take for another task (oo, step 2).'
  );
  assert.equal(announcement({ source: 'none' }, hz), 'Snapshot reference cleared');
});

test('each reference becomes a mark naming its source, task and estimator', () => {
  const ee = { vowel: 'ee', step: 2 };
  const saved = { source: 'saved', median: 900, recordId: 'a', takenAt: null, task: ee } as const;
  const labels = { task: 'ee, step 2', estimator: 'live_lpc_f1_f3_v1' };
  assert.deepEqual(mark({ ...saved, audio: true }, LIVE), {
    variant: 'saved',
    value: 900,
    spread: null,
    source: 'saved take',
    ...labels,
  });
  // A saved take kept without its audio stays readable but says the audio is gone.
  assert.deepEqual(mark({ ...saved, audio: false }, LIVE), {
    variant: 'unavailable',
    value: 900,
    spread: null,
    source: 'saved take',
    ...labels,
  });
  assert.deepEqual(mark({ ...saved, source: 'exploration', audio: false }, LIVE), {
    variant: 'unavailable',
    value: 900,
    spread: null,
    source: 'exploration',
    ...labels,
  });
  // A live snapshot keeps the spread its reading had.
  assert.deepEqual(
    mark({ source: 'live', median: 1100, lo: 1080, hi: 1130, task: ee, pitchHz: 180 }, LIVE),
    {
      variant: 'live',
      value: 1100,
      spread: { low: 1080, high: 1130 },
      source: 'snapshot',
      ...labels,
    }
  );
  assert.deepEqual(mark({ source: 'none' }, LIVE), { variant: 'none' });
});
