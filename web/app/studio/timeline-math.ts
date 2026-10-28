import type { TimelineData } from '../application/generated';
import type { AnalysisReport } from '../application/contracts';
export type Series = TimelineData['pitch_contour'];
export type Grid = { step: number; values: Array<number | null> };
export type Envelope = { step: number; mins: number[]; maxs: number[]; peak: number };
export type ReferenceRange = NonNullable<AnalysisReport["ranges"]>[string];
export const dispersionEstimator = 'timeline_burg_f1_f3_v1';
/*
 * Pure time-series math for the Studio timeline — extracted so the smoothing
 * behavior (the difference between legible contours and per-frame spike noise)
 * is unit-testable without a canvas.
 *
 * Series shape everywhere: a time-sorted array of [seconds, value|null] pairs.
 * Null marks an unvoiced/unmeasured frame; both functions preserve the time
 * grid and only rewrite values.
 */

// Moving median over a centered time window (NOT a fixed point count — frame
// hops vary between recordings). Null points stay null: smoothing must not
// invent voicing where the tracker found none; bridgeGaps handles short
// unvoiced gaps explicitly. Two-pointer window keeps a 5-minute file cheap.
export function movingMedian(series: Series | null, windowSeconds: number): Series {
  series = series || [];
  var n = series.length;
  var out: Series = new Array(n);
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
export function bridgeGaps(series: Series | null, maxGapSeconds: number): Series {
  var out: Series = (series || []).map(function (p) { return [p[0], p[1]]; });
  var prev = -1; // index of the last non-null point
  for (var i = 0; i < out.length; i++) {
    if (out[i][1] == null) continue;
    if (prev !== -1 && i - prev > 1) {
      var t0 = out[prev][0];
      var t1 = out[i][0];
      if (t1 - t0 <= maxGapSeconds && t1 > t0) {
        var v0 = out[prev][1]!;
        var v1 = out[i][1]!;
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

// timeline_burg_f1_f3_v1: descriptive F1–F3 spacing, distinct from
// whole-recording F1–F4 OLS. Three ordered formants are mandatory.
// Per-frame resonance contour derived from the formant tracks. Keep this in
// the shared math module so the single-session timeline and A/B overlay use
// the same definition instead of growing subtly different client formulas.
export function formantDispersion(tracks: TimelineData["formant_tracks"] | null): Series {
  var out: Series = [];
  var rows = tracks || [];
  for (var i = 0; i < rows.length; i++) {
    var row = rows[i];
    var time = row[0], f1 = row[1], f2 = row[2], f3 = row[3];
    var value = null;
    if (f1 != null && f2 != null && f3 != null && Number.isFinite(f1) && Number.isFinite(f2) && Number.isFinite(f3)
        && 0 < f1 && f1 < f2 && f2 < f3) value = (f3 - f1) / 2;
    out.push([time, value]);
  }
  return out;
}

// Canonical contour preparation used by every timeline surface. Pitch keeps
// a short median window so intonation remains visible; the noisier derived
// dispersion contour gets a wider window. Short gaps join into a phrase and
// longer pauses stay broken.
export function smoothContours(data: Partial<TimelineData> | null) {
  var d = data || {};
  return {
    pitch: bridgeGaps(movingMedian(d.pitch_contour || [], 0.18), 0.25),
    dispersion: bridgeGaps(movingMedian(formantDispersion(d.formant_tracks || []), 0.45), 0.25),
  };
}

// Resample a series onto a fixed absolute-time grid: bucket k covers
// [k*step, (k+1)*step), value = median of the bucket's non-null values,
// null = gap (breaks the stroke). The grid is anchored at t=0 — never at
// the view window — so a panning view translates precomputed points
// instead of re-bucketing them (re-bucketing against a sliding window
// made the contours shimmer: every frame moved every bucket boundary).
export function resampleToGrid(series: Series | null, stepSeconds: number): Grid {
  var s = series || [];
  if (!(stepSeconds > 0)) return { step: stepSeconds, values: [] };
  var lists: number[][] = [];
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
export function peakEnvelope(samples: number[] | Float32Array | null, sampleRate: number, stepSeconds: number): Envelope {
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

// Round-number ("nice") axis ticks spanning [lo, hi], targeting ~count of
// them: picks a 1/2/5×10^n step, then every multiple of that step inside the
// range. Used for the neutral Hz axis when the gender reference overlay is
// off, so the ticks read as a plain scale (100/150/200/250…) instead of the
// masculine/androgynous/feminine band edges.
export function niceTicks(lo: number | null, hi: number | null, count: number) {
  if (lo == null || hi == null || !(hi > lo) || !(count > 0)) return [];
  var raw = (hi - lo) / count;
  var mag = Math.pow(10, Math.floor(Math.log10(raw)));
  var norm = raw / mag; // 1..10
  var nice = norm < 1.5 ? 1 : norm < 3 ? 2 : norm < 7 ? 5 : 10;
  var step = nice * mag;
  var ticks = [];
  var first = Math.ceil(lo / step) * step;
  // step*1e-9 tolerates float drift so a tick landing exactly on `hi` isn't
  // dropped; round each value to kill the accumulation from repeated adds.
  for (var v = first; v <= hi + step * 1e-9; v += step) {
    ticks.push(Math.round(v * 1e6) / 1e6);
  }
  return ticks;
}

// The axis tick plan for one lane. With the gender reference overlay ON, ticks
// are the reference band edges (masc.low / andro.low / fem.low / fem.high) and
// `labelOrder` is priority-ordered so a band edge wins a label collision (e.g.
// 165 beats a crowding 155). With it OFF, both are neutral round numbers
// (niceTicks) so the Hz axis never leaks the gender bands. `lo`/`hi` are the
// lane's padded value range.
export function axisTicks(range: ReferenceRange | null | undefined, lo: number, hi: number, codingOn: boolean) {
  if (codingOn && range && range.masculine && range.androgynous && range.feminine) {
    return {
      ticks: [range.masculine.low, range.androgynous.low, range.feminine.low, range.feminine.high],
      labelOrder: [range.feminine.low, range.feminine.high, range.masculine.low, range.androgynous.low],
    };
  }
  var t = niceTicks(lo, hi, 4);
  return { ticks: t, labelOrder: t.slice() };
}

// [min, max] of a series' non-null values; [] when it has none.
export function seriesExtent(series: Series | null): number[] {
  var lo = Infinity, hi = -Infinity;
  for (var p of series || []) {
    var v = p[1];
    if (v == null || !Number.isFinite(v)) continue;
    if (v < lo) lo = v;
    if (v > hi) hi = v;
  }
  return hi >= lo ? [lo, hi] : [];
}

// The value range a contour lane plots: the contour values, the reference
// band edges and the target band, padded 8% each side. Including the contour
// keeps a voice outside the reference bands on its own lane instead of drawing
// over the next one. Null when there is nothing to scale.
export function laneBounds(values: number[], range: ReferenceRange | null | undefined, target: { low?: number | null; high?: number | null } | null | undefined) {
  var vals = values.slice();
  if (range) {
    (["masculine", "androgynous", "feminine"] as const).forEach(function (name) {
      var band = range[name];
      if (band && band.low != null) vals.push(Number(band.low));
      if (band && band.high != null) vals.push(Number(band.high));
    });
  }
  if (target && target.low != null && target.high != null) vals.push(Number(target.low), Number(target.high));
  if (!vals.length) return null;
  var lo = Math.min.apply(null, vals);
  var hi = Math.max.apply(null, vals);
  if (!(hi > lo)) { lo -= 1; hi += 1; }
  var pad = (hi - lo) * 0.08;
  return { low: lo - pad, high: hi + pad };
}

// Time-axis tick labels for a view of `span` seconds across `plotWidth` px:
// the smallest interval that keeps labels at least 60 px apart. Sub-second
// intervals label tenths ("0:00.5"), so neighbouring labels never repeat.
export function timeTicks(viewStart: number, viewEnd: number, plotWidth: number) {
  var span = viewEnd - viewStart;
  if (!(span > 0) || !(plotWidth > 0)) return [];
  var intervals = [0.5, 1, 2, 5, 10, 30, 60];
  var iv = intervals[intervals.length - 1];
  for (var n = 0; n < intervals.length; n++) {
    if (plotWidth / (span / intervals[n]) >= 60) { iv = intervals[n]; break; }
  }
  var ticks = [];
  for (var k = Math.ceil(viewStart / iv); k * iv <= viewEnd; k++) {
    var t = k * iv;
    var m = Math.floor(t / 60);
    var sec = t - m * 60;
    var whole = String(Math.floor(sec)).padStart(2, "0");
    var label = m + ":" + (iv < 1 ? whole + "." + Math.round((sec % 1) * 10) : whole);
    ticks.push({ time: t, label: label });
  }
  return ticks;
}

// Render-downsampling density shared by the single-session timeline and the
// compare overlay, so their contour resolution cannot silently drift apart.
var PX_PER_BUCKET = 3.5;

export function bucketCount(plotWidth: number) {
  return Math.max(2, Math.floor(Math.max(1, plotWidth || 1) / PX_PER_BUCKET));
}

// Pure axis-label layout: place tick labels in priority order (first wins),
// hiding any later label whose y-position lands within `minGap` px of an
// already-placed one. Stops the 9px Hz labels stacking on top of each other
// when band boundaries sit close together (UX review V1).
export function layoutAxisLabels(values: number[], scaleY: (value: number) => number, minGap: number) {
  var placedYs: number[] = [];
  return (values || []).map(function (v) {
    var y = scaleY(v);
    var collides = placedYs.some(function (py) { return Math.abs(py - y) < minGap; });
    if (!collides) placedYs.push(y);
    return { value: v, y: y, show: !collides };
  });
}
