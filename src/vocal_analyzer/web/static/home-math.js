/*
 * Pure math for the Home surface — extracted from home.js so the edge cases
 * (out-of-band meter clamping, the all-equal-values trend y-scale guard, the
 * suggested-focus thresholds) are unit-testable without a DOM. Attaches to
 * window in the browser and globalThis under Node (like descriptors.js).
 */
(function (root) {
  "use strict";

  // Fraction [0,1] of a value within [min,max]; 0 for missing/NaN/empty range.
  function ledFraction(value, min, max) {
    if (value == null || isNaN(value) || max === min) return 0;
    return Math.max(0, Math.min(1, (value - min) / (max - min)));
  }

  // Padded {lo, hi} domain for the trend chart. Expands to include the target
  // band, and guards the all-equal-values case (where hi-lo === 0) so the
  // y-scale never divides by zero and emits NaN/Infinity coordinates.
  function trendDomain(values, band) {
    var lo = Math.min.apply(null, values);
    var hi = Math.max.apply(null, values);
    if (band) {
      lo = Math.min(lo, band[0]);
      hi = Math.max(hi, band[1]);
    }
    var pad = (hi - lo) * 0.15 || 10;
    return { lo: lo - pad, hi: hi + pad };
  }

  // Suggested-focus state + message from the latest pitch vs the target band.
  function suggestedFocus(f0, targets) {
    if (f0 == null || isNaN(f0) || !targets || !targets.pitch) {
      return { state: "none", delta: 0, message: "Upload a recording to get a focus suggestion." };
    }
    var p = targets.pitch;
    if (f0 < p.low) {
      var below = Math.round(p.low - f0);
      return {
        state: "below",
        delta: below,
        message:
          "Your pitch sits " + below +
          " Hz below target. Practice gentle pitch slides into the band with live feedback.",
      };
    }
    if (f0 > p.high) {
      var above = Math.round(f0 - p.high);
      return { state: "above", delta: above, message: "Your pitch sits " + above + " Hz above target." };
    }
    return {
      state: "in",
      delta: 0,
      message: "Your pitch is in target. Try holding it steady across a longer reading.",
    };
  }

  // Distance from a value to a [low, high] band (0 inside the band).
  function bandDistance(value, band) {
    if (value < band[0]) return band[0] - value;
    if (value > band[1]) return value - band[1];
    return 0;
  }

  // Goal-direction semantics for a headline delta: "good" when the latest
  // take moved toward (or into) the target band, "bad" when it moved away,
  // "neutral" when there's no band, no meaningful change, or movement within
  // the band. Arrow shape alone can't say this — for a feminization user a
  // pitch *drop* below the band is a regression even though ▼ looks calm.
  function deltaDirection(delta, latest, band) {
    if (delta == null || isNaN(delta) || Math.abs(delta) < 0.05) return "neutral";
    if (!band || latest == null || isNaN(latest)) return "neutral";
    var prior = latest - delta;
    var now = bandDistance(latest, band);
    var before = bandDistance(prior, band);
    if (now < before) return "good";
    if (now > before) return "bad";
    return "neutral";
  }

  // Trend points ({t: ISO timestamp, v}) from the last `days` days. Points
  // with unparseable timestamps are dropped rather than guessed at.
  function filterRecentPoints(points, days, nowMs) {
    var cutoff = nowMs - days * 86400000;
    return (points || []).filter(function (p) {
      var t = Date.parse(p.t);
      return !isNaN(t) && t >= cutoff;
    });
  }

  // Analysis sessions and saved practice records merged into one
  // newest-first activity stream ({kind: "session"|"practice", at, item,
  // sessionId}). A practice record that saved a full analysis links it via
  // session_id: once that session is ready it is folded into the practice
  // row (sessionId set, bare session row suppressed) so one take never
  // shows twice. A dangling/unready session_id resolves to null — the
  // practice row simply has no session to open yet. Rows whose timestamp
  // won't parse sort as epoch — they sink rather than crash or float.
  function mergedActivity(sessions, practiceRecords) {
    var sessionIds = {};
    (sessions || []).forEach(function (s) { sessionIds[s.id] = true; });
    var claimed = {};
    var entries = [];
    (practiceRecords || []).forEach(function (rec) {
      var linked = rec.session_id && sessionIds[rec.session_id] ? rec.session_id : null;
      if (linked) claimed[linked] = true;
      entries.push({
        kind: "practice",
        at: Date.parse(rec.timestamp) || 0,
        item: rec,
        sessionId: linked,
      });
    });
    (sessions || []).forEach(function (s) {
      if (claimed[s.id]) return; // the linked practice row carries this take
      entries.push({
        kind: "session",
        at: Date.parse(s.timestamp) || 0,
        item: s,
        sessionId: s.id,
      });
    });
    entries.sort(function (a, b) { return b.at - a.at; });
    return entries;
  }

  root.vaHomeMath = {
    ledFraction: ledFraction,
    trendDomain: trendDomain,
    suggestedFocus: suggestedFocus,
    deltaDirection: deltaDirection,
    filterRecentPoints: filterRecentPoints,
    mergedActivity: mergedActivity,
  };
})(typeof window !== "undefined" ? window : globalThis);
