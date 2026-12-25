import assert from 'node:assert/strict';
import test from 'node:test';
import { validate } from '../../web/app/application/contracts';
import { createBrowserApplication } from '../../web/app/application/browser';
import { earCalibration } from '../../web/app/practice/ear-calibration';
import { pitchDrift } from '../../web/app/practice/contrast';
import context from '../fixtures/web/take_context.json';
import { setup } from './browser-application-fixture';

const takes = [4, 3, 2, 1, 2, 3, 4].map((self_rating, i) => ({
  timestamp: new Date(Date.UTC(2026, 0, i + 1)).toISOString(),
  self_rating,
  feedback_mode: 'blind',
  percent_in_target: i * 15,
  target_low: 165,
  target_high: 255,
}));

test('fewer than three changes, ties, missing scores and mixed exposure give no estimate', () => {
  const first = takes.slice(0, 3);
  assert.equal(earCalibration(first), null);
  const mixed = validate('TakeContext', {
    ...context,
    feedback: {
      ...context.feedback,
      intervals: [
        ...context.feedback.intervals,
        { ...context.feedback.intervals[0], start_s: 2, end_s: 3, mode: 'blind' },
      ],
    },
  });
  for (const invalid of [
    { feedback_mode: 'guide' },
    { feedback_mode: 'glance' },
    { self_rating: 2 },
    { self_rating: 0 },
    { self_rating: null },
    { self_rating: 3.5 },
    { percent_in_target: 30 },
    { percent_in_target: NaN },
    { percent_in_target: null },
    { timestamp: 'unknown' },
    { target_low: 160 },
    { exercise_id: 'chant' },
    { exercise_adherence: 20 },
  ])
    assert.equal(earCalibration([...first, { ...takes[3], ...invalid }]), null);
  assert.equal(
    earCalibration(
      takes.map((row) => ({ ...row, context: mixed, exercise_adherence: row.percent_in_target }))
    ),
    null
  );
  assert.equal(
    earCalibration(takes.map((row) => ({ ...row, exercise_id: 'resonance-target' }))),
    null
  );
});

test('a higher rating tracks pitch more often recently, regardless of input order', () => {
  assert.match(
    earCalibration(takes.slice().reverse())!,
    /In 3 of the last 3 .*in 0 of the previous 3/
  );
  const recent = earCalibration(takes.slice(3))!;
  assert.match(recent, /In 3 of the last 3/);
  assert.doesNotMatch(recent, /previous/);
  assert.equal(earCalibration(takes.slice(4)), null);
});

test('the sentence says which pairs count when the newest takes were rated the same', () => {
  const last = takes.at(-1)!;
  const ties = [8, 9, 10].map((day) => ({
    ...last,
    timestamp: new Date(Date.UTC(2026, 0, day)).toISOString(),
    percent_in_target: 10,
  }));
  assert.equal(
    earCalibration([...takes.slice(3), ...ties]),
    'In 3 of the last 3 pairs of Blind takes that differed in both your rating and time on pitch, ' +
      'the take you rated higher also stayed on pitch more often.'
  );
});

test('interleaved exercises rank comparisons by the day the newer take completed them', () => {
  const carryover = [1, 20].map((day, i) => ({
    ...takes[i],
    exercise_id: 'carryover-prompt',
    timestamp: new Date(Date.UTC(2026, 0, day)).toISOString(),
    self_rating: i + 1,
  }));
  const chant = takes.map((row, i) => ({
    ...row,
    exercise_id: 'chant',
    timestamp: new Date(Date.UTC(2026, 0, i + 2)).toISOString(),
    self_rating: [1, 2, 3, 4, 3, 2, 1][i],
  }));
  assert.match(earCalibration([...chant.slice(3), ...carryover])!, /In 1 of the last 3/);
  assert.match(
    earCalibration([...chant, ...carryover])!,
    /In 1 of the last 3 .*in 2 of the previous 3/
  );
});

test('pitch shares within one percentage point count as ties', () => {
  const rows = takes
    .slice(0, 4)
    .map((row, i) => ({ ...row, percent_in_target: [0, 15, 70, 69.99][i] }));
  assert.equal(earCalibration(rows), null);
  rows[3].percent_in_target = 71;
  assert.equal(earCalibration(rows), null);
  rows[3].percent_in_target = 68.99;
  assert.match(earCalibration(rows)!, /In 1 of the last 3/);
});

test('a mixed result uses adherence to the contour, even with constant time in the wider range', () => {
  const rows = takes.slice(0, 4).map((row, i) => ({
    ...row,
    exercise_id: 'pitch-glide',
    exercise_adherence: [80, 60, 90, 50][i],
    percent_in_target: 100,
  }));
  assert.match(earCalibration(rows)!, /In 2 of the last 3/);
});

test('browser practice records retain Blind ratings and the corresponding pitch outcome', async () => {
  const { context } = await setup();
  const app = createBrowserApplication(context);
  try {
    const { timestamp: _, ...fields } = takes[0];
    await app.createPracticeRecord({
      ...fields,
      record_id: 'e5717a7e-0000-4000-8000-000000000001',
      duration_seconds: 10,
    });
    const [row] = (await app.listPracticeRecords()).items;
    assert.equal(row.feedback_mode, 'blind');
    assert.equal(row.self_rating, 4);
    assert.equal(row.percent_in_target, 0);
  } finally {
    app.dispose();
    context.store.close();
  }
});

test('pitch drift clears with no band, missing pitch or either inclusive edge', () => {
  const band = { low: 165, high: 255 };
  for (const pitch of [165, 255, 200, null, NaN]) assert.equal(pitchDrift(1, 0.02, pitch, band), 0);
  assert.equal(pitchDrift(1, 0.02, 150, null), 0);
  assert.equal(pitchDrift(1, 0.02, 256, band), 1.02);
});
