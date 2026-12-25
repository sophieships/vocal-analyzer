// The recap's pitch comparison (web/app/practice/recap-comparison.ts): the take's median pitch
// beside the newest comparable take's, and what it says when there is none.
import assert from 'node:assert/strict';
import test from 'node:test';
import { earHistory, recapDeltas } from '../../web/app/practice/recap-comparison';
import type { PracticeState, Recap } from '../../web/app/practice/types';
import { practiceRecord } from './practice-record-fixture';
import { context as takeContext } from './take-context-fixture';

const band = { low: 165, high: 255 };
const context = (goal: string) => {
  const take = takeContext();
  take.exercise = null;
  take.score_method = null;
  take.target = { ...take.target, goal_fingerprint: goal, anchor_hz: null };
  take.supplied.text_ids = null;
  take.feedback.intervals = [];
  return take;
};
const earlier = (id: string, median: number | null, goal = 'goal-1') => ({
  ...practiceRecord(id),
  median_pitch_hz: median,
  exercise_adherence: null,
  context: context(goal),
});

// The recap's state for a free-practice take at `median` Hz after `records`, newest first.
function after(
  median: number,
  records: PracticeState['practiceRecords'],
  failed = false,
  exercise?: Pick<Recap, 'exerciseId' | 'exerciseTitle'>
) {
  const take = context('goal-1');
  const lastSummary = {
    duration: 1,
    summary: { medianPitch: median, medianDispersion: null, percentInTarget: null, sampleCount: 1 },
    exerciseId: null,
    exerciseTitle: null,
    exerciseAdherence: null,
    exerciseReason: null,
    recordId: take.record_id,
    targetLow: band.low,
    targetHigh: band.high,
    feedbackMode: take.feedback.saved_mode,
    stageKind: null,
    planId: null,
    ...exercise,
  } satisfies Recap;
  const state = {
    take,
    practiceRecords: records,
    practiceRecordsFailed: failed,
    lastSummary,
  } satisfies Partial<PracticeState>;
  return state as PracticeState;
}

test('the comparison states both median pitches and never says which way the voice moved', () => {
  // The newest record has another goal and the next none of a median, so the 150 Hz take is the one compared.
  const records = [
    earlier('r4', 200, 'goal-2'),
    earlier('r3', null),
    earlier('r2', 150),
    earlier('r1', 200),
  ];
  const cases = [
    // Into the band, inside it both times, closer to it, further from it, and 2 Hz apart outside it.
    { now: 190, records, text: '190 Hz this time, 150 Hz last time.' },
    { now: 190, records: [earlier('r1', 240)], text: '190 Hz this time, 240 Hz last time.' },
    { now: 155, records: [earlier('r1', 130)], text: '155 Hz this time, 130 Hz last time.' },
    { now: 277, records: [earlier('r1', 265)], text: '277 Hz this time, 265 Hz last time.' },
    { now: 152.4, records: [earlier('r1', 149.6)], text: '152 Hz this time, 150 Hz last time.' },
  ];
  for (const { now, records, text } of cases)
    assert.deepEqual(recapDeltas(after(now, records), band, 'on the contour'), [
      { kind: 'plain', text },
    ]);
});

test('with earlier takes but no comparable median, the comparison says no pitch reading is there', () => {
  const records = [earlier('r2', 200, 'goal-2'), earlier('r1', null)];
  assert.deepEqual(recapDeltas(after(190, records), band, 'on the contour'), [
    { kind: 'plain', text: 'No earlier pitch reading with these settings.' },
  ]);
});

test('when the earlier takes failed to load, the comparison says so', () => {
  assert.deepEqual(recapDeltas(after(190, [], true), band, 'on the contour'), [
    { kind: 'plain', text: "Couldn't load your earlier takes." },
  ]);
});

test('a take with no band has no pitch comparison', () => {
  assert.deepEqual(recapDeltas(after(190, [earlier('r1', 150)]), null, 'on the contour'), []);
});

test('the ear history counts takes saved without an exercise id under the title an older version stored', () => {
  const rated = (id: string, rating: number, exercise: string, exercise_id: string | null) => ({
    ...practiceRecord(id),
    self_rating: rating,
    exercise,
    exercise_id,
    context: context('goal-1'),
  });
  const records = [
    rated('r4', 5, 'Chant', null),
    rated('r3', 4, 'Pitch glide', 'pitch-glide'),
    rated('r2', 3, 'Pitch Glide', null),
    rated('r1', 2, 'Pitch Stair', null),
  ];
  const state = after(190, records, false, {
    exerciseId: 'pitch-glide',
    exerciseTitle: 'Pitch glide',
  });

  assert.equal(earHistory(state), 'You heard your last two takes as 3 and 4.');
});
