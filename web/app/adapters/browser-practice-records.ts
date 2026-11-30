// The browser runtime's practice record operations, over the store the browser application opens.
import catalogData from '../application/catalog.json';
import { ApplicationError, validate } from '../application/contracts';
import type { ApplicationOperations } from '../application/operations';
import { deletedPracticeRecordIds } from '../storage/practice-records';
import type { BrowserStore } from '../storage/store';

type PracticeRecordOperations = Pick<
  ApplicationOperations,
  'listPracticeRecords' | 'createPracticeRecord' | 'deletePracticeRecord'
>;

export function browserPracticeRecords(
  store: () => Promise<BrowserStore>
): PracticeRecordOperations {
  return {
    async listPracticeRecords() {
      const opened = await store();
      return {
        items: await opened.listPracticeRecords(),
        deleted_ids: await deletedPracticeRecordIds(opened),
      };
    },
    async createPracticeRecord(record) {
      validate('PracticeRecordCreate', record);
      // The schema carries the all-or-nothing band; it cannot compare the two bounds.
      if (record.target_low != null && record.target_high <= record.target_low)
        throw new ApplicationError(
          'PRACTICE_INVALID',
          'target_high must be greater than target_low.'
        );
      const value = validate('PracticeRecord', {
        duration_seconds: record.duration_seconds,
        id: record.record_id,
        timestamp: new Date().toISOString(),
        ...Object.fromEntries(
          [
            'percent_in_target',
            'exercise',
            'exercise_id',
            'exercise_adherence',
            'median_pitch_hz',
            'median_dispersion_hz',
            'target_low',
            'target_high',
            'self_rating',
            'feedback_mode',
            'stage_kind',
            'plan_id',
            'error_unit',
            'median_offset',
            'offset_iqr',
            'scored_seconds',
            'segment_scores',
            'phrase_text',
            'chain_vowel',
            'chain_index',
            'chain_step',
            'context',
          ].map((key) => [key, record[key as keyof typeof record] ?? null])
        ),
        dispersion_estimator:
          record.median_dispersion_hz == null ? null : catalogData.live_resonance_estimator,
        session_id: null,
      });
      return (await store()).createPracticeRecord(value);
    },
    async deletePracticeRecord(id) {
      await (await store()).deletePracticeRecord(id);
    },
  };
}
