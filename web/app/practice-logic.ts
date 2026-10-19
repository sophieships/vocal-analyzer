import type { ToleranceUnit } from "./application/generated";
import { bandStatus } from './band-status';

export type Band = { low: number; high: number; direction?: string };
export type FeedbackState = 'in' | 'near' | 'out';
export interface Point { x: number; y: number }
export interface TargetPoint { time_s?: number; value: number }
export interface Exercise { targets: TargetPoint[]; tolerance: number; tolerance_unit?: ToleranceUnit; scoring_enabled?: boolean }
export interface Score { metric?: string; observed_value?: number | null; within_target?: boolean | null; error?: number | null; timestamp_s?: number; reason?: string | null }
export interface ScoreTally { scored: number; within: number; errorSum?: number; errorCount?: number }
export interface SessionTallies { target: Band | null; inTargetS: number; pitchScoredS: number }
export interface SessionCell { label: string; timeS?: number | null; pct?: number | null }
export interface FeedbackView { phase: 'idle' | 'hold' | 'live'; value: number | null; state: FeedbackState | null; raw: number | null }
export interface RollingView { phase: string; value: number | null; lo: number | null; hi: number | null; count: number; stable: boolean }
export interface Readout { text: string; atMs: number }
var GAUGE_FIELD_IDS = ["f0", "formant_dispersion"];
// The live pitch verdict for a band, through the shared classifier with the
// served pitch near margin (semitones; docs/design/near-margin.md). Practice
// has no band-edge tolerance, so there is no "edge" state; no value is "out".
export function liveState(pitch: number | null, band: Band, marginSt?: number | null): FeedbackState {
  var status = bandStatus("pitch", pitch, band, marginSt);
  return status && (status.state === "in" || status.state === "near") ? status.state : "out";
}
export function gaugeFields(blocks?: { type: string; fields?: string[] }[] | null) {
  var ring = blocks?.find(b => b?.type === "ring");
  var fields = ((ring && ring.fields) || []).filter(function (f) {
    return GAUGE_FIELD_IDS.indexOf(f) !== -1;
  });
  return fields.length ? fields : ["f0"];
}

export function median(values: number[]) {
  if (!values.length) return null;
  var sorted = values.slice().sort(function (a, b) { return a - b; });
  var mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}
export function percentile(values: number[], p: number) {
  if (!values.length) return null;
  var sorted = values.slice().sort(function (a, b) { return a - b; });
  if (sorted.length === 1) return sorted[0];
  var idx = p * (sorted.length - 1);
  var lo = Math.floor(idx);
  var hi = Math.ceil(idx);
  if (lo === hi) return sorted[lo];
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (idx - lo);
}
export function roundStep(value: number | null, step?: number) {
  if (value == null || isNaN(value)) return value;
  var s = step && step > 0 ? step : 1;
  return Math.round(value / s) * s;
}
export function pitchAmbiguous(frame?: { reasons?: string[] } | null) {
  return !!(
    frame &&
    Array.isArray(frame.reasons) &&
    frame.reasons.indexOf("pitch_ambiguous") !== -1
  );
}
export function sessionCells(tallies: SessionTallies): SessionCell[] {
  var banded = tallies.target != null;
  return [
    { label: "time in pitch band", timeS: banded ? tallies.inTargetS : null },
    { label: "pitch in the target band", pct: banded && tallies.pitchScoredS > 0
      ? Math.round((tallies.inTargetS / tallies.pitchScoredS) * 100) : null },
  ];
}
export function summarize(pitchSamples: number[], dispersionSamples: number[], low: number | null, high: number | null) {
  var banded = low != null && high != null;
  var inTarget = 0;
  for (var i = 0; i < pitchSamples.length; i++) {
    if (low != null && high != null && pitchSamples[i] >= low && pitchSamples[i] <= high) inTarget += 1;
  }
  return {
    percentInTarget: !banded
      ? null
      : pitchSamples.length ? (inTarget / pitchSamples.length) * 100 : 0,
    medianPitch: median(pitchSamples),
    medianDispersion: median(dispersionSamples),
    sampleCount: pitchSamples.length,
  };
}

export function createVoicingGate(onsetFrames?: number) {
  var need = onsetFrames != null ? onsetFrames : 2;
  var run = 0;
  return {
    accept: function (voiced: boolean) {
      run = voiced ? run + 1 : 0;
      return run >= need;
    },
    reset: function () { run = 0; },
  };
}

