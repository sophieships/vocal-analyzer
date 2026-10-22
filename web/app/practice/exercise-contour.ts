import type { Contracts } from '../application/contracts';
import * as L from '../practice-logic';
import { setAttr, setText } from '../dom-helpers';
import type { Exercise, PracticeState, PracticeUI } from './types';

// Exercise-contour strip geometry (viewBox units) + how many observed points
// the live trace keeps (one exercise loop at the 20 ms packet cadence covers
// the strip; the cap bounds memory during a long take).
export var CONTOUR_W = 560, CONTOUR_H = 64;
var CONTOUR_POINTS_MAX = 600;

// Only drill/phrase exercises with target points carry a live contour STRIP.
// The server still scores every armed exercise (a warmup streams score
// frames like any other); this only decides whether the strip renders —
// warmup keeps its gentle no-numbers framing, carryover stays ear-first, and
// free practice has no exercise at all.
export function exerciseHasContour(exercise: Exercise | null) {
  return !!(
    exercise &&
    (exercise.stage_kind === "drill" || exercise.stage_kind === "phrase") &&
    exercise.targets &&
    exercise.targets.length
  );
}

// Fold one streamed exercise-frame score into the live contour tally + trace
// buffer. Pure ACCUMULATION, no DOM: it must run once per packet (a batched
// drain has to count every frame's verdict and plot every observed point, or
// the on-contour % undercounts), while the paint below is coalesced per
// animation frame with the rest of the live render.
export function ingestExerciseScore(c: PracticeState["contour"], score: Contracts["RealtimePacket"]["exercise"], gatedVoiced: boolean) {
  if (!c.active || !score || score.exercise_id !== c.id) return;
  // The server computes the verdict from the raw frame, upstream of the
  // client's voicing-onset gate — so a pitch-metric score for a frame the
  // gate refused carries onset-junk F0. Mirror the gate: no verdict
  // tallied, a gap in the trace, exactly as if the frame were unvoiced
  // (which, per the gate, it effectively still is). Dispersion-metric
  // scores don't ride frame voicing (the rolling estimate spans windows),
  // so they pass untouched.
  if (score.metric === "pitch_hz" && !gatedVoiced) {
    c.points.push(null);
    if (c.points.length > CONTOUR_POINTS_MAX) c.points.shift();
    return;
  }
  // Tally only frames with a real verdict: a malformed score frame (observed
  // value but no boolean within_target) must not silently count as a miss.
  L.accumulateExerciseScore(c, score, gatedVoiced);
  var pt = L.contourObservedPoint(score, c.duration, c.min, c.max, CONTOUR_W, CONTOUR_H);
  // A null (unvoiced / missing metric) breaks the trace so a gap shows.
  c.points.push(pt);
  if (c.points.length > CONTOUR_POINTS_MAX) c.points.shift();
  // The marker dot holds the last actually-observed point through unvoiced
  // gaps (same as when the dot was only moved on a non-null frame).
  if (pt) c.lastDot = pt;
}

// Paint the live contour from the accumulated tally: the trace path, the
// marker at the last observed point, and the on-contour %. Runs from the
// coalesced renderLive — once per animation frame, after every packet in
// the batch has been ingested above.
export function renderExerciseContour(c: PracticeState["contour"], ui: PracticeUI) {
  if (!c.active) return;
  setAttr(ui.contourTrace, "d", L.contourTracePath(c.points));
  if (c.lastDot) {
    setAttr(ui.contourDot, "cx", c.lastDot.x.toFixed(1));
    setAttr(ui.contourDot, "cy", c.lastDot.y.toFixed(1));
    setAttr(ui.contourDot, "visibility", "visible");
  }
  var pct = L.onContourPercent(c.within, c.scored);
  setText(ui.contourPct, pct == null ? "—" : "on contour " + pct + "%");
}
