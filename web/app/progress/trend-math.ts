import { contextKey } from '../practice/take-context';
import { exerciseName } from '../recordings-format';
import type { Contracts } from '../application/contracts';
import type { SessionSummary } from '../application/generated';
import { mdc95Hz } from '../metric-words';
import { captureMismatches, resonanceScaleMdc95Pct } from '../studio/compare-logic';
import { readingPair } from '../studio/reading-pair';
export type PracticeRecord = Pick<Contracts['PracticeRecord'], 'id' | 'timestamp'> &
  Partial<Contracts['PracticeRecord']>;
export type Range = readonly [number, number];
export interface TrendPoint {
  t: string;
  v: number;
}
export interface PracticeCluster {
  key: string;
  dayKey: string;
  exercise: string | null;
  at: number;
  takes: PracticeRecord[];
  takeCount: number;
  totalSeconds: number;
  medianPitchHz: number | null;
  medianPercentInTarget: number | null;
  bestPercentInTarget: number | null;
}
type ClusterAccumulator = Pick<
  PracticeCluster,
  'key' | 'dayKey' | 'exercise' | 'at' | 'takes' | 'totalSeconds'
> & {
  _pitch: number[];
  _pct: number[];
};

// Validate and chronologically sort the public trajectory payload. Legacy
// servers, sessions without private sidecars, and malformed additive points
// all degrade to an empty/short series instead of breaking the Progress chart.
export function similaritySeries(payload: Contracts['SimilarityTrajectory'] | null | undefined) {
  const points = payload && Array.isArray(payload.points) ? payload.points : [];
  return points
    .filter(function (point) {
      return (
        point &&
        typeof point.similarity === 'number' &&
        isFinite(point.similarity) &&
        point.similarity >= -1 &&
        point.similarity <= 1 &&
        !isNaN(Date.parse(point.timestamp))
      );
    })
    .map(function (point) {
      return {
        t: point.timestamp,
        v: point.similarity,
        sessionId: point.session_id == null ? null : String(point.session_id),
        label: point.label == null ? '' : String(point.label),
      };
    })
    .sort(function (a, b) {
      return Date.parse(a.t) - Date.parse(b.t);
    });
}

// A bounded, non-zero similarity domain. The 0.1 minimum padding keeps tiny
// numeric fluctuations from looking like huge movement while retaining more
// detail than a permanently fixed [-1, 1] speaker-cosine scale.
export function similarityDomain(values: number[]) {
  let lo = Math.min.apply(null, values);
  let hi = Math.max.apply(null, values);
  if (!isFinite(lo) || !isFinite(hi)) return { lo: -1, hi: 1 };
  const pad = Math.max((hi - lo) * 0.15, 0.1);
  // The 0.1 minimum padding plus the [-1, 1] clamps guarantee hi > lo for
  // every cosine-range input (similaritySeries filters the rest out).
  lo = Math.max(-1, lo - pad);
  hi = Math.min(1, hi + pad);
  return { lo: lo, hi: hi };
}

// Trend points ({t: ISO timestamp, v}) from the last `days` days. Points
// with unparseable timestamps are dropped rather than guessed at.
export function filterRecentPoints<T extends TrendPoint>(points: T[], days: number, nowMs: number) {
  const cutoff = nowMs - days * 86400000;
  return (points || []).filter(function (p) {
    const t = Date.parse(p.t);
    return !isNaN(t) && t >= cutoff;
  });
}

