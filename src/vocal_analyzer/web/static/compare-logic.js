/*
 * Pure logic for Studio's A/B compare mode — extracted so the pair-suggestion
 * heuristic, the headline delta math, and the compare deep-link grammar are
 * unit-testable without a DOM. Attaches to window in the browser / globalThis
 * under Node (like studio-logic.js and home-math.js).
 *
 * Headlines are the denormalized session scalars served by GET /sessions
 * (SESSION_HEADLINE_KEYS): median pitch (f0), resonance (formant dispersion in
 * Hz — never a 0-100 score), and expressiveness (ST). Deltas read B relative to
 * A; goal direction is band-relative (moving toward the target band is progress
 * whether pitch climbs from below or eases from above), mirroring home-math's
 * deltaDirection so the two surfaces can never disagree about "better".
 */
(function (root) {
  "use strict";

  // The three headline metrics compared A/B, in display order. `target` maps to
  // the key in the served `targets` object so a band-relative direction can be
  // computed; resonance stays formant dispersion in Hz.
  var COMPARE_FIELDS = [
    { key: "f0", label: "Median pitch", unit: "Hz", digits: 0, target: "pitch" },
    {
      key: "formant_dispersion",
      label: "Resonance · formant dispersion",
      unit: "Hz",
      digits: 0,
      target: "resonance",
    },
    { key: "pitch_expressiveness", label: "Expressiveness", unit: "ST", digits: 1, target: "expressiveness" },
  ];

  // A session's headline scalar for one metric, or null when absent/NaN.
  function headlineValue(session, key) {
    var h = session && session.headlines;
    if (!h) return null;
    var v = h[key];
    return v == null || isNaN(v) ? null : Number(v);
  }

  // Distance from a value to a {low, high} band (0 inside the band). A missing
  // or half band means "no band to be relative to" -> 0.
  function bandDistance(value, band) {
    if (!band || band.low == null || band.high == null) return 0;
    if (value < band.low) return band.low - value;
    if (value > band.high) return value - band.high;
    return 0;
  }

  // Goal-direction of B relative to A against a target band:
  //   "toward" — B sits closer to (or inside) the band than A did (progress)
  //   "away"   — B sits farther from the band than A did (regression)
  //   "flat"   — no band, or no meaningful move, or an equal-distance shuffle
  // Direction ≠ arrow shape: for a feminization user a pitch drop below the band
  // is a regression even though the raw delta is negative.
  function deltaDirection(a, b, band) {
    if (a == null || b == null) return "flat";
    if (Math.abs(b - a) < 0.05) return "flat";
    if (!band || band.low == null || band.high == null) return "flat";
    var now = bandDistance(b, band);
    var before = bandDistance(a, band);
    if (now < before) return "toward";
    if (now > before) return "away";
    return "flat";
  }

  function bandFor(targets, field) {
    var t = targets && field.target ? targets[field.target] : null;
    return t && t.low != null && t.high != null ? t : null;
  }

  // Headline delta rows for the A/B table. Each row carries the field metadata,
  // both sessions' values, the delta (b - a), and the band-relative direction.
  // A metric absent from BOTH sessions is dropped (nothing to compare); a
  // single-sided value still renders with a null delta so the present number
  // stays visible rather than vanishing.
  function headlineDeltas(sessionA, sessionB, targets) {
    var rows = [];
    COMPARE_FIELDS.forEach(function (field) {
      var a = headlineValue(sessionA, field.key);
      var b = headlineValue(sessionB, field.key);
      if (a == null && b == null) return;
      var delta = a != null && b != null ? b - a : null;
      rows.push({
        key: field.key,
        label: field.label,
        unit: field.unit,
        digits: field.digits,
        a: a,
        b: b,
        delta: delta,
        direction: delta == null ? "flat" : deltaDirection(a, b, bandFor(targets, field)),
      });
    });
    return rows;
  }

  // Prepare the width-independent contours once per take. Smoothing and
  // dispersion derivation are deliberately separated from sampling so theme
  // and resize repaints never redo full-recording work on the main thread.
  function prepareOverlay(session, timelineMath) {
    var side = session || {};
    var data = side.timeline || {};
    var M = timelineMath || root.vaTimelineMath;
    var duration = Number(data.duration || side.durationSeconds || 0);
    if (!M || typeof M.smoothContours !== "function" || !(duration > 0)) return null;
    var contours = M.smoothContours(data);
    return { duration: duration, pitch: contours.pitch, dispersion: contours.dispersion };
  }

  // Resample prepared contours for the current plot width. The normalized
  // duration remains attached so each take maps to the same 0–100% x-axis.
  function sampleOverlay(prepared, plotWidth, timelineMath) {
    if (!prepared) return null;
    var M = timelineMath || root.vaTimelineMath;
    if (!M || typeof M.resampleToGrid !== "function") return null;
    var buckets = Math.max(2, Math.floor(Math.max(1, plotWidth || 1) / 3.5));
    return {
      duration: prepared.duration,
      pitch: M.resampleToGrid(prepared.pitch, prepared.duration / buckets),
      dispersion: M.resampleToGrid(prepared.dispersion, prepared.duration / buckets),
    };
  }

  // Convenience composition retained for pure callers and compatibility.
  function overlaySeries(session, plotWidth, timelineMath) {
    return sampleOverlay(prepareOverlay(session, timelineMath), plotWidth, timelineMath);
  }

  function parseTimestamp(session) {
    var t = Date.parse(session && session.timestamp);
    return isNaN(t) ? null : t;
  }

  // Suggest an A/B pair from the session list. B is the currently open session
  // (or the newest, when none is open); A is the earlier session whose duration
  // is closest to B's — a like-for-like take rather than an arbitrary neighbour
  // — breaking ties toward the more recent candidate. Returns { aId, bId } or
  // null when there is no earlier session to pair with.
  function suggestPair(sessions, currentId) {
    var list = (sessions || []).filter(function (s) { return s && s.id != null; });
    if (list.length < 2) return null;
    var sorted = list.slice().sort(function (x, y) {
      return (parseTimestamp(y) || 0) - (parseTimestamp(x) || 0);
    });
    var b = null;
    if (currentId != null) {
      for (var i = 0; i < sorted.length; i++) {
        if (sorted[i].id === currentId) { b = sorted[i]; break; }
      }
    }
    if (!b) b = sorted[0];
    var bAt = parseTimestamp(b) || 0;
    var bDur = b.duration_seconds != null && !isNaN(b.duration_seconds)
      ? Number(b.duration_seconds) : null;
    var best = null;
    sorted.forEach(function (s) {
      if (s.id === b.id) return;
      var at = parseTimestamp(s) || 0;
      if (at >= bAt) return; // A must be strictly earlier than B
      var durGap = bDur != null && s.duration_seconds != null && !isNaN(s.duration_seconds)
        ? Math.abs(Number(s.duration_seconds) - bDur)
        : Infinity;
      if (!best || durGap < best.durGap || (durGap === best.durGap && at > best.at)) {
        best = { s: s, durGap: durGap, at: at };
      }
    });
    if (!best) return null;
    return { aId: best.s.id, bId: b.id };
  }

  // Parse a compare deep-link arg "<idA>/vs/<idB>" -> { aId, bId } or null.
  // The ids are opaque; only the "/vs/" infix marks a compare link, so a plain
  // "#analyze/<id>" arg (no infix) returns null and loads as a single session.
  function parseCompareArg(arg) {
    if (arg == null) return null;
    var m = String(arg).match(/^(.+?)\/vs\/(.+)$/);
    if (!m) return null;
    var aId = m[1];
    var bId = m[2];
    if (!aId || !bId) return null;
    return { aId: aId, bId: bId };
  }

  // Build the hash body for a compare deep link (no leading '#').
  function compareArg(aId, bId) {
    return "analyze/" + aId + "/vs/" + bId;
  }

  root.vaCompareLogic = {
    COMPARE_FIELDS: COMPARE_FIELDS,
    headlineValue: headlineValue,
    headlineDeltas: headlineDeltas,
    prepareOverlay: prepareOverlay,
    sampleOverlay: sampleOverlay,
    overlaySeries: overlaySeries,
    deltaDirection: deltaDirection,
    suggestPair: suggestPair,
    parseCompareArg: parseCompareArg,
    compareArg: compareArg,
  };
})(typeof window !== "undefined" ? window : globalThis);
