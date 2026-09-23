import { linkedSessionId } from './home-logic';
import type { Contracts } from './application/contracts';
import type { SessionSummary } from './application/generated';
export type PracticeRecord = Pick<Contracts['PracticeRecord'], 'id' | 'timestamp'> & Partial<Contracts['PracticeRecord']>;
export type Range = readonly [number, number];
export interface TrendPoint { t: string; v: number }
export type ActivityEntry =
  | { kind: 'session'; at: number; item: SessionSummary; sessionId: string }
  | { kind: 'practice'; at: number; item: PracticeRecord; sessionId: string | null; pendingSessionId: string | null };
export interface PracticeCluster {
  key: string; dayKey: string; exercise: string | null; at: number;
  takes: PracticeRecord[]; takeCount: number; totalSeconds: number;
  medianPitchHz: number | null; medianDispersionHz: number | null;
  medianPercentInTarget: number | null; bestPercentInTarget: number | null;
  deltaPercentInTarget: number | null;
}
type ClusterAccumulator = Pick<PracticeCluster, 'key' | 'dayKey' | 'exercise' | 'at' | 'takes' | 'totalSeconds'> & {
  _pitch: number[]; _disp: number[]; _pct: number[];
};

// Fraction [0,1] of a value within [min,max]; 0 for missing/NaN/empty range.
export function ledFraction(value: number | null | undefined, min: number, max: number) {
  if (value == null || isNaN(value) || max === min) return 0;
  return Math.max(0, Math.min(1, (value - min) / (max - min)));
}

// Padded {lo, hi} domain for the trend chart. Expands to include the target
// band, and guards the all-equal-values case (where hi-lo === 0) so the
// y-scale never divides by zero and emits NaN/Infinity coordinates.
export function trendDomain(values: number[], band: Range | null | undefined) {
  var lo = Math.min.apply(null, values);
  var hi = Math.max.apply(null, values);
  if (band) {
    lo = Math.min(lo, band[0]);
    hi = Math.max(hi, band[1]);
  }
  var pad = (hi - lo) * 0.15 || 10;
  return { lo: lo - pad, hi: hi + pad };
}

// Validate and chronologically sort the public trajectory payload. Legacy
// servers, sessions without private sidecars, and malformed additive points
// all degrade to an empty/short series instead of breaking the Home chart.
export function similaritySeries(payload: Contracts["SimilarityTrajectory"] | null | undefined) {
  var points = payload && Array.isArray(payload.points) ? payload.points : [];
  return points
    .filter(function (point) {
      return point
        && typeof point.similarity === "number"
        && isFinite(point.similarity)
        && point.similarity >= -1
        && point.similarity <= 1
        && !isNaN(Date.parse(point.timestamp));
    })
    .map(function (point) {
      return {
        t: point.timestamp,
        v: point.similarity,
        sessionId: point.session_id == null ? null : String(point.session_id),
        label: point.label == null ? "" : String(point.label),
      };
    })
    .sort(function (a, b) { return Date.parse(a.t) - Date.parse(b.t); });
}

// A bounded, non-zero similarity domain. The 0.1 minimum padding keeps tiny
// numeric fluctuations from looking like huge movement while retaining more
// detail than a permanently fixed [-1, 1] speaker-cosine scale.
export function similarityDomain(values: number[]) {
  var lo = Math.min.apply(null, values);
  var hi = Math.max.apply(null, values);
  if (!isFinite(lo) || !isFinite(hi)) return { lo: -1, hi: 1 };
  var pad = Math.max((hi - lo) * 0.15, 0.1);
  // The 0.1 minimum padding plus the [-1, 1] clamps guarantee hi > lo for
  // every cosine-range input (similaritySeries filters the rest out).
  lo = Math.max(-1, lo - pad);
  hi = Math.min(1, hi + pad);
  return { lo: lo, hi: hi };
}

// Remove a server-confirmed deleted session from the cached trajectory. If
// it owned the earliest-session anchor, clear the whole payload until the
// authoritative refresh chooses a new reference; never relabel an existing
// score against a different baseline locally.
export function pruneSimilarityTrajectory(payload: Contracts["SimilarityTrajectory"] | null, sessionId: string | null | undefined) {
  if (!payload || sessionId == null) return payload;
  var reference = payload.reference;
  if (reference && reference.kind === "earliest_session" && reference.id === sessionId) {
    return null;
  }
  if (!Array.isArray(payload.points)) return payload;
  var kept = payload.points.filter(function (point) {
    return point && point.session_id !== sessionId;
  });
  return Object.assign({}, payload, { points: kept });
}

