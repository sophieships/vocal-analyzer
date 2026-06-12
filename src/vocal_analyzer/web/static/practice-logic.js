/*
 * Pure logic for the Practice surface — extracted from practice.js so the
 * feedback-state thresholds, session summary, and ring geometry are unit-
 * testable without a DOM or a microphone. Attaches to window in the browser /
 * globalThis under Node (like descriptors.js).
 */
(function (root) {
  "use strict";

  var NEAR_MARGIN = 12; // Hz below the band that still counts as "near"
  // Dispersion "near" margin, symmetric: unlike pitch there is no
  // overshoot-is-progress direction — over- and under-shooting dispersion both
  // move the timbre away from target. ~60 Hz is ~5% of a typical adult
  // dispersion, around where a timbre shift starts to be salient.
  var DISPERSION_NEAR_MARGIN = 60;
  // The two metric fields with a realtime stream behind a practice gauge
  // (must match the catalog's ring allowed_fields).
  var GAUGE_FIELD_IDS = ["f0", "formant_dispersion"];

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

  // Feedback state for a formant-dispersion value vs its [low, high] target
  // band — symmetric near margins (see DISPERSION_NEAR_MARGIN).
  function dispersionState(value, low, high) {
    if (value == null || isNaN(value)) return "out";
    if (value >= low && value <= high) return "in";
    if (value >= low - DISPERSION_NEAR_MARGIN && value <= high + DISPERSION_NEAR_MARGIN) {
      return "near";
    }
    return "out";
  }

  // Which gauges the practice ring should render, from the surface's saved
  // layout blocks (preferences.layout.practice). Unknown fields are dropped;
  // no saved ring block (or no legal fields) falls back to pitch only.
  function gaugeFields(blocks) {
    var ring = null;
    (blocks || []).forEach(function (b) {
      if (!ring && b && b.type === "ring") ring = b;
    });
    var fields = ((ring && ring.fields) || []).filter(function (f) {
      return GAUGE_FIELD_IDS.indexOf(f) !== -1;
    });
    return fields.length ? fields : ["f0"];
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

  /*
   * Display reducer for a live gauge: hold across short unvoiced gaps and
   * pace the numeral so it stays readable.
   *
   * Raw packets arrive every ~20 ms, and normal speech is full of unvoiced
   * stretches (stops, fricatives, word gaps) of ~30-250 ms — rendering each
   * packet directly makes the readout strobe between a number and "—" at up
   * to 50 Hz. Perceptual choices, injected by the caller:
   *
   * - holdMs: keep the last reading through unvoiced gaps shorter than this.
   *   ~600 ms bridges intra-phrase gaps but releases on a real pause.
   * - refreshMs: the numeral/state update period. ~150 ms (≈7 Hz) is fast
   *   enough to feel live but slow enough to read.
   *
   * The *position* feedback (ring indicator) should stay per-frame — fast
   * response is what makes scales feel good — so `raw` echoes the input.
   * Pure and time-injected: update(nowMs, value) -> view, no Date.now().
   */
  function createFeedbackDisplay(opts) {
    opts = opts || {};
    var holdMs = opts.holdMs != null ? opts.holdMs : 600;
    var refreshMs = opts.refreshMs != null ? opts.refreshMs : 150;
    var stateFor = opts.stateFor || function () { return null; };
    var lastVoicedMs = null;
    var lastRefreshMs = null;
    var shown = null;
    var shownState = null;
    var pending = [];

    function update(nowMs, value) {
      if (value != null && !isNaN(value)) {
        lastVoicedMs = nowMs;
        pending.push(value);
        if (shown == null || nowMs - lastRefreshMs >= refreshMs) {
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

  // Fraction [0,1] of a pitch within [min,max] (clamped).
  function pitchFraction(pitch, min, max) {
    if (pitch == null || isNaN(pitch) || max === min) return 0;
    return Math.max(0, Math.min(1, (pitch - min) / (max - min)));
  }

  /*
   * SVG path for a fixed-cadence trace with gaps.
   *
   * `samples` holds one entry per packet (a number, or null for unvoiced),
   * so x is wall time and silence stays visible as a gap instead of being
   * collapsed — a voiced-only polyline stitched distant pitches together and
   * made "last 8 seconds" a lie. Null runs break the path (M starts a new
   * segment); single-sample segments still emit a zero-length L so a round
   * line cap renders them as dots.
   */
  function tracePath(samples, min, max, width, height) {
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
      // Lone point: close it onto itself so it draws with round caps.
      var next = i + 1 < n ? samples[i + 1] : null;
      if (run === 1 && (next == null || isNaN(next))) parts.push("L " + x + " " + y);
    }
    return parts.join(" ");
  }

  // Humanized input-level readout: silence/-inf reads as a quiet "waiting
  // for input", not raw "-inf dBFS" jargon; a live signal keeps the number.
  function levelLabel(dbfs) {
    if (dbfs == null || isNaN(dbfs) || !isFinite(dbfs)) {
      return { text: "waiting for input", quiet: true };
    }
    return { text: Number(dbfs).toFixed(1) + " dBFS", quiet: false };
  }

  // Input-level meter fill [0,1]: -40 dBFS (quiet room) … 0 dBFS (clipping).
  function levelFraction(dbfs) {
    if (dbfs == null || isNaN(dbfs) || !isFinite(dbfs)) return 0;
    return Math.max(0, Math.min(1, (dbfs + 40) / 40));
  }

  // Voiced share of the session so far, percent [0,100]; null before any
  // wall time has elapsed (a 0/0 must not render as 0% voiced).
  function voicedPercent(voicedS, elapsedS) {
    if (voicedS == null || isNaN(voicedS) || !elapsedS || elapsedS <= 0) return null;
    return Math.max(0, Math.min(100, (voicedS / elapsedS) * 100));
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
    dispersionState: dispersionState,
    gaugeFields: gaugeFields,
    median: median,
    summarize: summarize,
    createFeedbackDisplay: createFeedbackDisplay,
    levelLabel: levelLabel,
    levelFraction: levelFraction,
    voicedPercent: voicedPercent,
    tracePath: tracePath,
    pitchFraction: pitchFraction,
    polar: polar,
    describeArc: describeArc,
  };
})(typeof window !== "undefined" ? window : globalThis);
