/*
 * Pure time-series math for the Studio timeline — extracted so the smoothing
 * behavior (the difference between legible contours and per-frame spike noise)
 * is unit-testable without a canvas. Attaches to window in the browser /
 * globalThis under Node (like studio-logic.js).
 *
 * Series shape everywhere: a time-sorted array of [seconds, value|null] pairs.
 * Null marks an unvoiced/unmeasured frame; both functions preserve the time
 * grid and only rewrite values.
 */
(function (root) {
  "use strict";

  // Moving median over a centered time window (NOT a fixed point count — frame
  // hops vary between recordings). Null points stay null: smoothing must not
  // invent voicing where the tracker found none; bridgeGaps handles short
  // unvoiced gaps explicitly. Two-pointer window keeps a 5-minute file cheap.
  function movingMedian(series, windowSeconds) {
    var n = (series || []).length;
    var out = new Array(n);
    var half = windowSeconds / 2;
    var lo = 0;
    var hi = 0; // window is series[lo..hi)
    for (var i = 0; i < n; i++) {
      var t = series[i][0];
      var v = series[i][1];
      if (v == null) {
        out[i] = [t, null];
        continue;
      }
      while (lo < n && series[lo][0] < t - half) lo++;
      if (hi < lo) hi = lo;
      while (hi < n && series[hi][0] <= t + half) hi++;
      var vals = [];
      for (var k = lo; k < hi; k++) {
        var vv = series[k][1];
        if (vv != null) vals.push(vv);
      }
      if (!vals.length) {
        // Defensive only: the window always contains the current non-null
        // point, so this branch is unreachable with a sorted series.
        out[i] = [t, v];
        continue;
      }
      vals.sort(function (a, b) { return a - b; });
      out[i] = [t, vals[Math.floor(vals.length / 2)]];
    }
    return out;
  }

  // Bridge unvoiced gaps shorter than maxGapSeconds by linear interpolation so
  // a phrase reads as one stroke; longer gaps (real pauses) stay null and
  // still break the contour. Leading/trailing null runs have no anchor on one
  // side and are left untouched.
  function bridgeGaps(series, maxGapSeconds) {
    var out = (series || []).map(function (p) { return [p[0], p[1]]; });
    var prev = -1; // index of the last non-null point
    for (var i = 0; i < out.length; i++) {
      if (out[i][1] == null) continue;
      if (prev !== -1 && i - prev > 1) {
        var t0 = out[prev][0];
        var t1 = out[i][0];
        if (t1 - t0 <= maxGapSeconds && t1 > t0) {
          var v0 = out[prev][1];
          var v1 = out[i][1];
          for (var k = prev + 1; k < i; k++) {
            var f = (out[k][0] - t0) / (t1 - t0);
            out[k][1] = v0 + (v1 - v0) * f;
          }
        }
      }
      prev = i;
    }
    return out;
  }

  root.vaTimelineMath = {
    movingMedian: movingMedian,
    bridgeGaps: bridgeGaps,
  };
})(typeof window !== "undefined" ? window : globalThis);
