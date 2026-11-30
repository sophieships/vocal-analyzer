// The trend's practice clusters keep takes under different setups apart.
import assert from 'node:assert/strict';
import test from 'node:test';
import { clusterPractice } from '../../web/app/progress/trend-math';

function context(goalLow: number, goalHigh: number, fingerprint: string) {
  return {
    exercise: { id: 'chant', schema_version: 1, definition_digest: 'digest' },
    score_method: {
      score_version: 'exercise-score-v3',
      error_unit: 'cents',
      tolerance: 95,
      tolerance_unit: 'cents',
      contour_version: 1,
      separation_policy: null,
    },
    target: {
      anchor_hz: 150,
      anchor_source: 'saved',
      anchor_source_record_id: null,
      goal_low_hz: goalLow,
      goal_high_hz: goalHigh,
      goal_direction: null,
      goal_fingerprint: fingerprint,
    },
    supplied: { text_ids: null },
    feedback: { saved_mode: 'guide', intervals: [], excluded_frames: 0 },
  } as never;
}

test('two same-day takes at 150 Hz under different goals are separate observations', () => {
  const take = (id: string, hour: number, ctx: unknown, percent: number) => ({
    id,
    timestamp: `2026-10-20T${hour}:00:00`,
    exercise: 'Chant',
    median_pitch_hz: 150,
    percent_in_target: percent,
    context: ctx as never,
  });
  const clusters = clusterPractice([
    take('a', 10, context(150, 170, 'goal-150-170'), 40),
    take('b', 11, context(145, 175, 'goal-145-175'), 90),
    take('c', 12, context(150, 170, 'goal-150-170'), 60),
  ]);
  assert.deepEqual(
    clusters.map((c) => [c.takeCount, c.medianPercentInTarget]),
    [
      [2, 50],
      [1, 90],
    ]
  );
  const legacy = clusterPractice([
    { id: 'd', timestamp: '2026-10-20T10:00:00', exercise: 'Chant', percent_in_target: 40 },
    { id: 'e', timestamp: '2026-10-20T11:00:00', exercise: 'Chant', percent_in_target: 60 },
  ]);
  assert.deepEqual(
    legacy.map((c) => c.takeCount),
    [2]
  );
});

test('takes saved under the old and new exercise title form one cluster', () => {
  const take = (id: string, hour: number, exercise: string, pitch: number) => ({
    id,
    timestamp: `2026-10-20T${hour}:00:00`,
    exercise,
    median_pitch_hz: pitch,
    percent_in_target: 50,
    context: context(150, 170, 'goal-150-170'),
  });
  const clusters = clusterPractice([
    take('a', 10, 'Constant Pitch', 170),
    take('b', 11, 'Constant pitch', 190),
  ]);
  assert.deepEqual(
    clusters.map((c) => [c.takeCount, c.exercise, c.medianPitchHz]),
    [[2, 'Constant pitch', 180]]
  );
});
