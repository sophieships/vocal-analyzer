/*
 * Pure formatting and smoothing rules for live connected-speech resonance scale and personal
 * vowel envelope snapshot shift in Practice (`resonance-snapshot.ts`).
 */
import type { Contracts } from '../application/contracts';
import type {
  SnapshotCalibrationSummary,
  SnapshotMatchReading,
} from '../application/vowel-snapshot';
import { sameTask, taskText, type Task } from './snapshot-reference';

type LiveResonanceScale = NonNullable<Contracts['RealtimePacket']['resonance_scale']>;

const SIGNED = (pct: number) => (pct >= 0 ? '+' : '−') + Math.abs(pct).toFixed(1) + '%';

/** Neutral plain-English readout for streaming connected-speech `resonance_scale`. */
export function formatScaleReadout(estimate: LiveResonanceScale | null | undefined): string {
  if (!estimate) return '';
  if (estimate.scale != null && estimate.confidence === 'low') {
    return 'Keep speaking. The resonance estimate is still settling.';
  }
  if (estimate.scale != null) {
    const pct = (estimate.scale - 1.0) * 100.0;
    const spread =
      estimate.uncertainty_pct != null ? ` (±${estimate.uncertainty_pct.toFixed(1)}%)` : '';
    const ratio = `${estimate.scale.toFixed(2)}×`;
    const direction = Math.abs(pct) < 0.5 ? 'near neutral' : pct > 0 ? 'brighter' : 'darker';
    return `Connected speech: ${SIGNED(pct)} ${direction} (${ratio})${spread}`;
  }
  const reasons = estimate.reasons ?? [];
  if (reasons.includes('sample_rate_below_16khz')) {
    return 'Connected-speech scale needs 16 kHz or higher audio.';
  }
  if (reasons.includes('too_little_sound_variety')) {
    return 'Keep speaking varied words, or calibrate a vowel snapshot.';
  }
  if (reasons.includes('competing_scale_minimum')) {
    return 'Connected-speech reading uncertain — keep speaking naturally.';
  }
  if (reasons.includes('scale_out_of_range')) {
    return 'Connected-speech reading out of range.';
  }
  if (reasons.includes('warming_up')) {
    const voicedS = estimate.voiced_s ?? 0;
    return voicedS > 0
      ? `Connected speech warming up (${voicedS.toFixed(1)} s voiced)…`
      : 'Speak varied words for connected-speech resonance.';
  }
  return '';
}

/** Progress line while collecting glide frames for a personal vowel snapshot. */
export function formatCalibrationProgress(frames: number): string {
  return frames > 0
    ? `Calibrating vowel — glide gently across pitch (${frames} voiced frames)…`
    : 'Calibrating vowel — hold your vowel and glide gently across pitch…';
}

/** Neutral summary caption for a locked personal vowel envelope baseline. */
export function formatVowelBaselineCaption(
  summary: SnapshotCalibrationSummary,
  task: Task,
  currentTask: Task
): string {
  const range = `${Math.round(summary.f0_min_hz)}–${Math.round(summary.f0_max_hz)} Hz`;
  const cov = `${Math.round(summary.coverage_below_2500_hz * 100)}% coverage`;
  const base = `Vowel baseline · ${taskText(task)} · ${range} (${cov})`;
  return sameTask(task, currentTask)
    ? base
    : `${base} · Task changed — recalibrate for ${taskText(currentTask)}.`;
}

/** An uncertain frame breaks the hold. Older shifts must not survive the next clear reading. */
export function recentShifts(previous: readonly number[], reading: SnapshotMatchReading) {
  if (reading.confidence !== 'moderate' && reading.confidence !== 'high') return [];
  return reading.shift_pct == null ? [] : [...previous, reading.shift_pct].slice(-5);
}

/** Median of recent shift samples (short ~100 ms window) to steady single-frame jitter. */
export function medianShift(samples: readonly number[]): number | null {
  if (!samples.length) return null;
  const sorted = [...samples].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

/** Real-time brightness shift line against a locked personal vowel baseline. */
export function formatVowelShiftReadout(
  smoothedShiftPct: number | null,
  latest: SnapshotMatchReading | null
): string {
  if (smoothedShiftPct != null) {
    if (Math.abs(smoothedShiftPct) < 0.5) return `Vowel shift: ${SIGNED(0)} (matching baseline)`;
    return smoothedShiftPct > 0
      ? `Vowel shift: ${SIGNED(smoothedShiftPct)} brighter than baseline`
      : `Vowel shift: ${SIGNED(smoothedShiftPct)} darker than baseline`;
  }
  if (!latest) return 'Hold your vowel to read live brightness shift.';
  if (latest.confidence === 'low') return 'Uncertain reading. Recalibrate with a wider glide.';
  if (latest.reason === 'insufficient_baseline_support') {
    return 'Outside calibrated pitch/harmonic support — recalibrate with a wider glide.';
  }
  if (latest.reason === 'shift_out_of_range') return 'Vowel shift outside trackable range.';
  return 'Hold your vowel to read live brightness shift.';
}
