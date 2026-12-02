import { VTL_SPEED_OF_SOUND_CM_S } from './application/acoustics.generated';
import * as validators from './application/validators.js';
import { validateSettings, type Contracts } from './application/contracts';
import { bandWidthSt } from './band-status';

export interface Band {
  low: number;
  high: number;
}
export interface OptionalBand {
  low?: number | null;
  high?: number | null;
}
export interface Domain {
  min: number;
  max: number;
  unit: string;
  step: number;
}

// The values a saved band may hold per editable metric. Profiles carry no hard domain (only
// reference bands), so these are generous physical guards against a fat-fingered entry, not the
// reference band itself; the reference bands sit well inside them (models/ranges.py). Keys
// match the target_overrides / effective-profile metric keys. `step` is one arrow-key step.
export const DOMAINS: Record<string, Domain> = {
  pitch: { min: 60, max: 400, unit: 'Hz', step: 1 },
  resonance: { min: 700, max: 1800, unit: 'Hz', step: 5 },
  // Pitch SD in semitones. The default expressiveness band is 3-6 ST.
  expressiveness: { min: 0.5, max: 12, unit: 'ST', step: 0.1 },
};

function isNum(v: unknown): v is number {
  return typeof v === 'number' && isFinite(v);
}

// Why an edited band cannot be saved, or null: both edges must be numbers inside the metric's
// domain, low below high.
export function bandError(metricKey: string, low: unknown, high: unknown) {
  if (!isNum(low) || !isNum(high)) return 'Enter two numbers.';
  if (!(low < high)) return 'Low must be below high.';
  const d = DOMAINS[metricKey];
  if (d && (low < d.min || high > d.max))
    return 'Keep the band between ' + d.min + ' and ' + d.max + ' ' + d.unit + '.';
  return null;
}

// A note for a valid band narrower than one semitone, or null. Readings vary
// by more than that between takes, so such a band reads near or outside most
// of the time; the note says so and saving stays allowed
// (docs/design/near-margin.md).
export function narrowBandNote(metricKey: string, low: unknown, high: unknown) {
  if (!isNum(low) || !isNum(high)) return null;
  const width = bandWidthSt(metricKey, { low: low, high: high });
  if (width == null || width >= 1) return null;
  return 'This band is narrower than one semitone, so most takes will read near or outside it. You can still save it.';
}

// Why an edited pitch range cannot be saved, or null when it can. The bounds
// come from the generated AnalysisSettings validator, so the message names the
// same limits the server enforces.
export function pitchRangeError(floor: unknown, ceiling: unknown) {
  if (!isNum(floor) || !isNum(ceiling)) return 'Enter a pitch floor and a pitch ceiling.';
  try {
    validateSettings({ pitch_floor: floor, pitch_ceiling: ceiling });
    return null;
  } catch {
    const limit = (validators.AnalysisSettings.errors || []).find(function (error) {
      return error.keyword === 'minimum' || error.keyword === 'maximum';
    });
    if (!limit) return 'The pitch ceiling must be above the floor.';
    return (
      'The pitch ' +
      (limit.instancePath === '/pitch_floor' ? 'floor' : 'ceiling') +
      ' must be ' +
      (limit.keyword === 'minimum' ? 'at least ' : 'at most ') +
      limit.params.limit +
      ' Hz.'
    );
  }
}

// Python's round(x, 2): half to even, decided on the exact binary value. A
// double is an exact tie at the second decimal only when x * 8 is an odd
// integer (x ends in .125, .375, .625 or .875); toFixed, which picks the
// nearer candidate from the exact value, handles every other input.
function roundLikePython2(x: number) {
  const eighths = x * 8;
  if (Number.isInteger(eighths) && Math.abs(eighths) % 2 === 1) {
    const floor = Math.floor(x * 100);
    return (floor % 2 === 0 ? floor : floor + 1) / 100;
  }
  return Number(x.toFixed(2));
}

