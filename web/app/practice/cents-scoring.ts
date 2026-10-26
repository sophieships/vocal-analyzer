/*
 * The recap of a cents-scored pitch take: where the scored frames sat relative to the target
 * (median offset), how widely they scattered (interquartile range), how many sat within tolerance
 * and how much voicing the numbers rest on. A centred median says nothing about success on its own.
 */
import { median, percentile } from '../practice-logic';
import type { TakeEvidence } from './adaptive-target';

export interface CentsSummary { medianOffsetCents: number; offsetIqrCents: number; scoredSeconds: number; percentWithin: number }

/** Within this many cents of the target, the recap calls the median centred. */
const CENTRED_WORDING_CENTS = 15;

/** Null when no cents-unit frame was scored. */
export function centsSummary(evidence: TakeEvidence): CentsSummary | null {
  const errors = evidence.errors;
  if (!errors.length) return null;
  return {
    medianOffsetCents: median(errors)!,
    offsetIqrCents: percentile(errors, 0.75)! - percentile(errors, 0.25)!,
    scoredSeconds: evidence.scoredSeconds,
    percentWithin: Math.round(evidence.within / errors.length * 100),
  };
}

function semitones(cents: number) {
  const halves = Math.round(cents / 50) / 2;
  if (halves < 0.5) return 'less than half a semitone';
  if (halves === 0.5) return 'about half a semitone';
  return 'about ' + halves + (halves === 1 ? ' semitone' : ' semitones');
}

function offsetText(medianCents: number) {
  const size = Math.abs(medianCents);
  if (size <= CENTRED_WORDING_CENTS) return 'Median centred (within ' + CENTRED_WORDING_CENTS + ' cents)';
  return 'Median ' + Math.round(size) + ' cents ' + (medianCents < 0 ? 'below' : 'above') + ' target, ' + semitones(size);
}

export function centsRecapLines(summary: CentsSummary | null, toleranceCents: number) {
  if (!summary) return ['No voiced frames were scored'];
  const tenths = Math.round(summary.scoredSeconds * 10) / 10;
  return [
    offsetText(summary.medianOffsetCents),
    'Middle half of offsets spans ' + Math.round(summary.offsetIqrCents) + ' cents',
    summary.percentWithin + '% within ±' + toleranceCents + ' cents of the target',
    'Scored ' + (tenths < 10 ? tenths.toFixed(1) : Math.round(tenths)) + ' s of clear voicing; silence and uncertain frames are left out',
  ];
}