export function createFeedbackDisplay(opts: { holdMs?: number; refreshMs?: number; stateFor?: (value: number | null) => FeedbackState | null } = {}) {
  opts = opts || {};
  var holdMs = opts.holdMs != null ? opts.holdMs : 600;
  var refreshMs = opts.refreshMs != null ? opts.refreshMs : 150;
  var stateFor = opts.stateFor || function () { return null; };
  var lastVoicedMs: number | null = null;
  var lastRefreshMs: number | null = null;
  var shown: number | null = null;
  var shownState: FeedbackState | null = null;
  var pending: number[] = [];

  function update(nowMs: number, value: number | null): FeedbackView {
    if (value != null && !isNaN(value)) {
      lastVoicedMs = nowMs;
      pending.push(value);
      if (shown == null || nowMs - (lastRefreshMs ?? 0) >= refreshMs) {
        shown = median(pending);
        shownState = stateFor(shown);
        pending = [];
        lastRefreshMs = nowMs;
      }
      return { phase: "live", value: shown, state: shownState, raw: value };
    }
    if (shown != null && lastVoicedMs != null && nowMs - lastVoicedMs <= holdMs) {
      return { phase: "hold", value: shown, state: shownState, raw: null };
    }
    reset();
    return { phase: "idle", value: null, state: null, raw: null };
  }

  function reset() {
    lastVoicedMs = null;
    lastRefreshMs = null;
    shown = null;
    shownState = null;
    pending = [];
  }

  return { update: update, reset: reset };
}

export function createRollingEstimate(opts: { maxAgeMs?: number; minSamples?: number } = {}) {
  opts = opts || {};
  var maxAgeMs = opts.maxAgeMs != null ? opts.maxAgeMs : 3000;
  var minSamples = opts.minSamples != null ? opts.minSamples : 5;
  var samples: { t: number; v: number }[] = []; // [{ t, v }] in arrival order (t non-decreasing)

  function update(nowMs: number, value: number | null) {
    if (value != null && Number.isFinite(value)) samples.push({ t: nowMs, v: value });
    var cutoff = nowMs - maxAgeMs;
    while (samples.length && samples[0].t < cutoff) samples.shift();
    if (!samples.length) {
      return { phase: "idle", value: null, lo: null, hi: null, count: 0, stable: false };
    }
    var values = samples.map(function (s) { return s.v; });
    var stable = samples.length >= minSamples;
    return {
      phase: stable ? "live" : "stabilizing",
      value: median(values),
      lo: percentile(values, 0.25),
      hi: percentile(values, 0.75),
      count: samples.length,
      stable: stable,
    };
  }

  function reset() { samples = []; }

  return { update: update, reset: reset };
}
var READOUT_VERDICT = { in: "in the target band", near: "near band", out: "out of band" };
export function ringReadout(title: string, numeral: string | number | null, unit: string, stateKey: FeedbackState | null, label: string | null, running: boolean) {
  if (numeral == null) {
    return title + ", " + (running ? "listening" : "ready");
  }
  var verdict = label || (stateKey ? READOUT_VERDICT[stateKey] : null) || "live";
  return title + " " + numeral + " " + unit + ", " + verdict;
}
export function nextReadout(prev: Readout | null, text: string, nowMs: number, minGapMs: number) {
  var last = prev || { text: "", atMs: 0 };
  if (text === last.text) return { announce: false, text: last.text, atMs: last.atMs };
  if (nowMs - last.atMs < minGapMs) return { announce: false, text: last.text, atMs: last.atMs };
  return { announce: true, text: text, atMs: nowMs };
}

export function pitchRange(band?: Band | null) {
  if (!band) return { min: 80, max: 280 };
  var padding = Math.max(30, (band.high - band.low) * 0.25);
  return { min: Math.max(0, Math.min(80, band.low - padding)), max: Math.max(280, band.high + padding) };
}

// "Hear the target": the sketch endpoint renders the profile's band midpoints
// as one of three vowels. It needs both bands, the optional synthesizer, and
// no take in progress (the reference must not sound into the take's mic).
export type TargetVowel = "a" | "i" | "u";
export var TARGET_VOWELS: { vowel: TargetVowel; label: string }[] = [
  { vowel: "a", label: "ah" }, { vowel: "i", label: "ee" }, { vowel: "u", label: "oo" },
];
export type TargetSketchRequest =
  | { request: { kind: "target"; vowel: TargetVowel }; reason: null }
  | { request: null; reason: "unavailable" | "take_active" | "missing_band" };