// Apparent tract length (cm) implied by a formant-dispersion value:
// VTL_SPEED_OF_SOUND_CM_S / (2 * dispersion_hz) rounded to 2 decimals, the same conversion and
// rounding as models/acoustics.py vtl_cm_from_dispersion, so the browser and
// the engine agree to the digit (tests/fixtures/web/vtl-parity.json). No cap:
// the credibility cap (MAX_CREDIBLE_VTL_CM) is the engine's rule for what it stores, and the
// timeline converts per-frame dispersions below 700 Hz. Null when the input
// is not a positive finite number.
export function vtlCm(dispersionHz: unknown) {
  if (!isNum(dispersionHz) || dispersionHz <= 0) return null;
  return roundLikePython2(VTL_SPEED_OF_SOUND_CM_S / (2 * dispersionHz));
}

// A dispersion series (Hz) in cm, frame by frame; a missing frame stays missing.
export function vtlCmValues(values: Array<number | null>) {
  return values.map((v) => (v == null ? null : vtlCm(v)));
}

// The formant dispersion (Hz) an apparent tract length implies, unrounded: the inverse of
// vtlCm, for a band edited in centimeters. NaN when the input is not a positive number.
export function dispersionHz(lengthCm: number) {
  return isNum(lengthCm) && lengthCm > 0 ? VTL_SPEED_OF_SOUND_CM_S / (2 * lengthCm) : Number.NaN;
}

// The name of F1–F3 spacing on every surface that draws it: the live gauge, the timeline, Compare's
// lane and the saved take. It differs from the headline's Resonance (whole-recording dispersion).
export const RESONANCE_F1_F3_NAME = 'Resonance (F1–F3)';

// The display label for a resonance unit. dispersion_hz is the canonical
// default (the source-of-truth metric); vtl_cm is a derived display unit.
export function resonanceUnitLabel(unit?: string) {
  return unit === 'vtl_cm' ? 'cm' : 'Hz';
}

// Present a formant-dispersion reading (the source-of-truth Hz value) in the
// user's chosen resonance display unit. vtl_cm is a monotonic-decreasing
// transform (VTL = VTL_SPEED_OF_SOUND_CM_S / (2 * dispersion_hz)), NEVER a 0–100 score; `digits`
// reflect the unit's useful precision. `value` is null when the input isn't a
// positive number. Every surface routes its resonance readout through this so
// the unit is honored identically and the Hz metric stays the source of truth.
export function resonanceReading(dispersionHz: unknown, unit?: string) {
  if (unit === 'vtl_cm') {
    return { value: vtlCm(dispersionHz), unit: 'cm', digits: 1 };
  }
  return { value: isNum(dispersionHz) ? dispersionHz : null, unit: 'Hz', digits: 0 };
}

// A {low, high} target band (in dispersion Hz) presented in the chosen unit.
// Because vtl_cm inverts the axis (a higher dispersion = a shorter tract), the
// endpoints SWAP so low ≤ high still holds in display space. Null when the
// band is incomplete OR when either endpoint can't be converted (e.g. a
// non-positive dispersion → vtlCm null): a half-null cm band would render as
// "12.5–null", so reject the whole band honestly instead.
export function resonanceBand(band: OptionalBand | null | undefined, unit?: string): Band | null {
  if (!band || !isNum(band.low) || !isNum(band.high)) return null;
  if (unit === 'vtl_cm') {
    const low = vtlCm(band.high);
    const high = vtlCm(band.low);
    if (low == null || high == null) return null;
    return { low: low, high: high };
  }
  return { low: band.low, high: band.high };
}

export function bandsEqual(a: OptionalBand | null | undefined, b: OptionalBand | null | undefined) {
  if (!a || !b) return a === b; // both null-ish counts as equal
  return a.low === b.low && a.high === b.high;
}

// Turn edited bands into a target_overrides PATCH against the profile defaults:
// a metric whose edited band equals the profile default clears its override
// (null, idempotent); any other value sets it. Only metrics present in `edited`
// are touched, so an untargeted metric is never sent. A saved exercise anchor
// stays with the edited band; its step context described the old band, so it goes.
export function diffOverrides(
  defaults: Record<string, OptionalBand | null | undefined>,
  edited: Record<string, OptionalBand | null | undefined>,
  saved: Record<string, { anchor?: number | null } | null | undefined> = {}
) {
  const patch: Record<string, (Partial<Band> & { anchor?: number }) | null> = {};
  Object.keys(edited).forEach(function (metric) {
    const e = edited[metric];
    if (!e || !isNum(e.low) || !isNum(e.high)) return;
    const def = defaults[metric],
      anchor = saved[metric]?.anchor;
    const keep = anchor != null ? { anchor: anchor } : null;
    if (def && bandsEqual(def, e)) patch[metric] = keep;
    else patch[metric] = { low: e.low, high: e.high, ...keep };
  });
  return patch;
}

