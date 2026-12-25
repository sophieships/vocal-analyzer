import assert from 'node:assert/strict';
import test from 'node:test';
import { transferNotes } from '../../web/app/progress/transfer';
import type { PracticeRecord } from '../../web/app/progress/trend-math';
import { validate } from '../../web/app/application/contracts';
import context from '../fixtures/web/take_context.json';

function take(day: number, patch: Partial<PracticeRecord> = {}): PracticeRecord {
  return {
    id: String(day),
    timestamp: new Date(2026, 2, day, 12).toISOString(),
    feedback_mode: 'blind',
    percent_in_target: day * 10,
    ...patch,
  };
}

test('a later local date counts even minutes after midnight, without a self rating', () => {
  const guide = take(7, {
    feedback_mode: 'guide',
    timestamp: new Date(2026, 2, 7, 23, 59).toISOString(),
  });
  const blind = take(8, { timestamp: new Date(2026, 2, 8, 0, 1).toISOString() });
  assert.deepEqual(transferNotes([guide, take(7)]), []);
  const [line] = transferNotes([blind, guide, take(7), take(9, { timestamp: 'bad' })]);
  assert.match(line, /Blind retention on later days · 1 take.*Too few/);
  assert.doesNotMatch(line, /%/);
});

test('a Blind take a week after the guided one counts, so the label promises no next day', () => {
  const [line] = transferNotes([take(1, { feedback_mode: 'guide' }), take(8)]);
  assert.match(line, /^Blind retention on later days · 1 take\./);
});

test('carryover includes the standalone exercise and guided stage, excluding mixed feedback', () => {
  const mixed = validate('TakeContext', context);
  const notes = transferNotes([
    take(1, { feedback_mode: 'glance' }),
    take(2, { stage_kind: 'carryover' }),
    take(3, { exercise_id: 'carryover-prompt' }),
    take(4, { stage_kind: 'carryover', context: mixed }),
    take(5, { feedback_mode: 'guide', stage_kind: 'carryover' }),
    take(6, { percent_in_target: null }),
  ]);
  assert.match(notes[0], /3 takes.*Too few/);
  assert.match(notes[1], /spontaneous speech · 2 takes.*Too few/);
});

test('daily medians stay within the latest comparable band, task and outcome', () => {
  const rows = [
    take(1, { feedback_mode: 'guide' }),
    take(2),
    take(3),
    take(3, { percent_in_target: 50 }),
    take(4, { target_low: 140 }),
    take(5, { exercise_id: 'chant' }),
    take(6, { exercise_adherence: 95 }),
    take(7),
  ];
  assert.match(transferNotes(rows.reverse())[0], /20%, 40%, 70%/);
  assert.match(transferNotes([...rows, take(8, { exercise_id: 'chant' })])[0], /Too few/);
  assert.deepEqual(transferNotes(rows.slice(0, -1)), []);
});

test("a trend against an exercise's own range names it, and free practice names the band", () => {
  const days = (patch: Partial<PracticeRecord>) => [
    take(1, { feedback_mode: 'guide' }),
    ...[2, 3, 4].map((day) => take(day, patch)),
  ];
  assert.match(
    transferNotes(days({ exercise_id: 'phrase-read' }))[0],
    /median time in the target over the last 3/
  );
  assert.match(transferNotes(days({}))[0], /median time in your band over the last 3/);
  assert.match(
    transferNotes(days({ exercise_id: 'chant', exercise_adherence: 90 }))[0],
    /median time on the exercise target over the last 3/
  );
});

test('a same-day Guide or Glance before Blind resets retention each morning', () => {
  const records = [1, 2, 3, 4].flatMap((day) => [
    take(day, {
      feedback_mode: day === 3 ? 'glance' : 'guide',
      timestamp: new Date(2026, 2, day, 9).toISOString(),
    }),
    take(day, { timestamp: new Date(2026, 2, day, 9, 5).toISOString() }),
  ]);
  assert.deepEqual(transferNotes(records.reverse()), []);
  const earlier = take(4, { timestamp: new Date(2026, 2, 4, 8).toISOString() });
  assert.match(
    transferNotes([...records, earlier])[0],
    /^Blind retention on later days · 1 take\./
  );
});

test('an unscored latest take counts without erasing either three-day trend', () => {
  const notes = transferNotes([
    take(1, { feedback_mode: 'guide' }),
    ...[2, 3, 4].map((day) => take(day, { stage_kind: 'carryover' })),
    take(5, { stage_kind: 'carryover', percent_in_target: null }),
  ]);
  assert.equal(notes.length, 2);
  for (const note of notes) assert.match(note, /4 takes.*20%, 30%, 40%/);
});
