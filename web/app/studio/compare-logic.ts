import {
  CAPTURE_LEVEL_GAP_DB,
  LOW_SAMPLE_RATE_SKIP_HZ,
  NARROWBAND_MAX_HZ,
} from '../application/acoustics.generated';
import type { Band, CompareSide, CompareModel } from './types';
import * as M from './timeline-math';

type ComparableSession = Pick<CompareSide, 'method_versions' | 'headlines' | 'analysisSettings'>;
const FORMANT_SETTINGS = ['max_formant_hz', 'optimize_formant_ceiling', 'formant_mode'] as const;
/*
 * Pure logic for Studio's Compare: whether a headline's method changed between the
 * two takes, the headline values, the overlay preparation and the compare deep-link
 * grammar, unit-testable without a DOM.
 *
 * Headlines are the denormalized session scalars served by GET /sessions
 * (SESSION_HEADLINE_KEYS): median pitch (f0), resonance (formant dispersion in
 * Hz — never a 0-100 score), and expressiveness (ST).
 */

// Compare the saved headline versions and any formant settings known for both readings.
export function methodChanged(
  a: ComparableSession | null | undefined,
  b: ComparableSession | null | undefined,
  key: string
) {
  if (a?.method_versions?.[key] !== b?.method_versions?.[key]) return true;
  if (key !== 'formant_dispersion') return false;
  return FORMANT_SETTINGS.some((setting) => {
    const older = a?.analysisSettings?.[setting];
    const newer = b?.analysisSettings?.[setting];
    // A null ceiling records automatic selection. Other null settings are unspecified.
    return setting === 'max_formant_hz'
      ? older !== undefined && newer !== undefined && older !== newer
      : older != null && newer != null && older !== newer;
  });
}

// A session's headline scalar for one metric, or null when absent/NaN.
export function headlineValue(session: ComparableSession | null | undefined, key: string) {
  const h = session && session.headlines;
  if (!h) return null;
  const v = h[key];
  return v == null || isNaN(v) ? null : Number(v);
}

function recordingDuration(side: CompareSide) {
  return Number(side.timeline?.duration || side.durationSeconds || 0);
}

// Prepare the width-independent contours once per take. Smoothing (the two
// moving-median passes over the full recording) is separated from sampling
// so theme and resize repaints skip it.
export function prepareOverlay(session: CompareSide | null | undefined) {
  if (!session) return null;
  const duration = recordingDuration(session);
  if (!(duration > 0)) return null;
  const contours = M.smoothContours(session.timeline || {}, session.resonance || null);
  return { duration: duration, pitch: contours.pitch, dispersion: contours.dispersion };
}

// Resample prepared contours for the current plot width. The normalized
// duration remains attached so each take maps to the same 0–100% x-axis.
export function sampleOverlay(prepared: ReturnType<typeof prepareOverlay>, plotWidth: number) {
  if (!prepared) return null;
  const buckets = M.bucketCount(plotWidth);
  return {
    duration: prepared.duration,
    pitch: M.resampleToGrid(prepared.pitch, prepared.duration / buckets),
    dispersion: M.resampleToGrid(prepared.dispersion, prepared.duration / buckets),
  };
}

export function parseTimestamp(session: { timestamp?: string | null } | null | undefined) {
  const t = Date.parse(session?.timestamp || '');
  return isNaN(t) ? null : t;
}

// Parse a compare deep-link arg "<idA>/vs/<idB>" -> { aId, bId } or null.
// The ids are opaque; only the "/vs/" infix marks a compare link, so a plain
// "#recordings/<id>" arg (no infix) returns null and loads as a single session.
export function parseCompareArg(arg: string | null | undefined) {
  if (arg == null) return null;
  const m = String(arg).match(/^(.+?)\/vs\/(.+)$/);
  if (!m) return null;
  const aId = m[1];
  const bId = m[2];
  if (!aId || !bId) return null;
  return { aId: aId, bId: bId };
}

// Build the hash body for a compare deep link (no leading '#').
export function compareArg(aId: string, bId: string) {
  return 'recordings/' + aId + '/vs/' + bId;
}

type OverlayGrid = NonNullable<ReturnType<typeof sampleOverlay>>['pitch'];

function valuesFromGrid(grid: OverlayGrid | null | undefined) {
  return grid ? grid.values.filter((v): v is number => v != null && !isNaN(v)) : [];
}

const reasons = {
  setup_fingerprint_mismatch: 'The microphone, browser or saved site data differed.',
  sample_rate_mismatch: 'The recording sample rates differed.',
  effective_bandwidth_mismatch: 'One recording has fewer high frequencies.',
  noise_floor_mismatch: 'The quietest moments were louder in one recording.',
  snr_mismatch: 'The voice was further above the quietest moments in one recording.',
};

type Reason = keyof typeof reasons;
type Capture = CompareSide['audio_info'];

// The other reasons also differ when the same setup records louder speech or fewer pauses.
const SETUP_REASONS: Reason[] = ['setup_fingerprint_mismatch', 'sample_rate_mismatch'];

