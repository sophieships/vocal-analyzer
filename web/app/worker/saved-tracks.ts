import type { VocalCore } from '../../vocal-core/vocal-core';
import type { Measurement } from '../../vocal-core/abi';
import { saved } from '../application/catalog.json';
import { ApplicationError, type AnalysisSettings } from '../application/contracts';
import type { FormantResult, VowelSegment } from '../application/generated';
import { roundLikePython as round } from '../application/round';

export const empty = new Float64Array();
const optional = (n: number) => (Number.isFinite(n) ? n : null);
type Values = number[] | Float64Array | Float32Array;
const measurements =
  (core: VocalCore) =>
  (name: Measurement, x: Values = empty, y = empty as Float64Array, ...args: number[]) =>
    core.savedMeasure(name, Array.isArray(x) ? new Float64Array(x) : x, y, new Float64Array(args));
type Measure = ReturnType<typeof measurements>;

// Same 10 ms grid as BurgTrack. Missing poles never interpolate across a gap.
export function sample(rows: Float64Array, time: number, k: number) {
  const pos = (time - rows[0]) * 100,
    i = round(pos, 0),
    delta = pos - i;
  const value = rows[11 * i + k] || NaN;
  const j = i + (delta > 0 ? 1 : -1);
  if (Math.abs(delta) <= 1e-9 || j < 0 || 11 * j >= rows.length) return value;
  return value + Math.abs(delta) * ((rows[11 * j + k] || NaN) - value);
}

function vowels(m: Measure, intervals: Float64Array, rows: Float64Array, ceiling: number) {
  const centers = saved.vowels.flatMap((v) => [v.f1_center, v.f2_center]);
  const candidates: number[][] = [];
  for (let i = 0; i < intervals.length; i += 2) {
    const a = intervals[i],
      b = intervals[i + 1],
      step = a + 0.005 - a;
    const count = Math.ceil((b - a) / 0.005);
    const poles = new Float64Array(count * 3);
    for (let j = 0; j < count; j++)
      for (let k = 1; k <= 3; k++) poles[j * 3 + k - 1] = sample(rows, a + j * step, k);
    const stable = m('stable', poles, empty, ceiling);
    if (stable.length)
      candidates.push([
        round(a, 4),
        round(b, 4),
        round(b - a, 4),
        ...stable,
        m('classify', centers, empty, stable[0], stable[1])[0],
      ]);
  }
  if (!candidates.length) return;
  const merged = m('merge', candidates.sort((a, b) => a[0] - b[0]).flat());
  const vowel_segments: VowelSegment[] = [];
  for (let i = 0; i < merged.length; i += 8) {
    const [start_time, end_time, duration, f1, f2, f3, stability_score, key] = merged.subarray(i);
    vowel_segments.push({
      start_time,
      end_time,
      duration,
      f1,
      f2,
      f3: optional(f3),
      stability_score,
      vowel_class: saved.vowels[key].name as VowelSegment['vowel_class'],
    });
  }
  const aggregate = (group: VowelSegment[]) =>
    m(
      'aggregate',
      group.flatMap((s) => [s.f1, s.f2, s.f3 ?? NaN, s.stability_score, s.duration])
    );
  const v = aggregate(vowel_segments);
  const vowel_summaries = [...new Set(vowel_segments.map((s) => s.vowel_class))]
    .sort()
    .map((vowel_class) => {
      const group = vowel_segments.filter((s) => s.vowel_class === vowel_class);
      const a = aggregate(group);
      return {
        vowel_class,
        count: group.length,
        f1_median: a[3],
        f2_median: a[6],
        f3_median: optional(a[9]),
        f1_std: a[4],
        f2_std: a[7],
      };
    });
  return {
    aggregate: { f1_median: v[2], f2_median: v[5], f3_median: optional(v[8]) },
    formant_ceiling_hz: ceiling,
    vowel_segments,
    vowel_summaries,
    evidence: {
      segment_count: vowel_segments.length,
      vowel_class_count: vowel_summaries.length,
      language_model: 'english_heuristic' as const,
      mean_stability: v[1],
    },
  };
}

