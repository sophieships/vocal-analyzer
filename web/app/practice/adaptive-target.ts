/*
 * Between-take pitch target steps for the held-note exercises (Constant pitch and Chant), and the
 * first-use offer of a measured anchor. Pure decisions: `pitch-target.ts` shows and saves them.
 * The step size and the center window are chosen progression parameters (docs/design/adaptive-pitch-target.md).
 */
import { median } from '../practice-logic';
import { isRecord } from '../application/is-record';
import type { TakeContext } from './take-context';

/** One step is half an equal-tempered semitone. */
const STEP_CENTS = 50;
/** A median within this many cents of the target counts as centered. */
const CENTER_WINDOW_CENTS = 75;
const MIN_SCORED_MS = 2000;
/** A take is usable when its scored frames cover at least 4/5 of the held-note interval. */
const COVERAGE = [4, 5];
/** An advance needs at least 4/5 of the scored frames within tolerance, compared by raw counts. */
const WITHIN = [4, 5];
/** A retreat needs at least 4/5 of the scored frames beyond the center window on the side away from the goal. */
const MISS = [4, 5];
const ANCHOR_BOUNDS_HZ = [60, 700] as const;

export const STEPPING_KINDS = ['constant_pitch', 'chant'];

/** What a take's scored frames say, gathered from the cents-unit frame scores. */
export interface TakeEvidence {
  errors: number[];
  within: number;
  /** The scored frames' total duration, each frame rounded to whole milliseconds. */
  scoredMs: number;
  /** From the first scored frame's start to the last one's end, rounded to whole milliseconds. */
  intervalMs: number;
  qualityFine: boolean;
}
export interface Goal {
  low: number;
  high: number;
}
/** What the next take's target was derived from, saved as `target_overrides.pitch.step_context`. */
export interface StepContext {
  initial_anchor_hz: number;
  goal_fingerprint: string | null;
  goal_low_hz: number;
  goal_high_hz: number;
  goal_direction: string | null;
}
export type HoldReason = 'unusable' | 'inside' | 'spread' | 'unsteady' | 'overshoot' | 'edge';
export type StepDecision =
  | { action: 'up' | 'down'; nextHz: number }
  | { action: 'hold'; nextHz: number; reason: HoldReason };

const share = (count: number, total: number, [num, den]: number[]) => count * den >= total * num;

function usable(evidence: TakeEvidence) {
  const scored = evidence.scoredMs,
    interval = evidence.intervalMs;
  return (
    evidence.qualityFine &&
    scored >= MIN_SCORED_MS &&
    interval > 0 &&
    share(scored, interval, COVERAGE)
  );
}

/** The anchor range a step may reach: the initial anchor and the goal widened by one tolerance, within 60-700 Hz. */
function corridor(initialHz: number, goal: Goal, toleranceCents: number) {
  const widen = 2 ** (toleranceCents / 1200);
  return {
    low: Math.max(ANCHOR_BOUNDS_HZ[0], Math.min(initialHz, goal.low / widen)),
    high: Math.min(ANCHOR_BOUNDS_HZ[1], Math.max(initialHz, goal.high * widen)),
  };
}

/** The next take's anchor after a take scored against `anchorHz` toward `goal`. */
export function nextAnchor(
  anchorHz: number,
  initialHz: number,
  goal: Goal,
  toleranceCents: number,
  evidence: TakeEvidence
): StepDecision {
  const hold = (reason: HoldReason): StepDecision => ({ action: 'hold', nextHz: anchorHz, reason });
  const center = median(evidence.errors);
  if (center === null || !usable(evidence)) return hold('unusable');
  if (anchorHz >= goal.low && anchorHz <= goal.high) return hold('inside');
  const toward = anchorHz < goal.low ? 1 : -1;
  let dir: number;
  if (Math.abs(center) <= CENTER_WINDOW_CENTS) {
    if (!share(evidence.within, evidence.errors.length, WITHIN)) return hold('spread');
    dir = toward;
  } else if (center * toward < 0) {
    const misses = evidence.errors.filter((error) => error * toward < -CENTER_WINDOW_CENTS).length;
    if (!share(misses, evidence.errors.length, MISS)) return hold('unsteady');
    dir = -toward;
  } else return hold('overshoot');
  const range = corridor(initialHz, goal, toleranceCents);
  const next = Math.min(
    range.high,
    Math.max(range.low, anchorHz * 2 ** ((dir * STEP_CENTS) / 1200))
  );
  if (Math.round(next * 10) === Math.round(anchorHz * 10)) return hold('edge');
  return { action: dir > 0 ? 'up' : 'down', nextHz: next };
}

/** The measured anchor a first take offers, or null when the take is not usable. */
export function offeredAnchor(anchorHz: number, evidence: TakeEvidence) {
  const center = median(evidence.errors);
  if (center === null || !usable(evidence)) return null;
  const offered = roundAnchor(anchorHz * 2 ** (center / 1200));
  return offered >= ANCHOR_BOUNDS_HZ[0] && offered <= ANCHOR_BOUNDS_HZ[1] ? offered : null;
}

export const roundAnchor = (hz: number) => Math.round(hz * 10) / 10;
/** An anchor as text: "180 Hz", or "185.3 Hz" when it has a tenth. */
export const anchorHz = (value: number) =>
  (Math.round(value * 10) % 10 ? roundAnchor(value).toFixed(1) : String(Math.round(value))) + ' Hz';
const SOURCE_TEXT: Record<string, string> = {
  default: 'Default anchor',
  history: 'Anchor from your recordings',
  assessment: 'Anchor from your assessment',
  saved: 'Saved practice anchor',
};
/** Where an anchor came from, in the glossary's interface copy: "Default anchor (180 Hz)". */
export const anchorSource = (source: string | null | undefined, value: number) =>
  (SOURCE_TEXT[source ?? 'default'] ?? SOURCE_TEXT.default) + ' (' + anchorHz(value) + ')';

export function stepContext(initialHz: number, target: TakeContext['target']): StepContext {
  return {
    initial_anchor_hz: roundAnchor(initialHz),
    goal_fingerprint: target.goal_fingerprint,
    goal_low_hz: target.goal_low_hz!,
    goal_high_hz: target.goal_high_hz!,
    goal_direction: target.goal_direction,
  };
}

/** The saved initial anchor when the saved context still describes `target`'s goal, else null. */
export function savedInitial(saved: string | null | undefined, target: TakeContext['target']) {
  let parsed: unknown;
  try {
    parsed = JSON.parse(saved ?? 'null');
  } catch {
    return null;
  }
  if (!isRecord(parsed)) return null;
  const same =
    parsed.goal_fingerprint === target.goal_fingerprint &&
    parsed.goal_low_hz === target.goal_low_hz &&
    parsed.goal_high_hz === target.goal_high_hz &&
    parsed.goal_direction === target.goal_direction;
  const anchor = parsed.initial_anchor_hz;
  return same && typeof anchor === 'number' && Number.isFinite(anchor) && anchor > 0
    ? anchor
    : null;
}
