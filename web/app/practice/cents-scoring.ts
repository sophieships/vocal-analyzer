/*
 * The score of a cents-scored pitch take: where the scored frames sat relative to the target
 * (median offset), how widely they scattered (interquartile range), how many sat within tolerance
 * and how much voicing the numbers rest on. The recap shows it as step results (step-results.ts).
 */
import type { StepScore } from '../components/step-results';
import { median, percentile } from '../practice-logic';
import type { TakeEvidence } from './adaptive-target';

/** Null when no cents-unit frame was scored. */
export function centsSummary(evidence: TakeEvidence): StepScore | null {
  const errors = evidence.errors;
  if (!errors.length) return null;
  return {
    medianOffsetCents: median(errors)!,
    offsetIqrCents: percentile(errors, 0.75)! - percentile(errors, 0.25)!,
    scoredMs: evidence.scoredMs,
    percentWithin: Math.round((evidence.within / errors.length) * 100),
  };
}