function fit(core: VocalCore, batch: Batch, times: Float64Array, median: number) {
  const { x, rate, s, progress } = batch;
  const m = measurements(core);
  const scores: number[] = [];
  let decision: Float64Array = empty;
  if (s.optimize_formant_ceiling && s.max_formant_hz == null && times.length >= 2) {
    while ((decision = m('corridor', scores, empty, 5)).length === 2) {
      const [order, hz] = decision;
      progress('Checking formant ceiling');
      scores.push(order, hz, ...core.scoreCeiling(x, rate, hz, order, times));
    }
  }
  const [
    order = 5,
    ceiling = s.max_formant_hz ?? (median < 150 ? 5000 : median < 180 ? 5250 : 5500),
  ] = decision;
  const track = (n: number) => core.burgFormants(x, rate, round(ceiling, 0), n);
  const rows = track(order);
  const formants: FormantResult = {
    available_modes: [],
    ceiling_search_ran: !!decision.length,
    reduced_order_search_ran: !!decision[7],
    f4_refit_adopted: false,
  };
  if (s.formant_mode !== 'per_vowel') {
    const fourth = decision[8] ? track(4) : rows;
    const values = new Float64Array(times.length * 4);
    times.forEach((t, i) => {
      for (let k = 1; k <= 4; k++) values[4 * i + k - 1] = sample(k === 4 ? fourth : rows, t, k);
    });
    const medians = m('medians', values, empty, ceiling)
      .slice(0, 4)
      .map((v) => round(v, 1));
    const [a, b, c, d] = medians;
    const [dispersion] = m('dispersion', medians);
    const [hz, cm] = dispersion > 0 ? m('vtl', empty, empty, dispersion, 25) : empty;
    const whole = {
      f1_median: a || 0,
      f2_median: b || 0,
      f3_median: c || 0,
      ...(d && { f4_median: d }),
      num_voiced_frames: times.length,
      formant_ceiling_hz: ceiling,
      ...(hz && { formant_dispersion_hz: hz, vtl_cm: cm }),
    };
    Object.assign(formants, whole, { whole_recording: whole, f4_refit_adopted: !!decision[8] });
    formants.available_modes?.push('whole_recording');
  }
  if (s.formant_mode !== 'whole') {
    const { valuesDb, firstTimeS, stepS } = core.intensity(x, rate);
    const intervals = m(
      'nuclei',
      valuesDb,
      times,
      firstTimeS,
      stepS,
      x.length / rate,
      times.length > 1 ? 0.005000000001 : 1e-12
    );
    const per = vowels(m, intervals, rows, ceiling);
    if (per) {
      formants.per_vowel = per;
      formants.available_modes?.push('per_vowel');
      if (!formants.whole_recording)
        Object.assign(formants, per.aggregate, { formant_ceiling_hz: ceiling });
    }
  }
  return { rows, formants };
}

export interface Batch {
  x: Float64Array;
  rate: number;
  source: Float32Array;
  sourceRate: number;
  s: AnalysisSettings;
  progress: (msg: string) => void;
}
export function tracks(core: VocalCore, batch: Batch) {
  const { x, rate, source, sourceRate, s } = batch;
  const m = measurements(core);
  const decode = (lo: number, hi: number) =>
    core.pitchTrack(x, rate, lo, hi, 0.01, Math.max(0.05, (Math.ceil((2 * rate) / lo) + 4) / rate));
  let floor = s.pitch_floor ?? 75,
    ceiling = s.pitch_ceiling ?? 600;
  if (s.adaptive_pitch && floor === 75 && ceiling === 600) {
    const f = decode(60, 700).filter((v, i) => i % 2 === 1 && v > 0);
    if (f.length >= 4) {
      const [low, high] = m('quartiles', f);
      floor = round(Math.max(60, 0.75 * low), 1);
      ceiling = round(Math.min(700, 1.5 * high), 1);
    }
  }
  const frames = decode(floor, ceiling);
  const times = frames.filter((_, i) => i % 2 === 0),
    f0 = frames.filter((_, i) => i % 2 === 1);
  const summary = m('pitch_summary', f0, times);
  const voiced = summary.subarray(14).filter((_, i) => i % 3 === 1);
  if (!voiced.length)
    throw new ApplicationError(
      'INVALID_AUDIO',
      'Recording contains no voiced audio and cannot be analyzed reliably.'
    );
  const pitch = {
    effective_floor_hz: floor,
    effective_ceiling_hz: ceiling,
    mean: summary[0],
    median: summary[1],
    min: summary[2],
    max: summary[3],
    std_dev: summary[4],
    range: summary[5],
    percentage_voiced: summary[6],
    std_dev_semitones: optional(summary[7]),
    p5_hz: summary[8],
    p25_hz: summary[9],
    p75_hz: summary[10],
    p95_hz: summary[11],
    iqr_hz: summary[12],
    pitch_dynamism_quotient: summary[13],
  };
  const [snr, noise, level] = m('levels', x, voiced, rate);
  let lo = Infinity,
    hi = -Infinity;
  for (const v of source) {
    lo = Math.min(lo, v);
    hi = Math.max(hi, v);
  }
  const step = 1 << 18;
  let state: Float64Array = new Float64Array(4);
  for (let i = 0; i < source.length; i += step)
    state = m('clipping', source.subarray(i, i + step), state, sourceRate, lo, hi);
  const clipping = round(state[0] / source.length, 6);
  const { rows, formants } =
    rate >= 16000
      ? fit(core, batch, voiced, pitch.median)
      : { rows: empty, formants: { available_modes: [] } as FormantResult };
  return {
    pitch,
    formants,
    clipping,
    snr: optional(snr),
    noise: optional(noise),
    level: optional(level),
    times,
    f0,
    rows,
  };
}
export type Tracks = ReturnType<typeof tracks>;
