/** The smallest rule found for each wrong statement, applied to the same simulated records. */
import { captureMismatches } from '../../../web/app/studio/compare-logic';
import { pitchOutcome } from '../../../web/app/practice/ear-calibration';
import { median, type PracticeRecord } from '../../../web/app/progress/trend-math';
import { dayOf, lineAndTruth } from './checks';
import { random } from './learners';

type Capture = NonNullable<Parameters<typeof captureMismatches>[0]>;

const LEVELS = new Set(['noise_floor_mismatch', 'snr_mismatch']);

/**
 * How many times a run of recordings is said to change setup. Today one earlier reading that
 * differs is enough. Under the `most earlier` rule a different microphone, sample rate or bandwidth
 * is still enough, and a different level must hold against most readings since the last change.
 */
export function setupChanges(captures: Capture[], against: 'any earlier' | 'most earlier') {
  let segment: Capture[] = [];
  let changes = 0;
  for (const capture of captures) {
    const found = segment
      .map((row) => captureMismatches(row, capture))
      .filter((codes) => codes.length);
    const changed =
      against === 'any earlier'
        ? found.length > 0
        : found.length * 2 > segment.length ||
          found.some((codes) => codes.some((code) => !LEVELS.has(code)));
    if (changed) {
      changes += 1;
      segment = [];
    }
    segment.push(capture);
  }
  return changes;
}

/** Recordings from one microphone whose room moves by `moveDb` halfway through. */
export function captures(seed: number, count: number, sdDb: number, moveDb: number): Capture[] {
  const rng = random(seed);
  return Array.from({ length: count }, (_, i) => {
    const noise = -60 + rng.normal(sdDb) + (i >= count / 2 ? moveDb : 0);
    return {
      sample_rate: 48000,
      setup_fingerprint: 'a'.repeat(32),
      effective_bandwidth_hz: 16000,
      noise_floor_dbfs: noise,
      estimated_snr_db: -25 + rng.normal(sdDb) - noise,
    };
  });
}

/** Daily medians of one exercise's Blind takes, oldest first, whatever the anchor was. */
export function dailyShares(takes: PracticeRecord[]) {
  const days = new Map<number, number[]>();
  for (const take of [...takes].sort((a, b) => dayOf(a.timestamp) - dayOf(b.timestamp))) {
    if (!pitchOutcome(take) || take.percent_in_target == null) continue;
    const day = Math.floor(dayOf(take.timestamp));
    days.set(day, [...(days.get(day) ?? []), take.percent_in_target]);
  }
  return Array.from(days, ([day, shares]) => ({ day, share: median(shares)! }));
}

/** The change between the medians of the first and last `size` days, or null with fewer than two sets. */
export function changeInShare(days: { share: number }[], size: number) {
  if (days.length < 2 * size) return null;
  const middle = (rows: { share: number }[]) => median(rows.map((row) => row.share))!;
  return middle(days.slice(-size)) - middle(days.slice(0, size));
}

/** The line's change between the medians of its first and last `size` dots of comparable speech. */
export function steadyLine(
  points: { t: string; v: number }[],
  truth: (day: number) => number,
  height: number,
  size: number
) {
  if (points.length < 2 * size) return null;
  const middle = (rows: { t: string; v: number }[]) => ({
    t: rows[Math.floor(rows.length / 2)].t,
    v: median(rows.map((row) => row.v))!,
  });
  return lineAndTruth([middle(points.slice(0, size)), middle(points.slice(-size))], truth, height);
}