// Median of a numeric list (already finite; caller filters). Even-length
// lists average the two middle values. Empty -> null (no fake zero).
export function median(values: number[]) {
  if (!values || !values.length) return null;
  const sorted = values.slice().sort(function (a, b) {
    return a - b;
  });
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

// Local calendar day key ("2026-5-9"), so "one practice session" means one day the same way
// everywhere.
export function dayKeyOf(ms: number) {
  const d = new Date(ms);
  return d.getFullYear() + '-' + d.getMonth() + '-' + d.getDate();
}

// Group practice records into clusters, one "practice session" per (calendar day, exercise,
// take setup): takes under another goal, anchor or scoring are separate observations. Duplicate
// records are absorbed as extra takes. Each cluster exposes takes (newest first), takeCount,
// total seconds, median pitch and best/median % in the target band. Undated records cluster
// under "undated" (at=0). Pure; newest cluster first.
export function clusterPractice(records: PracticeRecord[]): PracticeCluster[] {
  const groups: Record<string, ClusterAccumulator> = Object.create(null) as Record<
    string,
    ClusterAccumulator
  >;
  const order: string[] = [];
  (records || []).forEach(function (rec) {
    if (!rec) return;
    const parsed = Date.parse(rec.timestamp);
    const at = isNaN(parsed) ? 0 : parsed;
    const dayKey = at ? dayKeyOf(at) : 'undated';
    // Takes saved before exercise titles moved to sentence case store the old title.
    const exercise = rec.exercise == null ? null : exerciseName(rec.exercise);
    const key =
      dayKey +
      '|' +
      (exercise == null ? '' : exercise) +
      (rec.context ? '|' + contextKey(rec.context) : '');
    let c = groups[key];
    if (!c) {
      c = groups[key] = {
        key: key,
        dayKey: dayKey,
        exercise: exercise,
        at: at,
        takes: [],
        totalSeconds: 0,
        _pitch: [],
        _pct: [],
      };
      order.push(key);
    }
    c.takes.push(rec);
    if (at > c.at) c.at = at;
    if (rec.duration_seconds && !isNaN(rec.duration_seconds))
      c.totalSeconds += Number(rec.duration_seconds);
    if (rec.median_pitch_hz != null && !isNaN(rec.median_pitch_hz))
      c._pitch.push(Number(rec.median_pitch_hz));
    if (rec.percent_in_target != null && !isNaN(rec.percent_in_target))
      c._pct.push(Number(rec.percent_in_target));
  });
  const clusters: PracticeCluster[] = order.map(function (key) {
    const c = groups[key];
    c.takes.sort(function (a, b) {
      return (Date.parse(b.timestamp) || 0) - (Date.parse(a.timestamp) || 0);
    });
    return {
      key: c.key,
      dayKey: c.dayKey,
      exercise: c.exercise,
      at: c.at,
      takes: c.takes,
      takeCount: c.takes.length,
      totalSeconds: c.totalSeconds,
      medianPitchHz: median(c._pitch),
      medianPercentInTarget: median(c._pct),
      bestPercentInTarget: c._pct.length ? Math.max.apply(null, c._pct) : null,
    };
  });
  clusters.sort(function (a, b) {
    return b.at - a.at;
  });
  return clusters;
}

// Practice trend points for the progress chart's second series: one point
// per cluster (a practice session), plotting the session's median pitch on
// the pitch (f0) channel. Pitch is the only channel with a practice
// equivalent: live resonance comes from a different estimator than the
// analyzed series and is not yet comparable to it or its band, so
// every other field yields no series (the chart shows the analyzed line).
// Clusters without a median pitch are dropped rather than plotted as zero,
// and the points come out oldest -> newest to match the analyzed series.
export function practiceSeries(clusters: PracticeCluster[], field: string) {
  if (field !== 'f0') return [];
  return (clusters || [])
    .filter(function (c) {
      return c.medianPitchHz != null && !isNaN(c.medianPitchHz);
    })
    .map(function (c) {
      return { t: (c.takes[0] && c.takes[0].timestamp) || '', v: c.medianPitchHz!, at: c.at };
    })
    .sort(function (a, b) {
      return a.at - b.at;
    });
}

// The trend's compare link uses the widest compatible pair at least two weeks apart.
const COMPARE_ELIGIBLE_DAYS = 14;
export function compareEligible(
  sessions: Array<Pick<SessionSummary, 'id' | 'timestamp' | 'record_id' | 'audio_info'>>,
  practice: PracticeRecord[] = []
) {
  const compatible = readingPair(practice);
  const points = sessions
    .filter((session) => session?.id != null)
    .map((session) => ({ ...session, at: Date.parse(session.timestamp) }))
    .filter((point) => !Number.isNaN(point.at))
    .sort((a, b) => a.at - b.at);
  let best: { aId: string; bId: string } | null = null;
  let widest = COMPARE_ELIGIBLE_DAYS * 86400000 - 1;
  for (const first of points) {
    for (let i = points.length - 1; i >= 0; i--) {
      const second = points[i];
      const span = second.at - first.at;
      if (span <= widest) break;
      if (
        !compatible(first, second) ||
        captureMismatches(first.audio_info, second.audio_info).length
      )
        continue;
      best = { aId: first.id, bId: second.id };
      widest = span;
      break;
    }
  }
  return best;
}

// Like Compare, use the shorter of the two recordings (usable voiced time for scale).
export function uncertainty(field: string, sessions: SessionSummary[]) {
  if (!sessions.length) return null;
  const latest = sessions.slice(-2);
  const scale = field === 'resonance_scale';
  const duration = Math.min(
    ...latest.map((s) => (scale ? s.resonance_scale_voiced_s : s.duration_seconds) ?? 0)
  );
  let amount: string;
  if (scale) {
    amount = resonanceScaleMdc95Pct(duration).toFixed(1) + '%';
  } else if (field === 'f0' || field === 'formant_dispersion') {
    const hz = mdc95Hz(field === 'f0' ? 'pitch' : 'resonance', duration);
    amount =
      Number(hz.toFixed(1)) + ' Hz' + (field === 'formant_dispersion' ? ' in formant spacing' : '');
  } else return null;
  const variation =
    'Even on the same setup, differences under about ' +
    amount +
    ' can come from measurement variation.';
  if (!duration) return variation + ' This estimate assumes short recordings.';
  const basis = scale ? 'voiced time' : 'recording length';
  return (
    variation +
    ' This estimate uses ' +
    (latest.length === 1
      ? 'this recording’s ' + (scale ? 'voiced time' : 'length')
      : 'the shorter ' + basis + ' of the latest two recordings') +
    '.'
  );
}
