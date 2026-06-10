/*
 * Practice surface — live mic with one dominant feedback ring.
 *
 * Renders into #practice-view: a transport (exercise + Start/Stop), the
 * feedback ring (pitch vs the target band, in/near/out colour states), a live
 * pitch trace, the target band (from the effective profile, the "loop"), and a
 * post-Stop session summary that fans out only on Stop with Save / Discard.
 *
 * Drives the existing realtime WebSocket (RealtimeClient); the branchy logic
 * (state thresholds, summary, ring geometry) lives in practice-logic.js. DOM is
 * built with createElement/textContent (security hook).
 */
(function () {
  "use strict";

  var L = window.vaPracticeLogic;
  var api = window.apiClient;
  var view = document.getElementById("practice-view");
  if (!L || !api || !view) return;

  // Ring geometry: a 270° arc (A0→A1, i.e. 135°→405°); pitch maps linearly along it.
  var CX = 150, CY = 150, R = 120, A0 = 135, A1 = 405;
  // Fixed display range for the ring + trace axis — covers typical speaking f0
  // (low-male through high-female fundamental); independent of the target band.
  var PITCH_MIN = 80, PITCH_MAX = 280;
  // Trace length in packets: 8 s at the 20 ms packet cadence. One slot per
  // packet (null = unvoiced) so the x axis is wall time, not voiced frames.
  var TRACE_LEN = 400;
  var STATE_FILL = { in: "var(--mint)", near: "var(--amber-fill)", out: "var(--azure)" };
  var STATE_INK = { in: "var(--mint-ink)", near: "var(--amber-ink)", out: "var(--azure)" };
  var STATE_LABEL = { in: "In target", near: "Near band", out: "Out of band" };

  function el(tag, opts) {
    var n = document.createElement(tag);
    opts = opts || {};
    if (opts.class) n.className = opts.class;
    if (opts.text != null) n.textContent = String(opts.text);
    if (opts.attrs) Object.keys(opts.attrs).forEach(function (k) { n.setAttribute(k, opts.attrs[k]); });
    if (opts.style) n.setAttribute("style", opts.style);
    if (opts.on) Object.keys(opts.on).forEach(function (e) { n.addEventListener(e, opts.on[e]); });
    (opts.children || []).forEach(function (c) { if (c) n.appendChild(c); });
    return n;
  }
  function svgEl(tag, attrs) {
    var n = document.createElementNS("http://www.w3.org/2000/svg", tag);
    Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    return n;
  }
  function angleFor(pitch) { return A0 + L.pitchFraction(pitch, PITCH_MIN, PITCH_MAX) * (A1 - A0); }
  function clock(seconds) {
    var s = Math.max(0, Math.round(seconds));
    return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
  }

  // ── state ──────────────────────────────────────────────────────────────────
  var state = {
    running: false,
    finishing: false,
    client: null,
    target: { low: 145, high: 175 },
    exercise: "",
    exercisesById: {},
    pitchSamples: [],
    dispersionSamples: [],
    trace: [],
    startMs: 0,
    stoppedAtMs: 0,
    voicedS: 0,
  };
  // DOM handles created in build()
  var ui = {};

  // Steadied readout (practice-logic.js): hold ~600 ms across the unvoiced
  // gaps inside normal speech, pace the numeral/state at ~7 Hz so it stays
  // readable, but keep per-frame `raw` for the ring position so scales keep
  // their instant feel. stateFor reads state.target at call time, so band
  // edits apply without rebuilding the reducer.
  var pitchDisplay = L.createFeedbackDisplay({
    holdMs: 600,
    refreshMs: 150,
    stateFor: function (v) { return L.pitchState(v, state.target.low, state.target.high); },
  });

  function buildRing() {
    var svg = svgEl("svg", { viewBox: "0 0 300 300", class: "w-full", style: "height:auto;max-width:300px" });
    svg.appendChild(svgEl("path", { class: "ring-track", d: L.describeArc(CX, CY, R, A0, A1) }));
    ui.band = svgEl("path", { class: "ring-band", d: "" });
    ui.prog = svgEl("path", { class: "ring-prog", d: "", stroke: STATE_FILL.out });
    ui.ind = svgEl("circle", { class: "ind", r: "9", fill: "var(--amber-fill)", stroke: "var(--ink)", "stroke-width": "3", cx: "0", cy: "0", visibility: "hidden" });
    svg.appendChild(ui.band);
    svg.appendChild(ui.prog);
    svg.appendChild(ui.ind);
    return svg;
  }

  function build() {
    while (view.firstChild) view.removeChild(view.firstChild);
    ui.hz = el("div", { class: "mono text-[2.4rem] font-700 leading-none", text: "—" });
    ui.unit = el("span", { class: "text-fog2 text-sm", text: "Hz" });
    ui.pill = el("div", { class: "state-idle mt-2 text-sm font-700 tracking-wide uppercase", text: "Ready" });
    ui.startBtn = el("button", { class: "btn-amber rounded-xl px-7 h-11 text-sm", text: "Start", attrs: { type: "button" }, on: { click: start } });
    ui.stopBtn = el("button", { class: "btn-ghost rounded-xl px-5 h-11 text-sm", text: "Stop", attrs: { type: "button" }, on: { click: stop } });
    ui.stopBtn.disabled = true;
    ui.status = el("span", { class: "text-xs text-fog2", text: "Ready" });
    ui.exerciseSelect = el("select", { class: "sel", attrs: { "aria-label": "Exercise" }, on: { change: function (e) { state.exercise = e.target.value; } },
      children: [el("option", { text: "Free practice", attrs: { value: "" } })] });
    ui.targetText = el("span", { class: "mono text-fog", text: state.target.low + "–" + state.target.high + " Hz" });
    ui.dispText = el("span", { class: "mono", text: "— Hz" });
    ui.voicedText = el("span", { class: "mono", text: "0:00" });
    ui.durationText = el("span", { class: "mono", text: "0:00" });
    ui.levelText = el("span", { class: "mono", text: "-inf dBFS" });
    ui.levelBarText = el("span", { class: "mono", text: "-inf dBFS" });
    ui.trace = svgEl("path", { fill: "none", stroke: "var(--azure)", "stroke-width": "2", "stroke-linecap": "round", d: "" });
    ui.summary = buildSummary();

    var main = el("main", { class: "va-practice max-w-[1180px] mx-auto px-6" });

    view.appendChild(el("div", { class: "practice-bar sticky top-16 z-30 backdrop-blur-md rule", children: [
      el("div", { class: "max-w-[1180px] mx-auto px-6 py-3 flex items-center gap-5", children: [
        el("div", { class: "min-w-0", children: [
          el("div", { class: "text-xs text-fog2 mb-1", text: "Exercise" }),
          ui.exerciseSelect,
        ] }),
        el("div", { class: "ml-auto flex items-center gap-3", children: [
          el("span", { class: "dot-live", attrs: { "aria-hidden": "true" } }),
          ui.status,
          el("span", { class: "text-xs text-fog2 hidden sm:inline", children: [ui.levelBarText] }),
        ] }),
      ] }),
    ] }));

    main.appendChild(el("section", { class: "reveal practice-hero rule pt-8 pb-8", attrs: { "data-block": "ring" }, children: [
      el("div", { class: "grid grid-cols-1 lg:grid-cols-[1fr_360px] gap-y-8 lg:gap-x-12", children: [
        el("div", { class: "flex flex-col items-center justify-center lg:pr-12 lg:border-r", style: "border-color:var(--line)", children: [
          el("p", { class: "kicker mb-6 self-start", text: "Live pitch" }),
          el("div", { class: "relative practice-ring", children: [
            buildRing(),
            el("div", { class: "absolute inset-0 flex flex-col items-center justify-center", children: [
              el("div", { class: "flex items-baseline gap-1", children: [ui.hz, ui.unit] }),
              ui.pill,
            ] }),
          ] }),
          // The primary action sits with the meter it drives — Start/Stop
          // used to live in the far top-right bar, diagonally across the
          // page from the ring (UX review U12). The bar keeps status only.
          el("div", { class: "flex items-center gap-3 mt-7", children: [ui.stopBtn, ui.startBtn] }),
        ] }),
        el("aside", { class: "practice-aside", children: [
          el("p", { class: "kicker mb-4", text: "Target band" }),
          el("p", { class: "text-[1.15rem] leading-snug font-600", text: "Hold comfortable speech inside your current pitch band." }),
          el("div", { class: "rule mt-5 pt-5", children: [
            el("div", { class: "set-label", text: "Pitch target" }),
            el("p", { class: "font-600 mt-1", children: [ui.targetText] }),
            el("a", { class: "edit-pencil text-xs", text: "Edit target →", attrs: { href: "#settings" } }),
          ] }),
          el("div", { class: "rule mt-5 pt-5", children: [
            el("div", { class: "set-label", text: "Resonance · formant dispersion" }),
            el("p", { class: "font-600 mt-1", children: [ui.dispText] }),
          ] }),
          el("div", { class: "practice-score grid grid-cols-3 mt-6", children: [
            scoreCell("duration", ui.durationText),
            scoreCell("voiced", ui.voicedText),
            scoreCell("input", ui.levelText),
          ] }),
        ] }),
      ] }),
    ] }));

    main.appendChild(el("section", { class: "reveal rule pt-7 pb-8", attrs: { "data-block": "trace" }, children: [
      el("div", { class: "flex items-center justify-between mb-3", children: [
        el("p", { class: "kicker", text: "Live pitch trace" }),
        el("span", { class: "text-[.62rem] text-fog2", text: "last 8 seconds" }),
      ] }),
      (function () {
        var s = svgEl("svg", { viewBox: "0 0 600 140", class: "w-full practice-trace", style: "height:auto", preserveAspectRatio: "none" });
        s.appendChild(svgEl("line", { x1: "0", y1: "70", x2: "600", y2: "70", stroke: "var(--line)", "stroke-width": "1" }));
        s.appendChild(ui.trace);
        return s;
      })(),
    ] }));
    main.appendChild(ui.summary);
    view.appendChild(main);
  }

  function scoreCell(label, valueNode) {
    return el("div", { class: "score-cell px-4", children: [
      el("div", { class: "text-[.6rem] kicker", text: label }),
      el("div", { class: "mt-1.5 text-sm font-600", children: [valueNode] }),
    ] });
  }

  function buildSummary() {
    ui.summaryHeadline = el("p", { class: "text-xl font-700 leading-snug", text: "" });
    ui.summaryStats = el("div", { class: "score grid grid-cols-2 sm:grid-cols-4 gap-6 mt-6 text-center" });
    ui.saveBtn = el("button", { class: "btn-amber rounded-xl px-5 h-10 text-sm", text: "Save to practice log", attrs: { type: "button" }, on: { click: saveSummary } });
    return el("section", { class: "reveal rule pt-8 pb-16", attrs: { "data-block": "summary" }, style: "display:none", children: [
      el("p", { class: "kicker mb-3", text: "Session summary" }),
      ui.summaryHeadline,
      el("div", { class: "flex items-center gap-3 mt-5", children: [
        el("button", { class: "btn-ghost rounded-xl px-4 h-10 text-sm", text: "Discard", attrs: { type: "button" }, on: { click: discardSummary } }),
        ui.saveBtn,
      ] }),
      ui.summaryStats,
    ] });
  }

  // ── ring + readout updates ───────────────────────────────────────────────
  function updateBand() {
    var a = angleFor, lo = state.target.low, hi = state.target.high;
    ui.band.setAttribute("d", L.describeArc(CX, CY, R, a(lo), a(hi)));
  }

  function renderRingIdle(label) {
    ui.hz.textContent = "—";
    ui.pill.className = "state-idle mt-2 text-sm font-700 tracking-wide uppercase";
    ui.pill.textContent = label;
    ui.prog.setAttribute("d", "");
    ui.ind.setAttribute("visibility", "hidden");
  }

  function onPitch(pitch, voiced) {
    var view = pitchDisplay.update(Date.now(), voiced && pitch != null ? pitch : null);
    if (view.phase === "idle") {
      // A calm resting state after the hold window — not a 50 Hz flash to
      // N/A on every unvoiced packet.
      renderRingIdle(state.running ? "Listening" : "Ready");
      return;
    }
    var st = view.state;
    ui.hz.textContent = view.value.toFixed(0);
    ui.pill.className = "state-" + st + " mt-2 text-sm font-700 tracking-wide uppercase";
    ui.pill.textContent = STATE_LABEL[st];
    ui.prog.setAttribute("stroke", STATE_FILL[st]);
    ui.ind.setAttribute("fill", STATE_FILL[st]);
    ui.ind.setAttribute("visibility", "visible");
    if (view.raw != null) {
      // Position is per-frame while voiced; during hold it stays frozen.
      var ang = angleFor(view.raw);
      ui.prog.setAttribute("d", L.describeArc(CX, CY, R, A0, ang));
      var pt = L.polar(CX, CY, R, ang);
      ui.ind.setAttribute("cx", pt.x.toFixed(1));
      ui.ind.setAttribute("cy", pt.y.toFixed(1));
    }

    if (voiced && pitch != null) {
      state.pitchSamples.push(pitch);
      renderTrace(STATE_INK[st]);
    }
  }

  function renderTrace(color) {
    ui.trace.setAttribute("d", L.tracePath(state.trace, PITCH_MIN, PITCH_MAX, 600, 140));
    if (color) ui.trace.setAttribute("stroke", color);
  }

  // ── transport ──────────────────────────────────────────────────────────────
  function setStatus(msg) { ui.status.textContent = msg; }

  function start() {
    if (state.running || !window.RealtimeClient) return;
    state.pitchSamples = [];
    state.dispersionSamples = [];
    state.trace = [];
    state.startMs = 0;
    state.stoppedAtMs = 0;
    state.voicedS = 0;
    pitchDisplay.reset();
    renderTrace(null);
    ui.voicedText.textContent = "0:00";
    ui.durationText.textContent = "0:00";
    ui.summary.style.display = "none";
    state.client = window.RealtimeClient.create({
      onPacket: handlePacket,
      onStarted: function () { state.running = true; state.finishing = false; state.startMs = Date.now(); ui.startBtn.disabled = true; ui.stopBtn.disabled = false; ui.exerciseSelect.disabled = true; setStatus("Listening…"); },
      // Practice finishes via `discard` (see stop()), so the terminal event is
      // `discarded`; summarize on either terminal so the recap always appears.
      onStopped: function () { finishSession(); },
      onDiscarded: function () { finishSession(); },
      onError: function (msg) { resetTransport(msg || "Microphone error."); },
      // Suppress the client's "Discarding live preview…" hint while finishing —
      // the user is ending a real session, not throwing one away.
      onStatus: function (msg) { if (!state.finishing) setStatus(msg); },
    });
    var config = (window.VocalAnalyzerApp && window.VocalAnalyzerApp.getRealtimeConfig)
      ? window.VocalAnalyzerApp.getRealtimeConfig() : {};
    // The server wants the full exercise definition object (RealtimeConfig
    // rejects a bare id string), so resolve the selected id through the
    // library map — same contract realtime-dashboard.js uses.
    var exercise = state.exercise ? state.exercisesById[state.exercise] : null;
    if (exercise) config.exercise = exercise;
    setStatus("Requesting microphone…");
    Promise.resolve(state.client.start({ config })).catch(function (err) {
      resetTransport((err && err.message) || "Could not start the microphone.");
    });
  }

  function stop() {
    if (!state.running || !state.client) return;
    // Finish with `discard`, not `stop`: practice never persists a full
    // analysis session (decision #10). The summary is computed client-side from
    // the streamed packets, so the server's finalized job/WAV is not needed.
    state.finishing = true;
    // Freeze the session length at the click, not after the server round
    // trip, so the recap doesn't inflate by the teardown latency.
    state.stoppedAtMs = Date.now();
    setStatus("Finishing…");
    state.client.discard();
  }

  function resetTransport(msg) {
    state.running = false;
    state.finishing = false;
    state.client = null;
    ui.startBtn.disabled = false;
    ui.stopBtn.disabled = true;
    ui.exerciseSelect.disabled = false;
    pitchDisplay.reset();
    renderRingIdle("Ready");
    setStatus(msg || "Ready");
  }

  function handlePacket(packet) {
    var frame = (packet && packet.frame) || {};
    // One trace slot per packet — voiced or not — so silence shows as a gap
    // and the "last 8 seconds" caption stays honest.
    state.trace.push(frame.voiced && frame.f0_hz != null ? frame.f0_hz : null);
    if (state.trace.length > TRACE_LEN) state.trace.shift();
    // The clock and the voiced tally are session facts, not voicing facts —
    // tick them on every packet so silence doesn't freeze the readout.
    ui.durationText.textContent = state.startMs ? clock((Date.now() - state.startMs) / 1000) : "0:00";
    if (frame.voiced) {
      state.voicedS += frame.duration_s != null ? frame.duration_s : 0.02;
      ui.voicedText.textContent = clock(state.voicedS);
    }
    onPitch(frame.f0_hz, !!frame.voiced);
    if (!frame.voiced) renderTrace(null);
    var resonance = (packet && packet.resonance) || null;
    if (frame.level_dbfs != null || frame.rms_dbfs != null) {
      var level = Number(frame.level_dbfs != null ? frame.level_dbfs : frame.rms_dbfs).toFixed(0) + " dBFS";
      ui.levelText.textContent = level;
      ui.levelBarText.textContent = level;
    }
    // The realtime resonance estimate serializes as `formant_dispersion_hz`
    // (RealtimeResonanceEstimate.to_dict), matching realtime-dashboard.js.
    var disp = resonance ? resonance.formant_dispersion_hz : null;
    if (disp != null) {
      state.dispersionSamples.push(disp);
      ui.dispText.textContent = disp.toFixed(0) + " Hz";
    }
  }

  // ── post-Stop summary ────────────────────────────────────────────────────
  function finishSession() {
    var endMs = state.stoppedAtMs || Date.now();
    var durationS = state.startMs ? (endMs - state.startMs) / 1000 : 0;
    var summary = L.summarize(state.pitchSamples, state.dispersionSamples, state.target.low, state.target.high);
    state.lastSummary = { duration: durationS, summary: summary };
    resetTransport("Stopped.");

    ui.summaryHeadline.textContent =
      clock(durationS) + " practiced · " + Math.round(summary.percentInTarget) + "% in target";
    while (ui.summaryStats.firstChild) ui.summaryStats.removeChild(ui.summaryStats.firstChild);
    var medP = summary.medianPitch == null ? "—" : summary.medianPitch.toFixed(0) + " Hz";
    var medD = summary.medianDispersion == null ? "—" : summary.medianDispersion.toFixed(0) + " Hz";
    [["median pitch", medP], ["formant disp.", medD], ["in target", Math.round(summary.percentInTarget) + "%"], ["voiced time", clock(state.voicedS)]]
      .forEach(function (pair) {
        ui.summaryStats.appendChild(el("div", { children: [
          el("div", { class: "mono text-2xl font-600", text: pair[1] }),
          el("div", { class: "text-[.6rem] kicker justify-center mt-1.5", text: pair[0] }),
        ] }));
      });
    // A session with no voiced audio is nothing worth logging — show the recap
    // but hide Save so an empty/aborted take can't enter the practice log.
    ui.saveBtn.style.display = summary.sampleCount > 0 ? "" : "none";
    ui.summary.style.display = "";
  }

  function discardSummary() { ui.summary.style.display = "none"; state.lastSummary = null; }

  function saveSummary() {
    if (!state.lastSummary) return;
    var s = state.lastSummary;
    fetch(api.practiceRecords(), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        duration_seconds: s.duration,
        percent_in_target: s.summary.percentInTarget,
        exercise: state.exercise || null,
        median_pitch_hz: s.summary.medianPitch,
        median_dispersion_hz: s.summary.medianDispersion,
        target_low: state.target.low,
        target_high: state.target.high,
      }),
    }).then(function (r) {
      if (!r.ok) throw new Error("save failed");
      setStatus("Saved to your practice log.");
      ui.summary.style.display = "none";
    }).catch(function (err) {
      console.warn("Practice save failed", err);
      setStatus("Couldn't save — try again.");
    });
  }

  // ── target band from the effective profile (the loop) ──────────────────────
  function loadTarget() {
    fetch(api.listSessions()).then(function (r) { return r.ok ? r.json() : null; }).then(function (data) {
      var t = data && data.targets && data.targets.pitch;
      if (t && t.low != null && t.high != null) {
        state.target = { low: t.low, high: t.high };
        ui.targetText.textContent = Math.round(t.low) + "–" + Math.round(t.high) + " Hz";
        updateBand();
      }
    }).catch(function (err) { console.warn("Practice target load failed; using default band.", err); });
  }

  function loadExercises() {
    if (!api.listExercises) return;
    fetch(api.listExercises()).then(function (r) { return r.ok ? r.json() : null; }).then(function (data) {
      (data && data.items ? data.items : []).forEach(function (ex) {
        state.exercisesById[ex.id] = ex;
        ui.exerciseSelect.appendChild(el("option", { text: ex.title, attrs: { value: ex.id } }));
      });
    }).catch(function (err) { console.warn("Practice exercise list failed; free practice only.", err); });
  }

  // ── activation ─────────────────────────────────────────────────────────────
  var booted = false;
  function activate() {
    if (!ui.hz) build();
    updateBand();
    loadTarget(); // refresh each visit in case the band was edited in Settings
    if (!booted) { booted = true; loadExercises(); }
  }
  function isActive() { return (window.location.hash || "").replace(/^#/, "") === "practice"; }
  window.addEventListener("hashchange", function () { if (isActive()) activate(); });
  if (isActive()) activate();

  window.VocalAnalyzerPractice = { activate: activate };
})();
