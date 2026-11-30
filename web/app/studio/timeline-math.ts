import type { TimelineData } from '../application/generated';
import type { AnalysisReport } from '../application/contracts';
export type Series = TimelineData['pitch_contour'];
export type Grid = { step: number; values: Array<number | null> };
export type ReferenceRange = NonNullable<AnalysisReport['ranges']>[string];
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
  const n = series.length;
  const out = new Array<Series[number]>(n);
  const half = windowSeconds / 2;
  let lo = 0;
  let hi = 0; // window is series[lo..hi)
  for (let i = 0; i < n; i++) {
    const t = series[i][0];
    const v = series[i][1];
    if (v == null) {
      out[i] = [t, null];
      continue;
    }
    while (lo < n && series[lo][0] < t - half) lo++;
    if (hi < lo) hi = lo;
    while (hi < n && series[hi][0] <= t + half) hi++;
    const vals = [];
    for (let k = lo; k < hi; k++) {
      const vv = series[k][1];
      if (vv != null) vals.push(vv);
    }
    if (!vals.length) {
      // Defensive only: the window always contains the current non-null
      // point, so this branch is unreachable with a sorted series.
      out[i] = [t, v];
      continue;
    }
    vals.sort(function (a, b) {
      return a - b;
    });
    out[i] = [t, vals[Math.floor(vals.length / 2)]];
  }
  return out;
}

// Bridge unvoiced gaps shorter than maxGapSeconds by linear interpolation so
// a phrase reads as one stroke; longer gaps (real pauses) stay null and
// still break the contour. Leading/trailing null runs have no anchor on one
// side and are left untouched.
export function bridgeGaps(series: Series | null, maxGapSeconds: number): Series {
  const out: Series = (series || []).map(function (p) {
    return [p[0], p[1]];
  });
  let prev = -1; // index of the last non-null point
  for (let i = 0; i < out.length; i++) {
    if (out[i][1] == null) continue;
    if (prev !== -1 && i - prev > 1) {
      const t0 = out[prev][0];
      const t1 = out[i][0];
      if (t1 - t0 <= maxGapSeconds && t1 > t0) {
        const v0 = out[prev][1]!;
        const v1 = out[i][1]!;
        for (let k = prev + 1; k < i; k++) {
          const f = (out[k][0] - t0) / (t1 - t0);
          out[k][1] = v0 + (v1 - v0) * f;
        }
      }
    }
    prev = i;
  }
  return out;
}

// Canonical contour preparation used by every timeline surface. Pitch keeps
// a short median window so intonation remains visible; the noisier F1–F3
// series (the report's resonance_f1_f3.series, one value per stored formant
// row) gets a wider window. Short gaps join into a phrase and longer pauses
// stay broken.
export function smoothContours(data: Partial<TimelineData> | null, resonance: Series | null) {
  return {
    pitch: bridgeGaps(movingMedian(data?.pitch_contour || [], 0.18), 0.25),
    dispersion: bridgeGaps(movingMedian(resonance || [], 0.45), 0.25),
  };
}

// Resample a series onto a fixed absolute-time grid: bucket k covers
// [k*step, (k+1)*step), value = median of the bucket's non-null values,
// null = gap (breaks the stroke). The grid is anchored at t=0 — never at
// the view window — so a panning view translates precomputed points
// instead of re-bucketing them (re-bucketing against a sliding window
// made the contours shimmer: every frame moved every bucket boundary).
export function resampleToGrid(series: Series | null, stepSeconds: number): Grid {
  const s = series || [];
  if (!(stepSeconds > 0)) return { step: stepSeconds, values: [] };
  const lists: number[][] = [];
  let maxIdx = -1;
  for (let i = 0; i < s.length; i++) {
    const v = s[i][1];
    if (v == null) continue;
    const idx = Math.floor(s[i][0] / stepSeconds);
    if (idx < 0) continue;
    if (!lists[idx]) lists[idx] = [];
    lists[idx].push(v);
    if (idx > maxIdx) maxIdx = idx;
  }
  const values = new Array<Grid['values'][number]>(maxIdx + 1).fill(null);
  for (let k = 0; k <= maxIdx; k++) {
    const vals = lists[k];
    if (!vals) continue;
    vals.sort(function (a, b) {
      return a - b;
    });
    values[k] = vals[Math.floor(vals.length / 2)];
  }
  return { step: stepSeconds, values: values };
}

