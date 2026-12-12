import { validate, type Contracts } from '../application/contracts';
import { definitionDigest, effectiveGoalFingerprint } from '../application/targets';
import type { SegmentSequenceView } from '../application/generated';
import type { SegmentOptions } from './segments-logic';
import { createSegmentMachine, CUSTOM_PASSAGE_ID, STANDARD_PASSAGE_ID } from './segments-logic';
import { chainFields } from './chain-position';
import type { ModuleTakeFields } from './registry';

type Exercise = Contracts['ExerciseLibrary']['items'][number];
export type TakeContext = Contracts['TakeContext'];
export type SegmentMachine = ReturnType<typeof createSegmentMachine>;

/**
 * Fields only shown to the person, left out of the definition digest so rewording an exercise keeps
 * its earlier takes comparable. Everything else except the separation policy (targets, tolerance,
 * timing, segment ids, advance, supplied text and each segment's instruction, which says what to do
 * in it) stays in the digest.
 */
const DIGEST_DISPLAY_FIELDS = {
  exercise: ['title', 'summary', 'cue'],
  sequence: ['title', 'description'],
  segment: ['title'],
} as const;

function omit(value: object, keys: readonly string[]): Record<string, unknown> {
  return Object.fromEntries(Object.entries(value).filter(([key]) => !keys.includes(key)));
}

/** The definition the digest hashes: no display text and no separation policy. */
function digestedDefinition(exercise: Exercise): object {
  // The separation policy reaches comparisons through score_method only.
  const definition = omit(exercise, [...DIGEST_DISPLAY_FIELDS.exercise, 'separation_policy']);
  // Keep earlier takes comparable when their exercise has no guardrail.
  if (exercise.guardrail == null) delete definition.guardrail;
  if (exercise.sequences)
    definition.sequences = exercise.sequences.map((sequence) => ({
      ...omit(sequence, DIGEST_DISPLAY_FIELDS.sequence),
      segments: sequence.segments.map((segment) => omit(segment, DIGEST_DISPLAY_FIELDS.segment)),
    }));
  return definition;
}

export async function createTakeContext(
  exercise: Exercise | null,
  profile: Contracts['ExerciseLibrary']['profile'] | null,
  targets: Contracts['Targets'],
  profileKey: string | null,
  savedMode: TakeContext['feedback']['saved_mode'],
  machine: SegmentMachine | null,
  sequenceId: string | null,
  moduleFields: ModuleTakeFields = {}
): Promise<TakeContext> {
  const pitch = targets.targets.pitch;
  return validate('TakeContext', {
    context_version: 'take-context-v1',
    record_id: crypto.randomUUID(),
    started_at: new Date().toISOString(),
    exercise: exercise && {
      id: exercise.id,
      schema_version: exercise.schema_version,
      definition_digest: await definitionDigest(digestedDefinition(exercise)),
    },
    score_method: exercise && {
      score_version: 'exercise-score-v3',
      error_unit: exercise.tolerance_unit ?? 'hz',
      tolerance: exercise.tolerance,
      tolerance_unit: exercise.tolerance_unit ?? 'hz',
      contour_version: exercise.schema_version,
      separation_policy: exercise.separation_policy ?? null,
    },
    target: {
      anchor_hz: profile?.pitch_anchor_hz ?? null,
      anchor_source: profile?.pitch_anchor_source ?? null,
      anchor_source_record_id: null,
      goal_low_hz: pitch?.low ?? null,
      goal_high_hz: pitch?.high ?? null,
      goal_direction: targets.target_directions.pitch ?? null,
      goal_fingerprint:
        profileKey === null
          ? null
          : await effectiveGoalFingerprint(
              profileKey,
              pitch?.low ?? null,
              pitch?.high ?? null,
              targets.targets.resonance?.low ?? null,
              targets.targets.resonance?.high ?? null,
              targets.target_directions.pitch ?? null,
              targets.target_directions.resonance ?? null,
              1
            ),
    },
    supplied: {
      sequence_id: sequenceId,
      ...(sequenceId === STANDARD_PASSAGE_ID && { passage_id: sequenceId }),
      ...(sequenceId === CUSTOM_PASSAGE_ID &&
        exercise?.kind === 'phrase_read' && {
          passage_id: `custom-${await definitionDigest(exercise.sequences![0].segments.map((row) => row.text ?? ''))}`,
        }),
      start_segment_id: machine?.current().id ?? null,
      text_ids: machine?.textIds() ?? null,
      ...chainFields(exercise, sequenceId, machine?.current().id ?? null),
    },
    feedback: { saved_mode: savedMode, intervals: machine?.intervals() ?? [], excluded_frames: 0 },
    sequence_outcome: machine?.outcome() ?? null,
    snapshot_source_record_id: moduleFields.snapshot_source_record_id ?? null,
    assessment_id: null,
  });
}

// A take without a sequence, free practice included, records its feedback exposure on one implicit
// segment that covers the take.
const WHOLE_TAKE: SegmentSequenceView = {
  id: 'take',
  title: 'Take',
  start: 'first',
  end: 'stop',
  segments: [{ id: 'take', advance: 'manual' }],
};

/** The take's sequence and its machine, and `exposure`: the machine that records feedback exposure. */
export function segmentMachine(
  exercise: Exercise | null,
  options: SegmentOptions,
  sequenceId?: string
) {
  const sequence =
    exercise?.sequences?.find((item) => item.id === sequenceId) ?? exercise?.sequences?.[0];
  const machine = sequence
    ? createSegmentMachine(sequence, {
        ...options,
        duration_s: exercise!.duration_s,
        trackInlineText: exercise!.kind === 'phrase_read',
      })
    : null;
  return {
    sequence,
    machine,
    exposure: machine ?? createSegmentMachine(WHOLE_TAKE, { savedMode: options.savedMode }),
  };
}

export function copyExposure(context: TakeContext, machine: SegmentMachine) {
  context.feedback.intervals = machine.intervals();
  context.feedback.excluded_frames = machine.excludedFrames();
  context.sequence_outcome = machine.outcome();
  context.supplied.text_ids = machine.textIds();
}

export function comparableContexts(
  a: TakeContext | null | undefined,
  b: TakeContext | null | undefined
): boolean {
  return !!a && !!b && contextKey(a) === contextKey(b);
}

/** What two takes must share to be compared: the exercise, its scoring, the goal, the anchor and the exposure. */
export function contextKey(ctx: TakeContext) {
  return JSON.stringify([
    ctx.exercise?.id,
    ctx.exercise?.definition_digest,
    ctx.score_method && [
      ctx.score_method.score_version,
      ctx.score_method.error_unit,
      ctx.score_method.tolerance,
      ctx.score_method.tolerance_unit,
      ctx.score_method.contour_version,
      ctx.score_method.separation_policy,
    ],
    ctx.target.goal_fingerprint,
    ctx.target.anchor_hz === null ? null : Math.round(ctx.target.anchor_hz * 10),
    ctx.supplied.text_ids,
    ...exposureKey(ctx.feedback),
  ]);
}

/**
 * The exposure two takes must share. A record without intervals compares by its saved mode; a
 * whole-take record in one mode compares as that mode too, so a take without a sequence stays
 * comparable with the ones saved before its intervals were recorded.
 */
function exposureKey({ intervals, saved_mode }: TakeContext['feedback']) {
  if (!intervals.length) return [[], saved_mode];
  if (intervals.every((row) => row.sequence_id === WHOLE_TAKE.id && row.mode === intervals[0].mode))
    return [[], intervals[0].mode];
  return [intervals.map((row) => `${row.segment_id}|${row.mode}`).sort(), null];
}
