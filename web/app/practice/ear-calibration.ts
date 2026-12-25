import type { Contracts } from '../application/contracts';
import { percentDelta } from '../practice-logic';
import { contextKey } from './take-context';

type RecordView = Partial<Contracts['PracticeRecord']>;
type Observation = { rating: number; share: number; at: number; key: string };

export function fullyBlind(record: RecordView) {
  const feedback = record.context?.feedback;
  return (
    record.feedback_mode === 'blind' &&
    (!feedback ||
      (feedback.intervals.length
        ? feedback.intervals.every((row) => row.mode === 'blind')
        : feedback.saved_mode === 'blind'))
  );
}

export function pitchOutcome(record: RecordView) {
  const { context, exercise_adherence: adherence } = record;
  if (context?.score_method?.separation_policy === 'unscored-narrow-span') return null;
  // A moving exercise's overall range is much wider than its contour. Prefer the
  // actual frame verdicts. Free practice and band-only takes have just the band.
  const exercise = context?.exercise?.id ?? record.exercise_id;
  if (exercise === 'resonance-target' || exercise === 'resonance-contrast' || record.chain_vowel)
    return null;
  if (context?.score_method?.separation_policy === 'scored' && adherence == null) return null;
  const share = adherence ?? record.percent_in_target;
  if (share == null || !Number.isFinite(share) || share < 0 || share > 100) return null;
  const key = JSON.stringify([
    context ? contextKey(context) : null,
    exercise ?? record.exercise,
    record.target_low,
    record.target_high,
    adherence != null,
  ]);
  return { share, key };
}

function observation(record: RecordView): Observation | null {
  const rating = record.self_rating;
  const at = Date.parse(record.timestamp ?? '');
  if (
    !fullyBlind(record) ||
    !Number.isFinite(at) ||
    rating == null ||
    !Number.isInteger(rating) ||
    rating < 1 ||
    rating > 5
  )
    return null;
  const outcome = pitchOutcome(record);
  return outcome && { rating, at, ...outcome };
}

// The rating is ordinal and describes the whole voice. Compare directions of change
// within the same task, without converting a 1–5 rating to a pitch percentage.
export function earCalibration(records: readonly RecordView[]): string | null {
  const observations = records
    .map(observation)
    .filter((row): row is Observation => row !== null)
    .sort((a, b) => b.at - a.at);
  const newer = new Map<string, Observation>();
  const comparisons: { at: number; match: boolean }[] = [];
  for (const row of observations) {
    const next = newer.get(row.key);
    newer.set(row.key, row);
    if (!next || row.at === next.at || row.rating === next.rating) continue;
    const change = percentDelta(next.share, row.share);
    if (!change || change.direction === 'flat') continue;
    const higherRating = next.rating > row.rating;
    comparisons.push({
      at: next.at,
      match: higherRating === (change.direction === 'up'),
    });
  }
  // A comparison is complete on the newer take, even after a long break from that exercise.
  const matches = comparisons
    .sort((a, b) => b.at - a.at)
    .slice(0, 6)
    .map((row) => row.match);
  if (matches.length < 3) return null;
  const recent = matches.slice(0, 3).filter(Boolean).length;
  const earlier = matches.slice(3).filter(Boolean).length;
  return (
    'In ' +
    recent +
    ' of the last 3 pairs of Blind takes that differed in both your rating and time on pitch, ' +
    'the take you rated higher also stayed on pitch more often.' +
    (matches.length === 6 ? ' That happened in ' + earlier + ' of the previous 3.' : '')
  );
}