// Round-number ("nice") axis ticks spanning [lo, hi], targeting ~count of
// them: picks a 1/2/5×10^n step, then every multiple of that step inside the
// range. Used for the neutral Hz axis when the gender reference overlay is
// off, so the ticks read as a plain scale (100/150/200/250…) instead of the
// masculine/androgynous/feminine band edges.
export function niceTicks(lo: number | null, hi: number | null, count: number) {
  if (lo == null || hi == null || !(hi > lo) || !(count > 0)) return [];
  const raw = (hi - lo) / count;
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const norm = raw / mag; // 1..10
  const nice = norm < 1.5 ? 1 : norm < 3 ? 2 : norm < 7 ? 5 : 10;
  const step = nice * mag;
  const ticks = [];
  const first = Math.ceil(lo / step) * step;
  // step*1e-9 tolerates float drift so a tick landing exactly on `hi` isn't
  // dropped; round each value to kill the accumulation from repeated adds.
  for (let v = first; v <= hi + step * 1e-9; v += step) {
    ticks.push(Math.round(v * 1e6) / 1e6);
  }
  return ticks;
}

// [min, max] of a series' non-null values; [] when it has none.
export function seriesExtent(series: Series | null): number[] {
  let lo = Infinity,
    hi = -Infinity;
  for (const p of series || []) {
    const v = p[1];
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
export function laneBounds(
  values: number[],
  range: ReferenceRange | null | undefined,
  target: { low?: number | null; high?: number | null } | null | undefined
) {
  const vals = values.slice();
  if (range) {
    (['masculine', 'androgynous', 'feminine'] as const).forEach(function (name) {
      const band = range[name];
      if (band && band.low != null) vals.push(Number(band.low));
      if (band && band.high != null) vals.push(Number(band.high));
    });
  }
  if (target && target.low != null && target.high != null)
    vals.push(Number(target.low), Number(target.high));
  if (!vals.length) return null;
  let lo = Math.min.apply(null, vals);
  let hi = Math.max.apply(null, vals);
  if (!(hi > lo)) {
    lo -= 1;
    hi += 1;
  }
  const pad = (hi - lo) * 0.08;
  return { low: lo - pad, high: hi + pad };
}

// Time-axis tick labels for a view of `span` seconds across `plotWidth` px:
// the smallest interval that keeps labels at least 60 px apart. Sub-second
// intervals label tenths ("0:00.5"), so neighboring labels never repeat.
export function timeTicks(viewStart: number, viewEnd: number, plotWidth: number) {
  const span = viewEnd - viewStart;
  if (!(span > 0) || !(plotWidth > 0)) return [];
  const intervals = [0.5, 1, 2, 5, 10, 30, 60];
  let iv = intervals[intervals.length - 1];
  for (let n = 0; n < intervals.length; n++) {
    if (plotWidth / (span / intervals[n]) >= 60) {
      iv = intervals[n];
      break;
    }
  }
  const ticks = [];
  for (let k = Math.ceil(viewStart / iv); k * iv <= viewEnd; k++) {
    const t = k * iv;
    const m = Math.floor(t / 60);
    const sec = t - m * 60;
    const whole = String(Math.floor(sec)).padStart(2, '0');
    const label = m + ':' + (iv < 1 ? whole + '.' + Math.round((sec % 1) * 10) : whole);
    ticks.push({ time: t, label: label });
  }
  return ticks;
}

// Render-downsampling density shared by the single-session timeline and the
// compare overlay, so their contour resolution cannot silently drift apart.
const PX_PER_BUCKET = 3.5;

export function bucketCount(plotWidth: number) {
  return Math.max(2, Math.floor(Math.max(1, plotWidth || 1) / PX_PER_BUCKET));
}
