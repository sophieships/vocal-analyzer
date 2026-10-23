import { ApplicationError, validate, type Contracts } from '../application/contracts';
import { definitionDigest, effectiveGoalFingerprint } from '../application/targets';
import type { ApplicationOperations } from '../application/operations';
import type { PracticeRecordCreate2 } from '../application/generated';
import type { SegmentOptions } from './segments-logic';
import { createSegmentMachine } from './segments-logic';

type Exercise = Contracts['ExerciseLibrary']['items'][number];
export type TakeContext = Contracts['TakeContext'];
export type SegmentMachine = ReturnType<typeof createSegmentMachine>;

export async function createTakeContext(exercise: Exercise | null, profile: Contracts['ExerciseLibrary']['profile'] | null,
  targets: Contracts['Targets'], profileKey: string | null, savedMode: TakeContext['feedback']['saved_mode'],
  machine: SegmentMachine | null, sequenceId: string | null): Promise<TakeContext> {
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
      chain_vowel: null, chain_index: null, chain_step: null },
    feedback: { saved_mode: savedMode, intervals: machine?.intervals() ?? [], excluded_frames: 0 },
    sequence_outcome: machine?.outcome() ?? null, snapshot_source_record_id: null, assessment_id: null,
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

export function practiceRecord(context: TakeContext, duration: number,
  values: Partial<PracticeRecordCreate2> = {}): Contracts['PracticeRecordCreate'] {
  return {
    duration_seconds: duration, percent_in_target: null, median_pitch_hz: null, median_dispersion_hz: null,
    exercise_adherence: null, median_offset: null, offset_iqr: null, scored_seconds: null, segment_scores: null,
    ...values, ...contextFields(context),
  } as Contracts['PracticeRecordCreate'];
}

/** The record fields the take context sets, over any the take log's row holds. */
export function contextFields(context: TakeContext) {
  return { record_id: context.record_id, context, exercise_id: context.exercise?.id ?? null,
    chain_vowel: context.supplied.chain_vowel, chain_index: context.supplied.chain_index, chain_step: context.supplied.chain_step };
}

export function comparableContexts(a: TakeContext | null | undefined, b: TakeContext | null | undefined): boolean {
  if (!a || !b) return false;
  const identity = (ctx: TakeContext) => JSON.stringify([
    ctx.exercise?.id, ctx.exercise?.definition_digest,
    ctx.score_method && [ctx.score_method.score_version, ctx.score_method.error_unit, ctx.score_method.tolerance,
      ctx.score_method.tolerance_unit, ctx.score_method.contour_version, ctx.score_method.separation_policy],
    ctx.target.goal_fingerprint,
    ctx.target.anchor_hz === null ? null : Math.round(ctx.target.anchor_hz * 10), ctx.supplied.text_ids,
    ctx.feedback.intervals.map(row => `${row.segment_id}|${row.mode}`).sort(),
    ctx.feedback.intervals.length ? null : ctx.feedback.saved_mode,
  ]);
  return identity(a) === identity(b);
}

export async function submitPracticeAnalysis(application: Pick<ApplicationOperations, 'submitHeldJob'>, id: string | null) {
  if (!id) return { linked: false, expired: false };
  try {
    await application.submitHeldJob(id);
    return { linked: true, expired: false };
  } catch (error) {
    if (error instanceof ApplicationError) {
      if (error.status === 404) return { linked: false, expired: true };
      if (error.status === 409) {
        const status = error.details?.status;
        return typeof status === 'string' && ['queued', 'transcribing', 'analyzing', 'done'].includes(status)
          ? { linked: true, expired: false } : { linked: false, expired: true };
      }
    }
    throw error;
  }
}
