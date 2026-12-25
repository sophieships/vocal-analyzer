import { ApplicationError, type Contracts } from './contracts';
import type { ApplicationOperations } from './operations';
import type { PracticeRecordCreate2 } from './generated';

type TakeContext = Contracts['TakeContext'];

/**
 * The record of a take whose take log holds `audioSeconds` of audio. The length in `values` was
 * timed with the device clock, so a clock set back during the take can make it negative, which
 * storage refuses; the logged audio's length then replaces it.
 */
export function practiceRecord(
  context: TakeContext,
  audioSeconds: number,
  values: Partial<PracticeRecordCreate2> = {}
): Contracts['PracticeRecordCreate'] {
  const timed = values.duration_seconds;
  return {
    percent_in_target: null,
    median_pitch_hz: null,
    median_dispersion_hz: null,
    exercise_adherence: null,
    median_offset: null,
    offset_iqr: null,
    scored_seconds: null,
    segment_scores: null,
    ...values,
    duration_seconds: timed !== undefined && timed >= 0 ? timed : audioSeconds,
    ...contextFields(context),
  } as Contracts['PracticeRecordCreate'];
}

/** The record fields the take context sets, over any the take log's row holds. */
export function contextFields(context: TakeContext) {
  return {
    record_id: context.record_id,
    context,
    exercise_id: context.exercise?.id ?? null,
    chain_vowel: context.supplied.chain_vowel,
    chain_index: context.supplied.chain_index,
    chain_step: context.supplied.chain_step,
  };
}

export async function submitPracticeAnalysis(
  application: Pick<ApplicationOperations, 'submitHeldJob'>,
  id: string | null
) {
  if (!id) return { linked: false, expired: false };
  try {
    await application.submitHeldJob(id);
    return { linked: true, expired: false };
  } catch (error) {
    if (error instanceof ApplicationError) {
      if (error.status === 404) return { linked: false, expired: true };
      if (error.status === 409) {
        const status = error.details?.status;
        return typeof status === 'string' &&
          ['queued', 'transcribing', 'analyzing', 'done'].includes(status)
          ? { linked: true, expired: false }
          : { linked: false, expired: true };
      }
    }
    throw error;
  }
}