// Shown next to a whisper-backend option the server reports as not installed.
export const BACKEND_MISSING_ANNOTATION = 'not installed';

// Backend option values are hyphenated ("faster-whisper"); the capabilities
// report keys them with underscores ("faster_whisper"). Normalize so the two
// line up.
function normalizeBackendKey(value: string | null | undefined) {
  return String(value == null ? '' : value).replace(/-/g, '_');
}

// Arrays are typeof "object" too, so a plain-object check keeps a malformed
// report (e.g. transcription serialized as a list) from slipping past the
// shape guard and yielding inconsistent per-backend answers.
function isPlainObject(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === 'object' && !Array.isArray(value);
}

// True when a /config `capabilities` value is PRESENT but not the expected
// {transcription: {...}} object shape — a server-side schema regression the
// caller should leave a breadcrumb for. Absent (null/undefined) is NOT
// malformed: old servers legitimately omit the field. A missing
// `transcription` sub-object is also tolerated (a future report may describe
// other capability families only).
export function capabilitiesMalformed(capabilities: unknown) {
  if (capabilities == null) return false;
  if (!isPlainObject(capabilities)) return true;
  const transcription = capabilities.transcription;
  return transcription != null && !isPlainObject(transcription);
}

export function whisperOptionLabel(value: string) {
  if (value === 'auto') return 'Auto (fastest available)';
  if (value === 'mlx') return 'MLX (Apple Silicon)';
  if (value === 'faster-whisper') return 'faster-whisper';
  return value;
}

// Whether a whisper-backend <select> option is usable on this host, given the
// GET /config `capabilities` report. Returns { available, annotation }:
// annotation is the "not installed" hint when unavailable, else null.
//
//   - a specific backend ("mlx", "faster-whisper") is available iff its
//     normalized capability key is true — or unreported (fail open: don't
//     disable what the report can't vouch is missing).
//   - "auto" resolves server-side to a specific backend, so it inherits the
//     same per-key fail-open rule: unavailable only when every known backend
//     is explicitly reported false. A partial report that omits a backend
//     must not disable auto while that backend's own option stays enabled —
//     the two would contradict on screen. (Server nuance: auto prefers MLX
//     only on macOS-arm64 and falls back to faster-whisper elsewhere —
//     resolve_whisper_backend in engine/transcription.py never picks mlx off
//     Apple Silicon and raises for an explicit mlx there — so this client
//     rule slightly over-approximates availability on exotic hosts; the
//     server remains the authority at analysis time.)
//   - a missing/absent capabilities report (an old server) is treated as
//     all-available, so the selector is never bricked. A malformed report
//     (see capabilitiesMalformed) gets the same all-available treatment
//     here; the breadcrumb is the caller's job.
export function backendAvailability(
  capabilities: unknown,
  backendValue: string | null | undefined
) {
  const transcription = isPlainObject(capabilities) ? capabilities.transcription : null;
  if (!isPlainObject(transcription)) {
    return { available: true, annotation: null };
  }
  // Per-key fail-open rule: explicitly reported false -> unavailable;
  // reported true or unreported -> available.
  const keyAvailable = (key: string) => {
    if (Object.prototype.hasOwnProperty.call(transcription, key)) {
      return !!transcription[key];
    }
    return true;
  };
  const key = normalizeBackendKey(backendValue);
  const available =
    key === 'auto' ? keyAvailable('faster_whisper') || keyAvailable('mlx') : keyAvailable(key);
  return { available: available, annotation: available ? null : BACKEND_MISSING_ANNOTATION };
}

/** A profile as a radio option: its name, and its pitch band to start or that it has none (Settings and first run). */
export function profileOption(profile: Contracts['Profiles']['profiles'][number]) {
  const pitch = profile.target_bands.pitch;
  return {
    value: profile.key,
    label: profile.display_name,
    caption: pitch
      ? `Pitch band ${pitch.low}–${pitch.high} Hz to start.`
      : 'No bands, just your numbers over time.',
  };
}
