import assert from 'node:assert/strict';
import test from 'node:test';
import type { ReadingVowels, Vowels } from '../../web/app/application/generated';
import { vowelBaseline } from '../../web/app/application/vowel-baseline';

const GOAL = 'feminine';
const START = Date.parse('2026-03-01T12:00:00Z') / 1000;
const NOW = '2026-03-20T12:00:00Z';

const vowels = (scale: number): Vowels => ({
  AA: [700 * scale, 1200 * scale, 2500 * scale],
  IY: [300 * scale, 2300 * scale, 3000 * scale],
  UW: [350 * scale, 1000 * scale, 2400 * scale],
});
const reading = (scale = 1, changes: Partial<ReadingVowels> = {}): ReadingVowels => ({
  formant_mode: 'standard',
  goal_profile: GOAL,
  max_formant_hz: 5500,
  method_versions: { formants: '1', reading_vowels: '1', ctc_wav2vec2: '1' },
  optimize_formant_ceiling: false,
  passage_id: 'rainbow',
  token_count: 12,
  vowels: vowels(scale),
  ...changes,
});
const take = (id: string, timestamp: string, saved = reading()) => ({
  id,
  timestamp,
  reading: saved,
});
type History = ReturnType<typeof take>[];

const first = take('a', '2026-03-02T12:00:00Z');
const second = take('b', '2026-03-03T12:00:00Z');
const third = take('c', '2026-03-04T12:00:00Z');

const baseline = (history: History, { id = 'now', timestamp = NOW, current = reading() } = {}) =>
  vowelBaseline(current, { id, timestamp, history }, GOAL, START);
/** The status and which reading this is: 3 when two saved readings came before it. */
const place = (history: History, now?: Parameters<typeof baseline>[1]) => {
  const { status, count } = baseline(history, now);
  return [status, count];
};

test('the first three readings are the baseline, by time and not by id or stored order', () => {
  // Later readings are 20% higher. Against the first three, a reading at 1.2 is up 20%.
  const later = ['1', '2', '3'].map((id, i) => take(id, `2026-03-1${i}T12:00:00Z`, reading(1.2)));
  const result = baseline([...later, third, first, second], { current: reading(1.2) });
  assert.equal(result.status, 'comparison');
  assert.equal(Math.round(result.shift_percent!), 20);
  assert.deepEqual(
    result.matched.map((row) => [row.label, row.baseline_hz]),
    Object.entries(vowels(1))
  );
});

test('a reading saved at the moment the goal was chosen counts toward the baseline', () => {
  const atStart = take('a', '2026-03-01T12:00:00Z');
  const before = take('0', '2026-03-01T11:59:59Z');
  assert.deepEqual(place([before, atStart, second]), ['baseline', 3]);
  assert.deepEqual(place([], { timestamp: '2026-03-01T12:00:00Z' }), ['building', 1]);
  assert.deepEqual(place([], { timestamp: '2026-03-01T11:59:59Z' }), ['outside_goal', 0]);
});

test('of readings saved in the same second, only those with an earlier id come before', () => {
  const twin = (id: string) => take(id, NOW);
  assert.deepEqual(place([first, twin('k')], { id: 'm' }), ['baseline', 3]);
  // The reading itself and one after it are not part of its own baseline.
  assert.deepEqual(place([first, twin('m'), twin('z')], { id: 'm' }), ['building', 2]);
});

test('readings of another passage or under another goal stay out of the baseline', () => {
  const otherPassage = take('b', second.timestamp, reading(1, { passage_id: 'north-wind' }));
  const otherGoal = take('c', third.timestamp, reading(1, { goal_profile: 'masculine' }));
  assert.deepEqual(place([first, otherPassage, otherGoal]), ['building', 2]);
});

test('a baseline reading needs three vowels and five verified vowel sounds', () => {
  const { AA, IY } = vowels(1);
  const twoVowels = take('b', second.timestamp, reading(1, { vowels: { AA, IY } }));
  const fourSounds = take('c', third.timestamp, reading(1, { token_count: 4 }));
  assert.deepEqual(place([first, twoVowels, fourSounds]), ['building', 2]);
  const fiveSounds = take('c', third.timestamp, reading(1, { token_count: 5 }));
  assert.deepEqual(place([first, twoVowels, fiveSounds]), ['baseline', 3]);
});

test('readings measured by another formant version are not compared', () => {
  const versions = { formants: '2', reading_vowels: '1', ctc_wav2vec2: '1' };
  const newer = reading(1, { method_versions: versions });
  assert.deepEqual(place([first, second, third], { current: newer }), ['incompatible', 1]);
});
