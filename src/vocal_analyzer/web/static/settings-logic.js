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
  //   - "auto" resolves server-side to whichever transcription backend is
  //     present, so it is available iff at least one is installed. (The server
  //     prefers MLX only on Apple Silicon and falls back to faster-whisper
  //     elsewhere; mlx_whisper only installs on Apple Silicon in practice, so
  //     the at-least-one rule matches the server's platform-aware pick.)
  //   - a specific backend ("mlx", "faster-whisper") is available iff its
  //     normalized capability key is true.
  //   - a missing/absent capabilities report (an old server, or a backend the
  //     report doesn't describe) is treated as available, so the selector is
  //     never bricked by an unknown or unreported capability. A malformed
  //     report (see capabilitiesMalformed) gets the same all-available
  //     treatment here; the breadcrumb is the caller's job.
  function backendAvailability(capabilities, backendValue) {
    var transcription = isPlainObject(capabilities) ? capabilities.transcription : null;
    if (!isPlainObject(transcription)) {
      return { available: true, annotation: null };
    }
    var key = normalizeBackendKey(backendValue);
    var available;
    if (key === "auto") {
      available = !!transcription.faster_whisper || !!transcription.mlx;
    } else if (Object.prototype.hasOwnProperty.call(transcription, key)) {
      available = !!transcription[key];
    } else {
      // A backend the report doesn't mention — don't disable what we can't
      // vouch is missing.
      available = true;
    }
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
    bandsEqual: bandsEqual,
    diffOverrides: diffOverrides,
    effectiveBand: effectiveBand,
  };
})(typeof window !== "undefined" ? window : globalThis);