export function targetSketchRequest(o: { pitchTarget: Band | null; resonanceTarget: Band | null;
  vowel: TargetVowel; synthesisAvailable: boolean; takeActive: boolean }): TargetSketchRequest {
  if (!o.synthesisAvailable) return { request: null, reason: "unavailable" };
  if (!o.pitchTarget || !o.resonanceTarget) return { request: null, reason: "missing_band" };
  if (o.takeActive) return { request: null, reason: "take_active" };
  return { request: { kind: "target", vowel: o.vowel }, reason: null };
}

export function exerciseBand(exercise?: Exercise | null) {
  if (!exercise || exercise.scoring_enabled === false || !exercise.targets || !exercise.targets.length) return null;
  var values = exercise.targets.map(function (point) { return point.value; });
  var low = Math.min.apply(null, values), high = Math.max.apply(null, values);
  if (exercise.tolerance_unit === "cents") {
    var ratio = centsRatio(exercise.tolerance);
    return { low: low / ratio, high: high * ratio };
  }
  return { low: low - exercise.tolerance, high: high + exercise.tolerance };
}
// The frequency ratio of an interval in cents: 1200 cents is an octave (2x).
function centsRatio(cents: number) {
  return Math.pow(2, cents / 1200);
}
export function accumulateExerciseScore(tally: ScoreTally, score: Score | null | undefined, gatedVoiced: boolean) {
  if (!score || (score.metric === "pitch_hz" && !gatedVoiced) || score.reason ||
      !Number.isFinite(score.observed_value) || typeof score.within_target !== "boolean") return false;
  tally.scored += 1;
  if (score.within_target) tally.within += 1;
  if (Number.isFinite(score.error)) {
    tally.errorSum = (tally.errorSum || 0) + Math.abs(score.error!);
    tally.errorCount = (tally.errorCount || 0) + 1;
  }
  return true;
}
export function pitchFraction(pitch: number | null, min: number, max: number) {
  if (pitch == null || isNaN(pitch) || max === min) return 0;
  return Math.max(0, Math.min(1, (pitch - min) / (max - min)));
}

