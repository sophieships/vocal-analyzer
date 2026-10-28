import { validate, type Contracts } from '../application/contracts';
import { definitionDigest, effectiveGoalFingerprint } from '../application/targets';
import type { SegmentOptions } from './segments-logic';
import { createSegmentMachine } from './segments-logic';
import { chainFields } from './chain-position';
import type { ModuleTakeFields } from './registry';

type Exercise = Contracts['ExerciseLibrary']['items'][number];
export type TakeContext = Contracts['TakeContext'];
export type SegmentMachine = ReturnType<typeof createSegmentMachine>;

export async function createTakeContext(exercise: Exercise | null, profile: Contracts['ExerciseLibrary']['profile'] | null,
  targets: Contracts['Targets'], profileKey: string | null, savedMode: TakeContext['feedback']['saved_mode'],
  machine: SegmentMachine | null, sequenceId: string | null, moduleFields: ModuleTakeFields = {}): Promise<TakeContext> {
  const pitch = targets.targets.pitch;
  // The separation policy reaches comparisons through score_method only, so the digest hashes the definition without it.
  const { separation_policy: _policy, ...definition } = exercise ?? {};
  return validate('TakeContext', {
    context_version: 'take-context-v1', record_id: crypto.randomUUID(), started_at: new Date().toISOString(),
    exercise: exercise && { id: exercise.id, schema_version: exercise.schema_version, definition_digest: await definitionDigest(definition) },
    score_method: exercise && { score_version: 'exercise-score-v3', error_unit: exercise.tolerance_unit ?? 'hz',
      tolerance: exercise.tolerance, tolerance_unit: exercise.tolerance_unit ?? 'hz', contour_version: exercise.schema_version,
      separation_policy: exercise.separation_policy ?? null },
    target: { anchor_hz: profile?.pitch_anchor_hz ?? null, anchor_source: profile?.pitch_anchor_source ?? null,
      anchor_source_record_id: null, goal_low_hz: pitch?.low ?? null, goal_high_hz: pitch?.high ?? null,
      goal_direction: targets.target_directions.pitch ?? null,
      goal_fingerprint: profileKey === null ? null : await effectiveGoalFingerprint(profileKey, pitch?.low ?? null, pitch?.high ?? null,
        targets.targets.resonance?.low ?? null, targets.targets.resonance?.high ?? null,
        targets.target_directions.pitch ?? null, targets.target_directions.resonance ?? null, 1) },
    supplied: { sequence_id: sequenceId, start_segment_id: machine?.current().id ?? null, text_ids: machine?.current().shows_supplied_text ? [machine.current().id] : null,
      ...chainFields(exercise, sequenceId, machine?.current().id ?? null) },
    feedback: { saved_mode: savedMode, intervals: machine?.intervals() ?? [], excluded_frames: 0 },
    sequence_outcome: machine?.outcome() ?? null, snapshot_source_record_id: moduleFields.snapshot_source_record_id ?? null, assessment_id: null,
  });
}

export function segmentMachine(exercise: Exercise | null, options: SegmentOptions, sequenceId?: string) {
  const sequence = exercise?.sequences?.find(item => item.id === sequenceId) ?? exercise?.sequences?.[0];
  return { sequence, machine: sequence ? createSegmentMachine(sequence, { ...options, duration_s: exercise!.duration_s }) : null };
}

export function copyExposure(context: TakeContext, machine: SegmentMachine) {
  context.feedback.intervals = machine.intervals();
  context.feedback.excluded_frames = machine.excludedFrames();
  context.sequence_outcome = machine.outcome();
  const segment = machine.current();
  if (segment.id === context.feedback.intervals.at(-1)?.segment_id && segment.shows_supplied_text && context.supplied.text_ids?.at(-1) !== segment.id)
    (context.supplied.text_ids ??= []).push(segment.id);
}

export function comparableContexts(a: TakeContext | null | undefined, b: TakeContext | null | undefined): boolean {
  return !!a && !!b && contextKey(a) === contextKey(b);
}

/** What two takes must share to be compared: the exercise, its scoring, the goal, the anchor and the exposure.
 * Without `anchor`, two takes that differ only in their Anchor and the definition derived from it share a key. */
export function contextKey(ctx: TakeContext, anchor = true) {
  return JSON.stringify([
    ctx.exercise?.id, anchor ? ctx.exercise?.definition_digest : null,
    ctx.score_method && [ctx.score_method.score_version, ctx.score_method.error_unit, ctx.score_method.tolerance,
      ctx.score_method.tolerance_unit, ctx.score_method.contour_version, ctx.score_method.separation_policy],
    ctx.target.goal_fingerprint,
    ctx.target.anchor_hz === null || !anchor ? null : Math.round(ctx.target.anchor_hz * 10), ctx.supplied.text_ids,
    ctx.feedback.intervals.map(row => `${row.segment_id}|${row.mode}`).sort(),
    ctx.feedback.intervals.length ? null : ctx.feedback.saved_mode,
  ]);
}