// Suggested-focus state + message from the latest pitch vs the target band.
export function suggestedFocus(f0: number | null | undefined, targets: Contracts["Targets"]["targets"] | null | undefined) {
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
function bandDistance(value: number, band: Range) {
  if (value < band[0]) return band[0] - value;
  if (value > band[1]) return value - band[1];
  return 0;
}

// Where a value sits relative to a [low, high] band ->
// {state: 'below'|'in'|'above', delta} or null when either side is missing.
// The hero subline renders from this so the below/above arithmetic is
// testable without a DOM.
export function bandRelation(value: number | null | undefined, band: Range | null | undefined) {
  if (value == null || isNaN(value) || !band) return null;
  if (value < band[0]) return { state: "below", delta: band[0] - value };
  if (value > band[1]) return { state: "above", delta: value - band[1] };
  return { state: "in", delta: 0 };
}

// "36m" under an hour, then hours:minutes ("2:40"); zero-ish input floors
// at "0m" rather than faking precision.
export function practicedLabel(seconds: number | null | undefined) {
  if (!seconds || isNaN(seconds) || seconds < 60) return "0m";
  var minutes = Math.round(seconds / 60);
  if (minutes < 60) return minutes + "m";
  return Math.floor(minutes / 60) + ":" + String(minutes % 60).padStart(2, "0");
}

// Goal-direction semantics for a headline delta: "good" when the latest
// take moved toward (or into) the target band, "bad" when it moved away,
// "neutral" when there's no band, no meaningful change, or movement within
// the band. Arrow shape alone can't say this — for a feminization user a
// pitch *drop* below the band is a regression even though ▼ looks calm.
export function deltaDirection(delta: number | null | undefined, latest: number | null | undefined, band: Range | null | undefined) {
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
export function filterRecentPoints<T extends TrendPoint>(points: T[], days: number, nowMs: number) {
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
export function mergedActivity(sessions: SessionSummary[], practiceRecords: PracticeRecord[]): ActivityEntry[] {
  var sessionIds: Record<string, boolean> = {};
  (sessions || []).forEach(function (s) { sessionIds[s.id] = true; });
  var claimed: Record<string, boolean> = {};
  var entries: ActivityEntry[] = [];
  const resolveLinked = linkedSessionId;
  (practiceRecords || []).forEach(function (rec) {
    var linked = resolveLinked(rec.session_id, sessionIds);
    if (linked) claimed[linked] = true;
    entries.push({
      kind: "practice",
      at: Date.parse(rec.timestamp) || 0,
      item: rec,
      sessionId: linked,
      // A session_id that is not (yet) a done session: an analysis still
      // running, or a dangling reference (deleted/failed job). The caller
      // resolves which by probing the job — this merge only knows the id
      // is unresolved.
      pendingSessionId: rec.session_id && !linked ? rec.session_id : null,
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

// "This month" stats from the same deduped activity stream the recordings
// list renders (a practice take with a linked session counts once):
//   sessions  — activity entries in the current calendar month
//   streakDays — consecutive days with any activity ending today (a day of
//                grace: an unbroken run through yesterday still counts —
//                the streak shouldn't read 0 before today's practice)
//   practicedSeconds — practice duration recorded this month
//   practicedDays — sorted list of the day-of-month numbers (each in
//                   1..daysInMonth) that had a practice take this month, for
//                   the consistency dot row (neutral "N days this month",
//                   never a broken-streak framing)
//   daysInMonth — length of the current calendar month (for the dot row grid)
export function monthStats(sessions: SessionSummary[], practiceRecords: PracticeRecord[], nowMs: number) {
  var now = new Date(nowMs);
  var entries = mergedActivity(sessions, practiceRecords);
  var activityDays: Record<string, boolean> = {};
  var monthCount = 0;
  var practicedSeconds = 0;
  var practicedDayNums: Record<number, boolean> = {};
  function dayKey(d: Date) { return d.getFullYear() + "-" + d.getMonth() + "-" + d.getDate(); }
  entries.forEach(function (entry) {
    if (!entry.at) return; // unparseable timestamps don't fake activity
    var d = new Date(entry.at);
    activityDays[dayKey(d)] = true;
    var inMonth = d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth();
    if (!inMonth) return;
    monthCount += 1;
    if (entry.kind === "practice") {
      practicedDayNums[d.getDate()] = true;
      if (entry.item && entry.item.duration_seconds) practicedSeconds += entry.item.duration_seconds;
    }
  });
  var streak = 0;
  var cursor = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  if (!activityDays[dayKey(cursor)]) cursor.setDate(cursor.getDate() - 1);
  while (activityDays[dayKey(cursor)]) {
    streak += 1;
    cursor.setDate(cursor.getDate() - 1); // calendar step (DST-safe)
  }
  var practicedDays = Object.keys(practicedDayNums)
    .map(Number)
    .sort(function (a, b) { return a - b; });
  var daysInMonth = new Date(now.getFullYear(), now.getMonth() + 1, 0).getDate();
  return {
    sessions: monthCount,
    streakDays: streak,
    practicedSeconds: practicedSeconds,
    practicedDays: practicedDays,
    daysInMonth: daysInMonth,
  };
}

// Median of a numeric list (already finite; caller filters). Even-length
// lists average the two middle values. Empty -> null (no fake zero).
export function median(values: number[]) {
  if (!values || !values.length) return null;
  var sorted = values.slice().sort(function (a, b) { return a - b; });
  var mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

// Local calendar day key ("2026-5-9") — the same shape monthStats uses, so
// "one practice session" means one day the same way everywhere.
function dayKeyOf(ms: number) {
  var d = new Date(ms);
  return d.getFullYear() + "-" + d.getMonth() + "-" + d.getDate();
}

// Group practice records into per-day, per-exercise clusters — one "practice
// session" per (calendar day, exercise). This is what makes the Home activity
// wall legible: dozens of near-identical rows (and the duplicate records seen
// in the wild) collapse into one row per session with a take count. Duplicates
// are absorbed as extra takes rather than deduped away (dedup is a separate,
// riskier change) — clustering makes them cosmetic.
//
// Each cluster exposes: takes (raw records, newest-first), takeCount, total
// practiced seconds, median pitch/dispersion, best/median % in target, and the
// delta in median % in target vs the previous (older) cluster of the SAME
// exercise (null when there's no earlier same-exercise session). Records with
// an unparseable timestamp cluster under an "undated" day and sort to the end
// (at=0). Unknown fields (e.g. a future self_rating) are ignored, so legacy and
// PR-A-shaped records cluster the same way. Pure; newest cluster first.
export function clusterPractice(records: PracticeRecord[]): PracticeCluster[] {
  var groups: Record<string, ClusterAccumulator> = Object.create(null);
  var order: string[] = [];
  (records || []).forEach(function (rec) {
    if (!rec) return;
    var parsed = Date.parse(rec.timestamp);
    var at = isNaN(parsed) ? 0 : parsed;
    var dayKey = at ? dayKeyOf(at) : "undated";
    var exercise = rec.exercise == null ? null : rec.exercise;
    var key = dayKey + "|" + (exercise == null ? "" : exercise);
    var c = groups[key];
    if (!c) {
      c = groups[key] = {
        key: key, dayKey: dayKey, exercise: exercise, at: at,
        takes: [], totalSeconds: 0, _pitch: [], _disp: [], _pct: [],
      };
      order.push(key);
    }
    c.takes.push(rec);
    if (at > c.at) c.at = at;
    if (rec.duration_seconds && !isNaN(rec.duration_seconds)) c.totalSeconds += Number(rec.duration_seconds);
    if (rec.median_pitch_hz != null && !isNaN(rec.median_pitch_hz)) c._pitch.push(Number(rec.median_pitch_hz));
    if (rec.median_dispersion_hz != null && !isNaN(rec.median_dispersion_hz)) c._disp.push(Number(rec.median_dispersion_hz));
    if (rec.percent_in_target != null && !isNaN(rec.percent_in_target)) c._pct.push(Number(rec.percent_in_target));
  });
  var clusters: PracticeCluster[] = order.map(function (key) {
    var c = groups[key];
    c.takes.sort(function (a, b) { return (Date.parse(b.timestamp) || 0) - (Date.parse(a.timestamp) || 0); });
    return {
      key: c.key,
      dayKey: c.dayKey,
      exercise: c.exercise,
      at: c.at,
      takes: c.takes,
      takeCount: c.takes.length,
      totalSeconds: c.totalSeconds,
      medianPitchHz: median(c._pitch),
      medianDispersionHz: median(c._disp),
      medianPercentInTarget: median(c._pct),
      bestPercentInTarget: c._pct.length ? Math.max.apply(null, c._pct) : null,
      deltaPercentInTarget: null,
    };
  });
  // Delta vs the previous same-exercise session: walk each exercise oldest ->
  // newest so a cluster's delta compares it to the session right before it.
  var prevByExercise: Record<string, PracticeCluster> = Object.create(null);
  clusters
    .slice()
    .sort(function (a, b) { return a.at - b.at; })
    .forEach(function (c) {
      var exKey = c.exercise == null ? "" : c.exercise;
      var prev = prevByExercise[exKey];
      if (prev && prev.medianPercentInTarget != null && c.medianPercentInTarget != null) {
        c.deltaPercentInTarget = c.medianPercentInTarget - prev.medianPercentInTarget;
      }
      prevByExercise[exKey] = c;
    });
  clusters.sort(function (a, b) { return b.at - a.at; });
  return clusters;
}

// Practice trend points for the progress chart's second series: one point
// per cluster (a practice session), plotting the session's median for the
// chosen channel. Only pitch (f0 -> median pitch) and resonance
// (formant_dispersion -> median dispersion) have a practice equivalent; any
// other field yields no series (the chart just shows the analyzed line).
// Clusters without the value are dropped rather than plotted as zero, and
// the points come out oldest -> newest to match the analyzed series.
export function practiceSeries(clusters: PracticeCluster[], field: string) {
  const prop = field === "f0" ? "medianPitchHz"
    : field === "formant_dispersion" ? "medianDispersionHz" : null;
  if (!prop) return [];
  return (clusters || [])
    .filter(function (c) { return c[prop] != null && !isNaN(c[prop]!); })
    .map(function (c) {
      return { t: (c.takes[0] && c.takes[0].timestamp) || "", v: c[prop]!, at: c.at };
    })
    .sort(function (a, b) { return a.at - b.at; });
}

// Honest practice-trend read for the hero subline. Returns a claim ONLY when
// there are at least three practice sessions (clusters) with a median pitch
// AND their medians have moved a meaningful amount TOWARD the target band —
// otherwise null (no trend claim on sparse or noisy data). Uses the most
// recent sessions (clusters come newest-first). The band-distance framing
// means a drop toward the band from above counts as progress just as a climb
// from below does; movement away from the band never produces a claim.
// Deliberately aggregates across exercises — the claim is an overall pitch
// read ("your practice medians"), not a per-drill one.
//   { movedHz, rising, spanDays, count } | null
var TREND_MIN_CLUSTERS = 3;
var TREND_MIN_HZ = 5; // below this, the movement is noise, not a trend
var TREND_WINDOW = 6; // only the most recent sessions inform the claim
export function practiceTrend(clusters: PracticeCluster[], band: Range | null) {
  if (!band) return null;
  var pts = (clusters || []).filter(function (c): c is PracticeCluster & { medianPitchHz: number } {
    return c.medianPitchHz != null && !isNaN(c.medianPitchHz);
  });
  if (pts.length < TREND_MIN_CLUSTERS) return null;
  var window = pts.slice(0, TREND_WINDOW);
  var newest = window[0];
  var oldest = window[window.length - 1];
  var moved = bandDistance(oldest.medianPitchHz, band) - bandDistance(newest.medianPitchHz, band);
  if (moved < TREND_MIN_HZ) return null;
  return {
    movedHz: Math.round(moved),
    rising: newest.medianPitchHz > oldest.medianPitchHz,
    spanDays: Math.round((newest.at - oldest.at) / 86400000),
    count: window.length,
  };
}

// Eligibility for Home's "Hear your progress" entry: A/B compare only earns a
// hero button once there are two analyzed sessions far enough apart that the
// change is likely audible. Returns { aId, bId } — the EARLIEST and LATEST
// analyzed session (so the button opens the widest arc) — when at least two
// sessions exist and span ≥ COMPARE_ELIGIBLE_DAYS; null otherwise (the button
// stays hidden). Sessions with an unparseable timestamp are ignored. Pure.
var COMPARE_ELIGIBLE_DAYS = 14;
export function compareEligible(sessions: SessionSummary[]) {
  var pts = (sessions || [])
    .filter(function (s) { return s && s.id != null; })
    .map(function (s) { return { id: s.id, at: Date.parse(s.timestamp) }; })
    .filter(function (p) { return !isNaN(p.at); });
  if (pts.length < 2) return null;
  pts.sort(function (a, b) { return a.at - b.at; });
  var earliest = pts[0];
  var latest = pts[pts.length - 1];
  if ((latest.at - earliest.at) / 86400000 < COMPARE_ELIGIBLE_DAYS) return null;
  return { aId: earliest.id, bId: latest.id };
}
