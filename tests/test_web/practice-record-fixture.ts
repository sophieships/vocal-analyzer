import context from '../fixtures/web/take_context.json';

const segment = {
  segment_id: 's',
  percent_within: null,
  median_offset: null,
  offset_iqr: null,
  scored_seconds: 1,
  goal_dwell_s: null,
  error_unit: 'hz',
  eligible: false,
  reason: null,
};
export const corruptPracticeDetails: Array<{
  name: string;
  field: 'context' | 'segment_scores';
  value: unknown;
}> = [
  { name: 'context unknown key', field: 'context', value: { ...context, extra: 1 } },
  { name: 'context wrong type', field: 'context', value: { ...context, feedback: 'bad' } },
  {
    name: 'context invalid literal',
    field: 'context',
    value: { ...context, sequence_outcome: 'bogus' },
  },
  { name: 'scores unknown key', field: 'segment_scores', value: [{ ...segment, extra: 1 }] },
  { name: 'scores wrong type', field: 'segment_scores', value: 'bad' },
  {
    name: 'scores invalid literal',
    field: 'segment_scores',
    value: [{ ...segment, error_unit: 'semitones' }],
  },
];
// A context or segment_scores the build cannot read: writes reject it, reads list it as null.
export const unreadablePracticeDetails = [
  ...corruptPracticeDetails.map(({ name, field, value }) => ({
    name,
    field,
    fields: { [field]: value },
  })),
  {
    name: 'too many segments',
    field: 'segment_scores',
    fields: { segment_scores: Array(9).fill(segment) },
  },
  {
    name: 'invalid percentage',
    field: 'segment_scores',
    fields: { segment_scores: [{ ...segment, percent_within: 500 }] },
  },
];
// Rejected by every write and by a backup restore.
export const malformedPracticeDetails = [
  { name: 'nonfinite offset', fields: { error_unit: 'cents', median_offset: NaN } },
  { name: 'negative spread', fields: { error_unit: 'hz', offset_iqr: -1 } },
  { name: 'partial chain', fields: { chain_vowel: 'oo' } },
  { name: 'unitless offset', fields: { median_offset: 10 } },
  {
    name: 'nested nonfinite context',
    fields: {
      context: {
        ...context,
        feedback: {
          ...context.feedback,
          intervals: [{ ...context.feedback.intervals[0], start_s: NaN }],
        },
      },
    },
  },
  {
    name: 'nested nonfinite score',
    fields: { segment_scores: [{ ...segment, median_offset: Infinity }] },
  },
];
export const invalidPracticeDetails = [...unreadablePracticeDetails, ...malformedPracticeDetails];
export function practiceRecord(id: string) {
  return {
    id,
    timestamp: '2026-10-19T00:00:00Z',
    duration_seconds: 5,
    median_pitch_hz: 200,
    percent_in_target: null,
    target_low: null,
    target_high: null,
    feedback_mode: 'guide',
    self_rating: null,
    session_id: null,
    plan_id: null,
    exercise_id: null,
    stage_kind: null,
    exercise: null,
    exercise_adherence: null,
    median_dispersion_hz: null,
    dispersion_estimator: null,
  };
}