export function tracePath(samples: (number | null)[], min: number, max: number, width: number, height: number) {
  var n = samples.length;
  if (!n) return "";
  var parts = [];
  var open = false;
  var run = 0;
  for (var i = 0; i < n; i++) {
    var v = samples[i];
    if (v == null || isNaN(v)) { open = false; run = 0; continue; }
    var x = ((n === 1 ? 0 : i / (n - 1)) * width).toFixed(1);
    var y = (height - pitchFraction(v, min, max) * height).toFixed(1);
    if (!open) {
      parts.push("M " + x + " " + y);
      open = true;
      run = 1;
    } else {
      parts.push("L " + x + " " + y);
      run += 1;
    }
    var next = i + 1 < n ? samples[i + 1] : null;
    if (run === 1 && (next == null || isNaN(next))) parts.push("L " + x + " " + y);
  }
  return parts.join(" ");
}
var RECENT_AVERAGE_WINDOW = 10;
export function recentPercentAverage(records: { percent_in_target?: number | null; exercise?: string | null }[] | null, exerciseTitle?: string | null) {
  var list = (records || []).filter(function (r) {
    return r && typeof r.percent_in_target === "number" && isFinite(r.percent_in_target);
  });
  if (!list.length) return null;
  var matched = exerciseTitle
    ? list.filter(function (r) { return r.exercise === exerciseTitle; })
    : [];
  var use = (matched.length ? matched : list).slice(0, RECENT_AVERAGE_WINDOW);
  var sum = 0;
  use.forEach(function (r) { sum += r.percent_in_target!; });
  return sum / use.length;
}
export function percentDelta(current: number | null, average: number | null) {
  if (average == null || current == null || isNaN(current)) return null;
  var delta = current - average;
  var direction = delta > 1 ? "up" : delta < -1 ? "down" : "flat";
  return { delta: delta, direction: direction, average: average };
}
export function contourPath(targets: TargetPoint[] | null, duration: number, min: number, max: number, width: number, height: number) {
  if (!targets || !targets.length || !(duration > 0) || max === min) return "";
  var parts = [];
  for (var i = 0; i < targets.length; i++) {
    var pt = targets[i];
    var t = pt.time_s == null ? 0 : pt.time_s;
    var x = ((Math.max(0, Math.min(duration, t)) / duration) * width).toFixed(1);
    var y = (height - pitchFraction(pt.value, min, max) * height).toFixed(1);
    parts.push((i === 0 ? "M " : "L ") + x + " " + y);
  }
  return parts.join(" ");
}
// The strip-wide rectangle between a band's edges, in the same units as contourPath.
export function bandPath(band: Band, min: number, max: number, width: number, height: number) {
  var top = (height - pitchFraction(band.high, min, max) * height).toFixed(1);
  var bottom = (height - pitchFraction(band.low, min, max) * height).toFixed(1);
  return "M 0 " + top + " L " + width + " " + top + " L " + width + " " + bottom + " L 0 " + bottom + " Z";
}
export function contourObservedPoint(score: Score | null, duration: number, min: number, max: number, width: number, height: number) {
  if (!score || score.observed_value == null || !(duration > 0) || max === min) return null;
  var t = (score.timestamp_s == null ? 0 : score.timestamp_s) % duration;
  return {
    x: (t / duration) * width,
    y: height - pitchFraction(score.observed_value, min, max) * height,
  };
}
export function contourTracePath(points: (Point | null)[] | null) {
  if (!points || !points.length) return "";
  var parts = [];
  var prev: Point | null = null;
  for (var i = 0; i < points.length; i++) {
    var p = points[i];
    if (p == null) { prev = null; continue; }
    var xy = p.x.toFixed(1) + " " + p.y.toFixed(1);
    if (prev == null || p.x < prev.x) parts.push("M " + xy);
    else parts.push("L " + xy);
    prev = p;
  }
  return parts.join(" ");
}
export function onContourPercent(withinCount: number, scoredCount: number) {
  if (!scoredCount || scoredCount <= 0) return null;
  return Math.round((withinCount / scoredCount) * 100);
}
export function levelLabel(dbfs: number | null) {
  if (dbfs == null || isNaN(dbfs) || !isFinite(dbfs)) {
    return { text: "waiting for input", quiet: true };
  }
  return { text: Number(dbfs).toFixed(1) + " dBFS", quiet: false };
}
export function levelFraction(dbfs: number | null) {
  if (dbfs == null || isNaN(dbfs) || !isFinite(dbfs)) return 0;
  return Math.max(0, Math.min(1, (dbfs + 40) / 40));
}
export function voicedPercent(voicedS: number | null, elapsedS: number) {
  if (voicedS == null || isNaN(voicedS) || !elapsedS || elapsedS <= 0) return null;
  return Math.max(0, Math.min(100, (voicedS / elapsedS) * 100));
}
// A finished take's own quality, apart from how it scored: too little voice
// or a clipping microphone each make the saved analysis weaker. Clipping is
// reported first because the user must change the setup before a retry helps.
export type TakeQuality =
  | { kind: "fine"; reason: null }
  | { kind: "little-voice" | "clipping"; reason: string };
export function takeQuality(take: { durationS: number; voicedS: number; clippingFraction: number }): TakeQuality {
  var clippedPct = take.clippingFraction * 100;
  if (clippedPct > 2) {
    return { kind: "clipping", reason: "The microphone clipped for " + clippedPct.toFixed(1)
      + "% of the take; move it back or lower the gain." };
  }
  var voicedPct = voicedPercent(take.voicedS, take.durationS);
  if (voicedPct != null && voicedPct < 40) {
    return { kind: "little-voice", reason: take.voicedS > 0
      ? "Mostly silence: only " + Math.floor(voicedPct) + "% of the take had voice."
      : "No voice was picked up in this take." };
  }
  return { kind: "fine", reason: null };
}
export function polar(cx: number, cy: number, r: number, angleDeg: number) {
  var a = ((angleDeg - 90) * Math.PI) / 180;
  return { x: cx + r * Math.cos(a), y: cy + r * Math.sin(a) };
}
export function createFrameScheduler<T>(raf: ((callback: () => void) => unknown) | null | undefined, flush: (payload: T) => void) {
  var pending = false;
  var latest: T;
  return function schedule(payload: T) {
    latest = payload;
    if (typeof raf !== "function") { flush(latest); return; }
    if (pending) return;
    pending = true;
    raf(function () {
      pending = false;
      flush(latest);
    });
  };
}
export function describeArc(cx: number, cy: number, r: number, a0: number, a1: number) {
  var start = polar(cx, cy, r, a1);
  var end = polar(cx, cy, r, a0);
  var largeArc = a1 - a0 <= 180 ? "0" : "1";
  return (
    "M " + start.x.toFixed(2) + " " + start.y.toFixed(2) +
    " A " + r + " " + r + " 0 " + largeArc + " 0 " + end.x.toFixed(2) + " " + end.y.toFixed(2)
  );
}
