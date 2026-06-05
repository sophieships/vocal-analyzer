/*
 * Pure logic for the Practice surface — extracted from practice.js so the
 * feedback-state thresholds, session summary, and ring geometry are unit-
 * testable without a DOM or a microphone. Attaches to window in the browser /
 * globalThis under Node (like descriptors.js).
 */
(function (root) {
  "use strict";

  var NEAR_MARGIN = 12; // Hz below the band that still counts as "near"

  // Feedback state for a pitch vs the [low, high] target band. The margin is
  // intentionally asymmetric: any overshoot above `high` is "near" (raising
  // pitch is the goal, so don't punish going past it), but below the band only
  // the NEAR_MARGIN window counts as "near" before it reads as "out".
  function pitchState(pitch, low, high) {
    if (pitch == null || isNaN(pitch)) return "out";
    if (pitch >= low && pitch <= high) return "in";
    if (pitch > high) return "near"; // above the band — overshoot, no upper margin
    if (pitch >= low - NEAR_MARGIN) return "near"; // within NEAR_MARGIN below the band
    return "out";
  }

  function median(values) {
    if (!values.length) return null;
    var sorted = values.slice().sort(function (a, b) { return a - b; });
    var mid = Math.floor(sorted.length / 2);
    return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
  }

  // Summary over the voiced pitch samples collected during a session.
  function summarize(pitchSamples, dispersionSamples, low, high) {
    var inTarget = 0;
    for (var i = 0; i < pitchSamples.length; i++) {
      if (pitchSamples[i] >= low && pitchSamples[i] <= high) inTarget += 1;
    }
    return {
      percentInTarget: pitchSamples.length ? (inTarget / pitchSamples.length) * 100 : 0,
      medianPitch: median(pitchSamples),
      medianDispersion: median(dispersionSamples),
      sampleCount: pitchSamples.length,
    };
  }

  // Fraction [0,1] of a pitch within [min,max] (clamped).
  function pitchFraction(pitch, min, max) {
    if (pitch == null || isNaN(pitch) || max === min) return 0;
    return Math.max(0, Math.min(1, (pitch - min) / (max - min)));
  }

  // Point on a circle at angleDeg (0 = top, clockwise).
  function polar(cx, cy, r, angleDeg) {
    var a = ((angleDeg - 90) * Math.PI) / 180;
    return { x: cx + r * Math.cos(a), y: cy + r * Math.sin(a) };
  }

  // SVG arc path from a0 to a1 (degrees) on a circle.
  function describeArc(cx, cy, r, a0, a1) {
    var start = polar(cx, cy, r, a1);
    var end = polar(cx, cy, r, a0);
    var largeArc = a1 - a0 <= 180 ? "0" : "1";
    return (
      "M " + start.x.toFixed(2) + " " + start.y.toFixed(2) +
      " A " + r + " " + r + " 0 " + largeArc + " 0 " + end.x.toFixed(2) + " " + end.y.toFixed(2)
    );
  }

  root.vaPracticeLogic = {
    pitchState: pitchState,
    median: median,
    summarize: summarize,
    pitchFraction: pitchFraction,
    polar: polar,
    describeArc: describeArc,
  };
})(typeof window !== "undefined" ? window : globalThis);
