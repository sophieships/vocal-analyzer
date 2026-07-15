/*
 * Pure logic for the Settings surface — band validation/clamping, the
 * dispersion <-> vocal-tract-length conversion, and turning edited bands into a
 * target_overrides PATCH. Extracted from settings.js so it is unit-testable
 * under node without a DOM. Attaches to window in the browser / globalThis under
 * Node (like descriptors.js / practice-logic.js).
 */
(function (root) {
  "use strict";

  // Sanity clamp bounds per editable metric. Profiles carry no hard domain (only
  // reference bands), so these are generous physical guards against a fat-fingered
  // entry — NOT the reference band itself. The reference bands sit well inside
  // these (pitch ~90-255, dispersion ~990-1300 Hz; models/ranges.py), so the
  // bounds only reject clearly-implausible values. Keys match the target_overrides
  // / effective-profile metric keys ("pitch", "resonance").
  var DOMAINS = {
    pitch: { min: 60, max: 400, unit: "Hz", step: 1 },
    resonance: { min: 700, max: 1800, unit: "Hz", step: 5 },
    // Pitch SD in semitones — ~2-4 ST is typical conversational speech, so
    // the guard only rejects clearly-implausible entries.
    expressiveness: { min: 0.5, max: 12, unit: "ST", step: 0.1 },
  };

  function isNum(v) { return typeof v === "number" && isFinite(v); }

  function clamp(value, min, max) {
    if (!isNum(value)) return value;
    return Math.min(max, Math.max(min, value));
  }

  function clampBand(metricKey, low, high) {
    var d = DOMAINS[metricKey];
    if (!d) return { low: low, high: high };
    return { low: clamp(low, d.min, d.max), high: clamp(high, d.min, d.max) };
  }

  // Validate an edited band: both finite numbers, low < high.
  function validateBand(low, high) {
    if (!isNum(low) || !isNum(high)) return { ok: false, error: "Enter two numbers." };
    if (!(low < high)) return { ok: false, error: "Low must be below high." };
    return { ok: true, error: null };
  }

  // Vocal-tract length (cm) implied by a formant-dispersion value. Same formula
  // the server uses in engine/formants.py (VTL = 35000 / (2 * dispersion_hz) =
  // 17500 / dispersion_hz), rounded to 0.1 cm for this display hint — the server
  // keeps 2 decimals, so values may differ in the last digit. Null when the input
  // is not a positive number.
  function vtlCm(dispersionHz) {
    if (!isNum(dispersionHz) || dispersionHz <= 0) return null;
    return Math.round((17500 / dispersionHz) * 10) / 10;
  }

  // The display label for a resonance unit. dispersion_hz is the canonical
  // default (the source-of-truth metric); vtl_cm is a derived display unit.
  function resonanceUnitLabel(unit) {
    return unit === "vtl_cm" ? "cm" : "Hz";
  }

  // Present a formant-dispersion reading (the source-of-truth Hz value) in the
  // user's chosen resonance display unit. vtl_cm is a monotonic-decreasing
  // transform (VTL = 17500 / dispersion_hz), NEVER a 0–100 score; `digits`
  // reflect the unit's useful precision. `value` is null when the input isn't a
  // positive number. Every surface routes its resonance readout through this so
  // the unit is honored identically and the Hz metric stays the source of truth.
  function resonanceReading(dispersionHz, unit) {
    if (unit === "vtl_cm") {
      return { value: vtlCm(dispersionHz), unit: "cm", digits: 1 };
    }
    return { value: isNum(dispersionHz) ? dispersionHz : null, unit: "Hz", digits: 0 };
  }

  // A {low, high} target band (in dispersion Hz) presented in the chosen unit.
  // Because vtl_cm inverts the axis (a higher dispersion = a shorter tract), the
  // endpoints SWAP so low ≤ high still holds in display space. Null when the
  // band is incomplete OR when either endpoint can't be converted (e.g. a
  // non-positive dispersion → vtlCm null): a half-null cm band would render as
  // "12.5–null", so reject the whole band honestly instead.
  function resonanceBand(band, unit) {
    if (!band || !isNum(band.low) || !isNum(band.high)) return null;
    if (unit === "vtl_cm") {
      var low = vtlCm(band.high);
      var high = vtlCm(band.low);
      if (low == null || high == null) return null;
      return { low: low, high: high };
    }
    return { low: band.low, high: band.high };
  }

  function bandsEqual(a, b) {
    if (!a || !b) return a === b; // both null-ish counts as equal
    return a.low === b.low && a.high === b.high;
  }

  // Turn edited bands into a target_overrides PATCH against the profile defaults:
  // a metric whose edited band equals the profile default clears its override
  // (null, idempotent); any other value sets it. Only metrics present in `edited`
  // are touched, so an untargeted metric is never sent.
  function diffOverrides(defaults, edited) {
    var patch = {};
    Object.keys(edited).forEach(function (metric) {
      var e = edited[metric];
      if (!e || !isNum(e.low) || !isNum(e.high)) return;
      var def = defaults[metric];
      if (def && bandsEqual(def, e)) patch[metric] = null;
      else patch[metric] = { low: e.low, high: e.high };
    });
    return patch;
  }

  // The band to display for a metric: the override if it carries both bounds,
  // otherwise the profile default. Null when neither is available.
  function effectiveBand(defaultBand, override) {
    if (override && isNum(override.low) && isNum(override.high)) {
      return { low: override.low, high: override.high };
    }
    return defaultBand ? { low: defaultBand.low, high: defaultBand.high } : null;
  }

  // Shown next to a whisper-backend option the server reports as not installed.
  var BACKEND_MISSING_ANNOTATION = "not installed";

  // Backend option values are hyphenated ("faster-whisper"); the capabilities
  // report keys them with underscores ("faster_whisper"). Normalize so the two
  // line up.
  function normalizeBackendKey(value) {
    return String(value == null ? "" : value).replace(/-/g, "_");
  }

  // Arrays are typeof "object" too, so a plain-object check keeps a malformed
  // report (e.g. transcription serialized as a list) from slipping past the
  // shape guard and yielding inconsistent per-backend answers.
  function isPlainObject(value) {
    return !!value && typeof value === "object" && !Array.isArray(value);
  }

  // True when a /config `capabilities` value is PRESENT but not the expected
  // {transcription: {...}} object shape — a server-side schema regression the
  // caller should leave a breadcrumb for. Absent (null/undefined) is NOT
  // malformed: old servers legitimately omit the field. A missing
  // `transcription` sub-object is also tolerated (a future report may describe
  // other capability families only).
  function capabilitiesMalformed(capabilities) {
    if (capabilities == null) return false;
    if (!isPlainObject(capabilities)) return true;
    var transcription = capabilities.transcription;
    return transcription != null && !isPlainObject(transcription);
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
  function backendAvailability(capabilities, backendValue) {
    var transcription = isPlainObject(capabilities) ? capabilities.transcription : null;
    if (!isPlainObject(transcription)) {
      return { available: true, annotation: null };
    }
    // Per-key fail-open rule: explicitly reported false -> unavailable;
    // reported true or unreported -> available.
    function keyAvailable(key) {
      if (Object.prototype.hasOwnProperty.call(transcription, key)) {
        return !!transcription[key];
      }
      return true;
    }
    var key = normalizeBackendKey(backendValue);
    var available = key === "auto"
      ? keyAvailable("faster_whisper") || keyAvailable("mlx")
      : keyAvailable(key);
    return { available: available, annotation: available ? null : BACKEND_MISSING_ANNOTATION };
  }

  root.vaSettingsLogic = {
    BACKEND_MISSING_ANNOTATION: BACKEND_MISSING_ANNOTATION,
    backendAvailability: backendAvailability,
    capabilitiesMalformed: capabilitiesMalformed,
    DOMAINS: DOMAINS,
    clamp: clamp,
    clampBand: clampBand,
    validateBand: validateBand,
    vtlCm: vtlCm,
    resonanceUnitLabel: resonanceUnitLabel,
    resonanceReading: resonanceReading,
    resonanceBand: resonanceBand,
    bandsEqual: bandsEqual,
    diffOverrides: diffOverrides,
    effectiveBand: effectiveBand,
  };
})(typeof window !== "undefined" ? window : globalThis);
