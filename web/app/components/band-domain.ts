/*
 * The numeric domain a band-scale or live gauge draws, and where a value sits on it (D10, Sophie
 * 2026-10-19). A steady goal's domain is the goal plus one goal width on each side, widened to
 * the goal's effective near boundary. A moving contour's domain is fixed for the take: every
 * prescribed point plus the exercise tolerance. A value beyond the domain clamps to its edge and
 * carries an under- or over-range cue; its number is never clamped.
 */
import type { Range } from './status-pill';

export interface Domain {
  min: number;
  max: number;
}
export type Overflow = 'under' | 'over' | null;
export interface DomainRule {
  /** The band's effective near boundary (bandReading), from the near margin the analyzer serves. */
  near?: Range | null;
  /** A moving contour's prescribed points with the tolerance applied; it sets the domain on its own. */
  contour?: Range | null;
  /** The domain without a goal or a contour. */
  fallback: Domain;
}

/** The domain for `band` (or none) under D10. Values never go below 0. */
export function domainFor(band: Range | null | undefined, rule: DomainRule): Domain {
  if (rule.contour) return { min: rule.contour.low, max: rule.contour.high };
  if (!band || !(band.low < band.high)) return rule.fallback;
  const width = band.high - band.low;
  const near = rule.near ?? band;
  return {
    min: Math.max(0, Math.min(band.low - width, near.low)),
    max: Math.max(band.high + width, near.high),
  };
}

/** Where `value` sits along `domain`, 0 at min and 1 at max, clamped, with the side it overflowed. */
export function place(value: number, domain: Domain): { fraction: number; overflow: Overflow } {
  const fraction = (value - domain.min) / (domain.max - domain.min);
  if (fraction < 0) return { fraction: 0, overflow: 'under' };
  if (fraction > 1) return { fraction: 1, overflow: 'over' };
  return { fraction, overflow: null };
}

/** The words beside a value that sits beyond the drawn scale. */
export function overflowText(overflow: Overflow): string {
  return overflow === 'over' ? 'above the scale' : overflow === 'under' ? 'below the scale' : '';
}