// An untagged recording can still show a measurable change in recording conditions.
export function captureMismatches(a: Capture, b: Capture): Reason[] {
  if (!a || !b) return [];
  const result: Reason[] = [];
  if (a.setup_fingerprint && b.setup_fingerprint && a.setup_fingerprint !== b.setup_fingerprint)
    result.push('setup_fingerprint_mismatch');
  const low = Math.min(a.sample_rate, b.sample_rate);
  const high = Math.max(a.sample_rate, b.sample_rate);
  if ((low < LOW_SAMPLE_RATE_SKIP_HZ && high >= LOW_SAMPLE_RATE_SKIP_HZ) || high >= 2 * low)
    result.push('sample_rate_mismatch');
  const x = a.effective_bandwidth_hz,
    y = b.effective_bandwidth_hz;
  if (
    x != null &&
    y != null &&
    Math.min(x, y) <= NARROWBAND_MAX_HZ &&
    Math.max(x, y) > NARROWBAND_MAX_HZ
  )
    result.push('effective_bandwidth_mismatch');
  const gap = (l?: number | null, r?: number | null) =>
    l != null && r != null && Math.abs(l - r) >= CAPTURE_LEVEL_GAP_DB;
  if (gap(a.noise_floor_dbfs, b.noise_floor_dbfs)) result.push('noise_floor_mismatch');
  if (gap(a.estimated_snr_db, b.estimated_snr_db)) result.push('snr_mismatch');
  return result;
}

// Match compare_capture_conditions. Similar acoustics alone cannot identify the microphone.
export function setupWarning(a: Capture, b: Capture) {
  const changes = captureMismatches(a, b);
  if (changes.length)
    return {
      kind: 'changed' as const,
      subject: changes.some((code) => SETUP_REASONS.includes(code)) ? 'setup' : 'conditions',
      reason: changes.map((code) => reasons[code]).join(' '),
    };
  if (!a?.setup_fingerprint || !b?.setup_fingerprint)
    return {
      kind: 'unknown' as const,
      subject: 'setup',
      reason: 'We can’t tell whether these recordings used the same microphone.',
    };
  return null;
}

export interface ResonanceScaleComparison {
  older: number | null;
  newer: number | null;
  changed: boolean;
  deltaPct: number | null;
  steady: boolean;
  mdc95Pct: number | null;
  olderNote: string | null;
  newerNote: string | null;
}

function resonanceScaleMetric(side: CompareSide | null | undefined) {
  return side?.metrics?.find((m) => m.key === 'resonance_scale');
}

function resonanceScaleNote(side: CompareSide | null | undefined): string | null {
  return resonanceScaleMetric(side)?.extras?.unavailable_note ?? null;
}

function resonanceScaleVoicedSeconds(side: CompareSide | null | undefined): number | null {
  const voiced = side?.resonance_scale_voiced_s ?? resonanceScaleMetric(side)?.extras?.voiced_s;
  return typeof voiced === 'number' && Number.isFinite(voiced) && voiced > 0 ? voiced : null;
}

// Same-speaker MDC95 in 100 × ln(ratio) from benchmarks/RESONANCE_SCALE.md.
// Interpolate between the measured median usable durations on log axes.
export function resonanceScaleMdc95Pct(voicedSeconds: number): number {
  const clamped = Math.max(7.78, Math.min(32.31, voicedSeconds));
  if (clamped <= 15.46) {
    const w = Math.log(clamped / 7.78) / Math.log(15.46 / 7.78);
    return 6.12 ** (1 - w) * 4.2 ** w;
  }
  const w = Math.log(clamped / 15.46) / Math.log(32.31 / 15.46);
  return 4.2 ** (1 - w) * 3.21 ** w;
}

// Compare saved resonance_scale between the older (a) and newer (b) takes.
// Returns null only when neither recording has a reading or a withheld reason.
export function compareResonanceScale(
  a: CompareSide | null | undefined,
  b: CompareSide | null | undefined
): ResonanceScaleComparison | null {
  const older = headlineValue(a, 'resonance_scale');
  const newer = headlineValue(b, 'resonance_scale');
  const olderNote = older == null ? resonanceScaleNote(a) : null;
  const newerNote = newer == null ? resonanceScaleNote(b) : null;
  if (older == null && newer == null && olderNote == null && newerNote == null) return null;
  const changed = older != null && newer != null && methodChanged(a, b, 'resonance_scale');
  if (
    changed ||
    setupWarning(a?.audio_info, b?.audio_info) ||
    older == null ||
    newer == null ||
    older <= 0 ||
    newer <= 0
  ) {
    return {
      older,
      newer,
      changed,
      deltaPct: null,
      steady: false,
      mdc95Pct: null,
      olderNote,
      newerNote,
    };
  }
  const deltaPct = (newer / older - 1) * 100;
  const voicedA = resonanceScaleVoicedSeconds(a);
  const voicedB = resonanceScaleVoicedSeconds(b);
  // Missing voiced duration falls back to the conservative short-take floor.
  const minVoiced = voicedA != null && voicedB != null ? Math.min(voicedA, voicedB) : 0;
  const mdc95Pct = resonanceScaleMdc95Pct(minVoiced);
  const logDeltaPct = Math.abs(100 * Math.log(newer / older));
  const steady = logDeltaPct < mdc95Pct;
  return { older, newer, changed, deltaPct, steady, mdc95Pct, olderNote, newerNote };
}

// The value range one overlay lane spans: both takes' values, the band, and for pitch the
// reference ranges. The ranges are a server-wide constant (results_view.FRONTEND_RANGES), so one
// side's copy covers both takes.
export function overlayBounds(
  model: CompareModel,
  laneKey: string,
  gridA: OverlayGrid | null | undefined,
  gridB: OverlayGrid | null | undefined,
  target: Band | null | undefined
) {
  const vals = valuesFromGrid(gridA).concat(valuesFromGrid(gridB));
  const side = (model.a && model.a.ranges) || (model.b && model.b.ranges) || {};
  return M.laneBounds(vals, laneKey === 'pitch' ? side.pitch : null, target);
}
