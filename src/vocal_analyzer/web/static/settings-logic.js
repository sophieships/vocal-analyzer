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

  root.vaSettingsLogic = {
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
