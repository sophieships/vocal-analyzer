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

  // All goal directions use bounded near margins on both sides of the band.
  function pitchState(pitch, low, high, direction) {
    if (pitch == null || isNaN(pitch)) return "out";
    if (pitch >= low && pitch <= high) return "in";
    if (pitch > high + NEAR_MARGIN) return "out";
    if (pitch > high) return "near";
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

  // Linear-interpolated percentile (p in [0,1]) — the spread primitive behind
  // the resonance uncertainty band (p25..p75 = the middle half of recent
  // readings). null for an empty set; the lone value for a single sample.
  function percentile(values, p) {
    if (!values.length) return null;
    var sorted = values.slice().sort(function (a, b) { return a - b; });
    if (sorted.length === 1) return sorted[0];
    var idx = p * (sorted.length - 1);
    var lo = Math.floor(idx);
    var hi = Math.ceil(idx);
    if (lo === hi) return sorted[lo];
    return sorted[lo] + (sorted[hi] - sorted[lo]) * (idx - lo);
  }

  // Round to a coarser display step (resonance to the nearest 10 Hz): the live
  // LPC dispersion estimate's real spread is tens of Hz, so single-Hz digits
  // would imply precision it doesn't have. A null/NaN passes through; step <= 0
  // is treated as 1 (round to integer), so pitch (no step) stays nearest-1 Hz.
  function roundStep(value, step) {
    if (value == null || isNaN(value)) return value;
    var s = step && step > 0 ? step : 1;
    return Math.round(value / s) * s;
  }

  // Which metric the live "in target" session stats describe, given the active
  // ring gauges. Pitch is the continuity baseline (and the more predictive
  // measure), so any layout that shows pitch scores pitch; a resonance-only
  // layout scores the resonance zone. The labels name the metric so the number
  // is never an unattributed "in target".
  function sessionMetric(gaugeFields) {
    var fields = gaugeFields || [];
    if (fields.indexOf("f0") === -1 && fields.indexOf("formant_dispersion") !== -1) {
      return { key: "resonance", timeLabel: "time in resonance zone", pctLabel: "resonance in zone" };
    }
    return { key: "pitch", timeLabel: "time in pitch band", pctLabel: "pitch in band" };
  }

  // The continuity prior can hold a contextual reading on the gauge even when
  // the frame's own strongest period disagrees.  It remains useful display
  // feedback, but is not eligible for pitch scoring or summaries.
  function pitchAmbiguous(frame) {
    return !!(
      frame &&
      Array.isArray(frame.reasons) &&
      frame.reasons.indexOf("pitch_ambiguous") !== -1
    );
  }

  // The (up to two) THIS SESSION cells for the active gauges. A single metric
  // gets [dwell-time, in-target %]; both gauges get [pitch %, resonance %] side
  // by side — the comparison ("which dimension needs work?") is the actionable
  // read, and one combined "both at once" number would only hide it (it is
  // always <= the worse of the two). Each cell carries a label and exactly one
  // of timeS (seconds) or pct (0-100, or null when its denominator is empty, so
  // the caller renders an honest "—"). Pitch scores in-band voiced time
  // (inTargetS / pitchScoredS); resonance scores settled-voiced in-zone time
  // (resInTargetS / resStableS). With no band targeted (tallies.target /
  // tallies.resonanceTarget null — a tracking-only profile) that metric's
  // cells are null: the tallies never accrue, and 0% / 0:00 would falsely
  // score a take that had nothing to score. The resonance % gets this for
  // free (resStableS only accrues under a band, so the denominator is empty)
  // but its DWELL cell needs the explicit band check — 0 seconds renders as
  // a plausible "0:00", not "—". Pure: tallies is { inTargetS, pitchScoredS,
  // resInTargetS, resStableS, target, resonanceTarget }.
  function sessionCells(gaugeFields, tallies) {
    var fields = gaugeFields || [];
    var hasPitch = fields.indexOf("f0") !== -1;
    var hasResonance = fields.indexOf("formant_dispersion") !== -1;
    var pitchBanded = tallies.target != null;
    var resBanded = tallies.resonanceTarget != null;
    function pct(inS, denomS) {
      return denomS > 0 ? Math.round((inS / denomS) * 100) : null;
    }
    function pitchPct() {
      return pitchBanded ? pct(tallies.inTargetS, tallies.pitchScoredS) : null;
    }
    if (hasPitch && hasResonance) {
      return [
        { label: "pitch in band", pct: pitchPct() },
        { label: "resonance in zone", pct: pct(tallies.resInTargetS, tallies.resStableS) },
      ];
    }
    var m = sessionMetric(fields);
    if (m.key === "resonance") {
      return [
        { label: m.timeLabel, timeS: resBanded ? tallies.resInTargetS : null },
        { label: m.pctLabel, pct: pct(tallies.resInTargetS, tallies.resStableS) },
      ];
    }
    return [
      { label: m.timeLabel, timeS: pitchBanded ? tallies.inTargetS : null },
      { label: m.pctLabel, pct: pitchPct() },
    ];
  }

  // Summary over the voiced pitch samples collected during a session. A null
  // band (low/high — a tracking-only profile targets no pitch band) yields
  // percentInTarget null: there is nothing to score against, and a fabricated
  // 0% would read as a terrible take. The medians and count stand regardless.
  function summarize(pitchSamples, dispersionSamples, low, high) {
    var banded = low != null && high != null;
    var inTarget = 0;
    for (var i = 0; i < pitchSamples.length; i++) {
      if (banded && pitchSamples[i] >= low && pitchSamples[i] <= high) inTarget += 1;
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
  /*
   * Voicing-onset gate: a frame only counts as voiced once `onsetFrames`
   * consecutive packets are voiced. The estimator's first frame after silence
   * straddles the onset (its analysis window is mostly pre-voicing) and its
   * F0 is routinely garbage — one flash of a wrong number on the gauge, one
   * junk sample in every tally. At the 20 ms packet cadence the default of 2
   * costs 40 ms to lock, far under the ~100 ms it takes a reading to register
   * visually, so the gate is imperceptible while the junk frame never lands.
   * Pure state machine: accept(voiced) -> counts-as-voiced, reset() on Start.
   */
  function createVoicingGate(onsetFrames) {
    var need = onsetFrames != null ? onsetFrames : 2;
    var run = 0;
    return {
      accept: function (voiced) {
        run = voiced ? run + 1 : 0;
        return run >= need;
      },
      reset: function () { run = 0; },
    };
  }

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

  /*
   * Rolling estimate for a *posture* metric (resonance) or a central-tendency
   * marker (pitch): a recency-bounded window of recent voiced samples reduced
   * to a robust median plus an inter-quartile spread.
   *
   * Unlike createFeedbackDisplay (which echoes a per-frame `raw` so a fast,
   * intentional gesture like a pitch glide reads live), this is for quantities
   * you settle into and hold. The per-frame live LPC formant dispersion — which
   * the server itself labels low-confidence — is far too jumpy to chase as a
   * needle; the trustworthy signal is "where have the last few seconds of
   * voiced sound sat?". Knobs, injected by the caller:
   *
   * - maxAgeMs: samples older than this are dropped on every tick (voiced or
   *   not), which both trims the trailing edge during continuous speech (a true
   *   rolling window) and expires the estimate after a real pause. ~3 s for
   *   resonance trades noise rejection against responsiveness: the median only
   *   crosses to a new posture once recent samples outweigh the aging ones
   *   (~1.5 s of continuous voicing) and fully settles over the whole window;
   *   unvoiced gaps stretch that wall-clock time, since samples age by time.
   * - minSamples: coverage before the value is "stable"; below it the caller
   *   shows a "stabilizing" state rather than a confident verdict.
   *
   * Pure and time-injected: update(nowMs, value) -> view, no Date.now().
   */
  function createRollingEstimate(opts) {
    opts = opts || {};
    var maxAgeMs = opts.maxAgeMs != null ? opts.maxAgeMs : 3000;
    var minSamples = opts.minSamples != null ? opts.minSamples : 5;
    var samples = []; // [{ t, v }] in arrival order (t non-decreasing)

    function update(nowMs, value) {
      // Finite numbers only: a NaN/±Infinity reading would silently poison the
      // median and percentile spread, so it's dropped like an unvoiced frame.
      if (value != null && Number.isFinite(value)) samples.push({ t: nowMs, v: value });
      // Age out anything past the recency window. Runs on every tick, so a
      // silent stretch (value == null) still expires stale samples.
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

  // Verdict words for the ring's spoken readout — the visible pill's STATE_LABEL
  // lower-cased so it reads as a natural sentence clause.
  var READOUT_VERDICT = { in: "in target", near: "near band", out: "out of band" };

  // The spoken line for a practice ring's polite live region — a screen-reader
  // mirror of the purely-visual gauge. It echoes the SAME held numeral + verdict
  // the pill shows (the caller passes the already-paced, already-rounded
  // numeral, so the readout is naturally throttled to the display's hold-window
  // cadence, never per packet), or a resting word when the gauge is idle.
  // `numeral` is null when the gauge shows "—"; `stateKey` is the in/near/out
  // verdict (null for an untargeted metric); `label` overrides the verdict word
  // (resonance's "Stabilizing…" stage). Pure: node-tested.
  function ringReadout(title, numeral, unit, stateKey, label, running) {
    if (numeral == null) {
      return title + ", " + (running ? "listening" : "ready");
    }
    var verdict = label || READOUT_VERDICT[stateKey] || "live";
    return title + " " + numeral + " " + unit + ", " + verdict;
  }

  // Throttle + dedupe gate for the ring's spoken readout — the load-bearing
  // cadence control behind the polite live region. `prev` is the last announced
  // {text, atMs}; returns { announce, text, atMs } where state advances ONLY
  // when it announces, so a suppressed reading leaves the baseline intact (the
  // next distinct reading still measures its gap from the last *spoken* one).
  // Two gates, in order: dedupe wins — identical text is suppressed no matter
  // how much time has passed (a screen reader shouldn't re-read a held reading);
  // otherwise a changed reading is throttled to at most one per minGapMs so the
  // ~7 Hz paced numeral doesn't flood. resetTransport clears prev to
  // { text: "", atMs: 0 }, so the first reading of a fresh take is neither the
  // previous take's final text (dedupe misses) nor within its window (a real
  // nowMs is far past 0), and announces from scratch. Pure: node-tested.
  function nextReadout(prev, text, nowMs, minGapMs) {
    var last = prev || { text: "", atMs: 0 };
    if (text === last.text) return { announce: false, text: last.text, atMs: last.atMs };
    if (nowMs - last.atMs < minGapMs) return { announce: false, text: last.text, atMs: last.atMs };
    return { announce: true, text: text, atMs: nowMs };
  }

  function pitchRange(band) {
    if (!band) return { min: 80, max: 280 };
    var padding = Math.max(30, (band.high - band.low) * 0.25);
    return { min: Math.max(0, Math.min(80, band.low - padding)), max: Math.max(280, band.high + padding) };
  }

  function exerciseBand(exercise) {
    if (!exercise || exercise.scoring_enabled === false || !exercise.targets || !exercise.targets.length) return null;
    var values = exercise.targets.map(function (point) { return point.value; });
    return { low: Math.min.apply(null, values) - exercise.tolerance,
      high: Math.max.apply(null, values) + exercise.tolerance };
  }

  // Single incremental adherence contract for both live surfaces. Pitch frames
  // rejected by the two-frame voicing-onset gate (or ambiguity gate) never enter
  // the denominator. Rolling resonance is independent of instantaneous voicing.
  // Missing observations or verdicts are unscored, not misses.
  function accumulateExerciseScore(tally, score, gatedVoiced) {
    if (!score || (score.metric === "pitch_hz" && !gatedVoiced) ||
        !Number.isFinite(score.observed_value) || typeof score.within_target !== "boolean") return false;
    tally.scored += 1;
    if (score.within_target) tally.within += 1;
    if (Number.isFinite(score.error)) {
      tally.errorSum = (tally.errorSum || 0) + Math.abs(score.error);
      tally.errorCount = (tally.errorCount || 0) + 1;
    }
    return true;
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

  // ── recap aggregation (ear-first review) ──────────────────────────────────
  // How many of the newest matching records "your recent average" covers. Ten
  // takes is a couple of sessions of context — enough to smooth day-to-day
  // noise, recent enough that months-old takes can't drag the comparison.
  var RECENT_AVERAGE_WINDOW = 10;

  // Average percent_in_target across the user's newest practice records
  // (records arrive newest-first from the API), preferring records for the
  // same exercise label (so the average compares like with like) and falling
  // back to all records when none match. Windowed to the newest
  // RECENT_AVERAGE_WINDOW so "recent" stays honest as the log grows. null when
  // there is nothing to compare against, so the caller shows no delta.
  function recentPercentAverage(records, exerciseTitle) {
    var list = (records || []).filter(function (r) {
      return r && typeof r.percent_in_target === "number" && isFinite(r.percent_in_target);
    });
    if (!list.length) return null;
    var matched = exerciseTitle
      ? list.filter(function (r) { return r.exercise === exerciseTitle; })
      : [];
    var use = (matched.length ? matched : list).slice(0, RECENT_AVERAGE_WINDOW);
    var sum = 0;
    use.forEach(function (r) { sum += r.percent_in_target; });
    return sum / use.length;
  }

  // Compare a take's in-band % against a recent average. null average (nothing
  // to compare) -> null. `direction` uses a ±1-point deadband so a point of
  // noise never reads as a "trend" up or down — supportive, honest.
  function percentDelta(current, average) {
    if (average == null || current == null || isNaN(current)) return null;
    var delta = current - average;
    var direction = delta > 1 ? "up" : delta < -1 ? "down" : "flat";
    return { delta: delta, direction: direction, average: average };
  }

  // ── exercise contour scoring (from streamed packet.exercise) ──────────────
  // Build the target-contour SVG path for an exercise's target points across one
  // loop of its duration. x maps exercise time (0..duration) to the strip width;
  // y maps the target value through [min,max] like the gauge. Empty when the
  // inputs can't yield a real contour (no targets / zero duration / flat range).
  function contourPath(targets, duration, min, max, width, height) {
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

  // Map one exercise frame's observed value onto the contour strip, using the
  // frame timestamp (looped by duration) as x. null when there's nothing to
  // plot (unvoiced / missing metric / unusable range).
  function contourObservedPoint(score, duration, min, max, width, height) {
    if (!score || score.observed_value == null || !(duration > 0) || max === min) return null;
    var t = (score.timestamp_s == null ? 0 : score.timestamp_s) % duration;
    return {
      x: (t / duration) * width,
      y: height - pitchFraction(score.observed_value, min, max) * height,
    };
  }

  // Polyline through accumulated contour points, breaking the path where x jumps
  // backwards (the exercise looped) so a wrap doesn't draw a line across the
  // strip. Points are {x,y}; nulls also break the run.
  function contourTracePath(points) {
    if (!points || !points.length) return "";
    var parts = [];
    var prev = null;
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

  // Fraction [0,100] of scored frames that landed within tolerance ("on
  // contour"). null before anything is scored, so the caller renders "—" rather
  // than a false 0%. Never a 0-100 "grade" — it's a live time-in-tolerance read.
  function onContourPercent(withinCount, scoredCount) {
    if (!scoredCount || scoredCount <= 0) return null;
    return Math.round((withinCount / scoredCount) * 100);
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

  // A once-per-frame render coalescer. The server batches a drain's packets
  // into a single WS frame; realtime-client fans them back out into N synchronous
  // onPacket calls in one tick. Each packet's DATA must still be ingested (the
  // trace, tallies and rolling estimates accumulate), but the heavy DOM/SVG paint
  // (gauges + the up-to-400-point trace path) only needs to run once, for the
  // latest state. schedule() records the newest payload and, on the first call of
  // a frame, asks `raf` to run `flush(latest)` next frame; further calls in the
  // same frame just update the payload. When `raf` isn't a function (a non-visual
  // host — some test/SSR contexts), it flushes synchronously so behaviour is
  // identical, just uncoalesced. Mirrors realtime-dashboard.js' scheduleRender.
  function createFrameScheduler(raf, flush) {
    var pending = false;
    var latest;
    return function schedule(payload) {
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
    pitchRange: pitchRange,
    exerciseBand: exerciseBand,
    accumulateExerciseScore: accumulateExerciseScore,
    pitchState: pitchState,
    dispersionState: dispersionState,
    gaugeFields: gaugeFields,
    median: median,
    percentile: percentile,
    roundStep: roundStep,
    sessionMetric: sessionMetric,
    pitchAmbiguous: pitchAmbiguous,
    sessionCells: sessionCells,
    summarize: summarize,
    createFeedbackDisplay: createFeedbackDisplay,
    createRollingEstimate: createRollingEstimate,
    ringReadout: ringReadout,
    nextReadout: nextReadout,
    levelLabel: levelLabel,
    levelFraction: levelFraction,
    voicedPercent: voicedPercent,
    createVoicingGate: createVoicingGate,
    recentPercentAverage: recentPercentAverage,
    percentDelta: percentDelta,
    tracePath: tracePath,
    contourPath: contourPath,
    contourObservedPoint: contourObservedPoint,
    contourTracePath: contourTracePath,
    onContourPercent: onContourPercent,
    pitchFraction: pitchFraction,
    createFrameScheduler: createFrameScheduler,
    polar: polar,
    describeArc: describeArc,
  };
})(typeof window !== "undefined" ? window : globalThis);
