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

  // Resample a series onto a fixed absolute-time grid: bucket k covers
  // [k*step, (k+1)*step), value = median of the bucket's non-null values,
  // null = gap (breaks the stroke). The grid is anchored at t=0 — never at
  // the view window — so a panning view translates precomputed points
  // instead of re-bucketing them (re-bucketing against a sliding window
  // made the contours shimmer: every frame moved every bucket boundary).
  function resampleToGrid(series, stepSeconds) {
    var s = series || [];
    if (!(stepSeconds > 0)) return { step: stepSeconds, values: [] };
    var lists = [];
    var maxIdx = -1;
    for (var i = 0; i < s.length; i++) {
      var v = s[i][1];
      if (v == null) continue;
      var idx = Math.floor(s[i][0] / stepSeconds);
      if (idx < 0) continue;
      if (!lists[idx]) lists[idx] = [];
      lists[idx].push(v);
      if (idx > maxIdx) maxIdx = idx;
    }
    var values = new Array(maxIdx + 1).fill(null);
    for (var k = 0; k <= maxIdx; k++) {
      var vals = lists[k];
      if (!vals) continue;
      vals.sort(function (a, b) { return a - b; });
      values[k] = vals[Math.floor(vals.length / 2)];
    }
    return { step: stepSeconds, values: values };
  }

  // Min/max amplitude envelope of raw waveform samples on the same fixed
  // absolute-time grid (bucket k covers [k*step, (k+1)*step)). Plotting one
  // decimated sample per pixel column aliased badly while panning — the
  // decimation phase shifted every frame, so the waveform "boiled". The
  // envelope brackets every sample in the bucket, is stable under panning,
  // and is the honest amplitude picture. `peak` is the largest |sample|,
  // for normalizing the draw height.
  function peakEnvelope(samples, sampleRate, stepSeconds) {
    var s = samples || [];
    if (!s.length || !(sampleRate > 0) || !(stepSeconds > 0)) {
      return { step: stepSeconds, mins: [], maxs: [], peak: 0 };
    }
    var perBucket = sampleRate * stepSeconds;
    var count = Math.ceil(s.length / perBucket);
    var mins = new Array(count);
    var maxs = new Array(count);
    var peak = 0;
    for (var k = 0; k < count; k++) {
      var a = Math.floor(k * perBucket);
      var b = Math.min(s.length, Math.floor((k + 1) * perBucket));
      if (b <= a) b = a + 1;
      var mn = s[a];
      var mx = s[a];
      for (var i = a + 1; i < b; i++) {
        if (s[i] < mn) mn = s[i];
        if (s[i] > mx) mx = s[i];
      }
      mins[k] = mn;
      maxs[k] = mx;
      var abs = Math.max(Math.abs(mn), Math.abs(mx));
      if (abs > peak) peak = abs;
    }
    return { step: stepSeconds, mins: mins, maxs: maxs, peak: peak };
  }

  root.vaTimelineMath = {
    movingMedian: movingMedian,
    bridgeGaps: bridgeGaps,
    resampleToGrid: resampleToGrid,
    peakEnvelope: peakEnvelope,
  };
})(typeof window !== "undefined" ? window : globalThis);
