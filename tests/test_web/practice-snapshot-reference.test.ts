// Pin eligibility and accessible captions for live and saved marks.
import assert from 'node:assert/strict';
import test from 'node:test';
import {
  announcement,
  caption,
  compareMicrophones,
  pinChoices,
  type Microphone,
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
const sameMicrophone = (): Microphone => 'same';

test('Pin skips a newer take from another estimator for the older compatible one', () => {
  const records = [
    take('old', 1100, '2026-10-01T10:00:00Z'),
    take('new', 700, '2026-10-20T10:00:00Z', { dispersion_estimator: 'lpc_v0' }),
  ];
  const choices = pinChoices(records, LIVE, none, sameMicrophone);
  assert.equal(choices.matched?.median_dispersion_hz, 1100);
  assert.equal(choices.reason, '');
});

test('Pin is unavailable, with its reason, when every saved take is from another estimator', () => {
  const choices = pinChoices(
    [take('new', 700, '2026-10-20T10:00:00Z', { dispersion_estimator: 'lpc_v0' })],
    LIVE,
    none,
    sameMicrophone
  );
  assert.equal(choices.matched, null);
  assert.equal(choices.other, null);
  assert.equal(choices.reason, 'Pin needs a saved take from the current live estimator.');
  assert.equal(
    pinChoices([], LIVE, none, sameMicrophone).reason,
    'Pin needs a saved take with a live resonance reading.'
  );
});

test('Pin defaults to the take of the current vowel and step; another task is only an exploration', () => {
  const records = [
    take('ee', 1150, '2026-10-01T10:00:00Z', { chain_vowel: 'ee', chain_step: 2 }),
    take('oo', 900, '2026-10-02T10:00:00Z', { chain_vowel: 'oo', chain_step: 2 }),
  ];
  const ee = pinChoices(records, LIVE, { vowel: 'ee', step: 2 }, sameMicrophone);
  assert.equal(ee.matched?.id, 'ee');
  assert.equal(ee.other?.id, 'oo');
  const step3 = pinChoices(records, LIVE, { vowel: 'ee', step: 3 }, sameMicrophone);
  assert.equal(step3.matched, null);
  assert.equal(step3.other?.id, 'oo');
  assert.equal(step3.reason, 'Pin needs a saved take of ee, step 3.');
});

test('a saved mark outside a chain uses the display unit after matching in Hz', () => {
  const records = [take('a', 1100, '2026-10-01T10:00:00Z')];
  assert.equal(pinChoices(records, LIVE, none, sameMicrophone).matched?.id, 'a');
  const saved: Reference = {
    source: 'saved',
    median: 1100,
    recordId: 'a',
    takenAt: 'Oct 1',
    task: none,
    audio: true,
    otherTask: false,
    microphone: 'same',
  };
  assert.equal(
    caption(saved, hz, LIVE),
    'Your mark is 1100 Hz from a saved take outside a vowel chain, recorded Oct 1. Measured with live_lpc_f1_f3_v1.'
  );
  assert.equal(
    announcement(saved, cm),
    'Your mark is 15.9 cm from a saved take outside a vowel chain, recorded Oct 1.'
  );
});

test('a snapshot announces pitch in Hz and its range in the chosen display unit', () => {
  const ref: Reference = {
    source: 'live',
    median: 1180,
    lo: 1120,
    hi: 1240,
    task: { vowel: 'ee', step: 1 },
    pitchHz: 180.4,
  };
  assert.equal(
    caption(ref, cm, LIVE),
    'Your mark is 14.8 cm from a live snapshot on “ee” step 1, pitch near 180 Hz. Measured with live_lpc_f1_f3_v1.'
  );
  assert.equal(
    announcement(ref, hz),
    'Your mark is 1180 Hz from a live snapshot on “ee” step 1, pitch near 180 Hz. The reading varied over 1120–1240 Hz.'
  );
  assert.equal(
    announcement(ref, cm),
    'Your mark is 14.8 cm from a live snapshot on “ee” step 1, pitch near 180 Hz. The reading varied over 14.1–15.6 cm.'
  );
});

test('a live mark omits missing pitch and range', () => {
  const ref: Reference = {
    source: 'live',
    median: 1180,
    lo: null,
    hi: null,
    task: { vowel: 'ee', step: 1 },
    pitchHz: null,
  };
  assert.equal(
    caption(ref, hz, LIVE),
    'Your mark is 1180 Hz from a live snapshot on “ee” step 1. Measured with live_lpc_f1_f3_v1.'
  );
  assert.equal(announcement(ref, hz), 'Your mark is 1180 Hz from a live snapshot on “ee” step 1.');
});

test('a missing recording is identified in the accessible caption and announcement', () => {
  const saved: Reference = {
    source: 'saved',
    median: 1100,
    recordId: 'ee',
    takenAt: 'Oct 1',
    task: { vowel: 'ee', step: 1 },
    audio: false,
    otherTask: false,
    microphone: 'same',
  };
  assert.equal(
    caption(saved, hz, LIVE),
    'Your mark is 1100 Hz from a saved take without audio on “ee” step 1, recorded Oct 1. Measured with live_lpc_f1_f3_v1.'
  );
  assert.equal(
    announcement(saved, hz),
    'Your mark is 1100 Hz from a saved take without audio on “ee” step 1, recorded Oct 1.'
  );
});

test('a different task is identified after the recording date when available', () => {
  const ref = {
    source: 'exploration',
    median: 900,
    recordId: 'oo',
    takenAt: null,
    task: { vowel: 'oo', step: 1 },
    audio: true,
    otherTask: true,
    microphone: 'same',
  } as const satisfies Reference;
  assert.equal(
    caption(ref, hz, LIVE),
    'Your mark is 900 Hz from a saved take on “oo” step 1, not your current task. Measured with live_lpc_f1_f3_v1.'
  );
  assert.equal(
    announcement({ ...ref, audio: false, takenAt: 'Oct 1, 2025' }, hz),
    'Your mark is 900 Hz from a saved take without audio on “oo” step 1, recorded Oct 1, 2025, not your current task.'
  );
});

test('Clear removes the caption and announces the change', () => {
  assert.equal(caption({ source: 'none' }, hz, LIVE), '');
  assert.equal(announcement({ source: 'none' }, hz), 'Your mark was cleared.');
});

test('Pin takes the newest matching take from this microphone, past a newer one from another', () => {
  const records = [
    take('desk', 1100, '2026-10-01T10:00:00Z', { session_id: 's-desk' }),
    take('headset', 1000, '2026-10-02T10:00:00Z', { session_id: 's-headset' }),
    take('oo', 900, '2026-10-03T10:00:00Z', { chain_vowel: 'oo', chain_step: 1 }),
  ];
  const tags: Record<string, string> = { 's-desk': 'desk-tag', 's-headset': 'headset-tag' };
  const choose = (current: string | null) =>
    pinChoices(records, LIVE, none, (record) =>
      compareMicrophones(record.session_id && tags[record.session_id], current)
    );
  const desk = choose('desk-tag');
  assert.deepEqual([desk.matched?.id, desk.other?.id, desk.reason], ['desk', 'oo', '']);
  // From a third microphone the newest matching take is left for exploration.
  const phone = choose('phone-tag');
  assert.deepEqual(
    [phone.matched, phone.other?.id, phone.reason],
    [null, 'headset', 'Pin needs a matching take made with this microphone, browser and site data.']
  );
  const unnamed = choose(null);
  assert.deepEqual(
    [unnamed.matched, unnamed.other?.id, unnamed.reason],
    [null, 'headset', "Pin can't confirm that your matching take used this microphone."]
  );
});

test('a take without a saved microphone is never a match', () => {
  const choices = pinChoices([take('a', 1100, '2026-10-01T10:00:00Z')], LIVE, none, (record) =>
    compareMicrophones(record.session_id, 'desk-tag')
  );
  assert.deepEqual(
    [choices.matched, choices.other?.id, choices.reason],
    [null, 'a', "Pin can't confirm that your matching take used this microphone."]
  );
});

test('a mark names a microphone that differs or is not known', () => {
  const pinned = {
    source: 'exploration',
    median: 1100,
    recordId: 'a',
    takenAt: 'Oct 1',
    task: { vowel: 'ee', step: 1 },
    audio: true,
    otherTask: false,
    microphone: 'other',
  } as const satisfies Reference;
  assert.equal(
    announcement(pinned, hz),
    'Your mark is 1100 Hz from a saved take on “ee” step 1, recorded Oct 1, with a different microphone, browser or site data.'
  );
  assert.equal(
    announcement({ ...pinned, otherTask: true, microphone: 'unknown' }, hz),
    'Your mark is 1100 Hz from a saved take on “ee” step 1, recorded Oct 1, not your current task, microphone not known.'
  );
});
