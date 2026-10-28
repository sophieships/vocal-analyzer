/*
 * The live feed: each realtime packet folded into the take's tallies, trace and steadied readouts,
 * and the coalesced paint of the cockpit from them.
 */
import type { Contracts } from '../application/contracts';
import * as L from '../practice-logic';
import { setClass, setText } from '../shared/dom-helpers';
import { ingestExerciseScore, renderExerciseContour } from './exercise-contour';
import { pitchReading, takeBands } from './goal-bands';
import { announceReadout, liveOpts, rollingOpts, TRACE_LEN } from './live-gauges';
import { registry } from './registry';
import type { LiveReadouts, PracticeSurface } from './surface';
import { copyExposure } from './take-context';
import { persistExposure } from './transport';
import type { PracticeState } from './types';

var STATE_INK = { in: "var(--mint-ink)", near: "var(--amber-ink)", out: "var(--azure)" };

export function clock(seconds: number) {
  var s = Math.max(0, Math.round(seconds));
  return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
}

export function createLiveReadouts(state: PracticeState): LiveReadouts {
  // Steadied readouts (practice-logic.ts): hold across the unvoiced gaps
  // inside normal speech, pace the numeral/state so it stays readable, but
  // keep per-frame `raw` for the marker position so scales keep their instant
  // feel. stateFor reads the bands at call time through takeBands(), so band
  // edits apply between takes without rebuilding the reducers while a live
  // take keeps its frozen pair. Both reducers always run — the trace colour
  // and the summary stay correct even when a gauge is hidden.
  var pitchDisplay = L.createFeedbackDisplay({
    holdMs: 600,
    refreshMs: 150,
    // No band targeted → no verdict (the gauge's pill says "no band").
    stateFor: function (v) {
      var reading = pitchReading(state, v);
      return reading.state === "none" ? null : reading.state;
    },
  });
  // A faint "centre" marker alongside the live pitch needle: the running median
  // speaking pitch over the last ~4 s. Pitch is a gesture — the needle must stay
  // live to show contour — but the training outcome is where the median sits,
  // not whether every syllable is in the target band; this marks that central tendency
  // without flattening the contour. Reset with the other reducers per take.
  var pitchCenter = L.createRollingEstimate({ maxAgeMs: 4000, minSamples: 5 });
  // Resonance is a *posture* you hold, not a gesture you modulate, and the live
  // LPC dispersion estimate is sparse and low-confidence — chasing its per-frame
  // value invites correcting artifacts. So the gauge shows a recency-bounded
  // rolling median (where the last few seconds of voiced sound actually sat)
  // with an inter-quartile uncertainty band, not a twitchy needle. maxAgeMs ~3 s
  // rejects the jitter; a deliberate shift crosses the median once recent
  // samples outweigh the aging ones (~1.5 s of voicing) and fully settles over
  // the window. minSamples holds the readout behind a "stabilizing" state. The
  // gauge draws no target band and gives no verdict: the live estimator is not
  // yet comparable to the offline target band (#561, #662).
  var dispersionDisplay = L.createRollingEstimate({ maxAgeMs: 3000, minSamples: 5 });
  // Voicing-onset gate shared by every packet consumer (trace, tallies,
  // displays, summary samples): the first voiced frame after silence is junk
  // more often than signal. Reset with the other reducers per take.
  var voicingGate = L.createVoicingGate(2);
  return { pitchDisplay, pitchCenter, dispersionDisplay, voicingGate };
}

// Ingest one packet's DATA every time (trace, tallies, rolling estimates,
// samples) — that must never be dropped — then request a single coalesced
// paint. The server batches a drain's packets into one WS frame that
// realtime-client fans back out into N synchronous handlePacket calls in one
// tick (worst on backpressure recovery); the heavy DOM/SVG paint (gauges + the
// up-to-400-point trace path) then only needs to run once, for the latest
// state, instead of N times with only the last visible (M9). All of this
// packet's data is folded into state below, so the coalesced frame still
// reflects every packet in the batch — only the redundant paints are dropped.
export function handlePacket(surface: PracticeSurface, packet: Contracts["RealtimePacket"]) {
  const { state, run, readouts } = surface;
  var frame = packet.frame;
  var resonance = (packet && packet.resonance) || null;
  var nowMs = Date.now();
  // Onset-gated voicing: the first voiced packet after silence straddles
  // the onset and its F0 is routinely garbage — every consumer below
  // (trace, tallies, displays, summary samples) sees the gated verdict so
  // the junk frame never lands anywhere. See createVoicingGate for the
  // perceptual budget.
  var voiced = readouts.voicingGate.accept(!!frame.voiced);
  var voicedF0 = voiced && frame.f0_hz != null ? frame.f0_hz : null;
  var pitchAmbiguous = L.pitchAmbiguous(frame);
  var scoredPitchF0 = !pitchAmbiguous ? voicedF0 : null;
  // The realtime resonance estimate serializes as `formant_dispersion_hz`
  // (RealtimeResonanceEstimate.to_dict).
  var disp = resonance?.formant_dispersion_hz ?? null;

  // One trace slot per packet. Silence and pitch-ambiguous frames both show
  // as gaps, while the fixed slot cadence keeps the last-8-seconds axis true.
  state.trace.push(scoredPitchF0);
  if (state.trace.length > TRACE_LEN) state.trace.shift();
  var frameS = frame.duration_s != null ? frame.duration_s : 0.02;
  // Pitch dwell is per eligible voiced frame — ambiguous contextual holds
  // are omitted from both numerator and denominator.
  // No band targeted → no dwell tally. The tally scores against the take's
  // frozen band (takeBands), never the live profile band a mid-take refresh
  // may have moved.
  var scoringBands = takeBands(state);
  if (voiced) {
    state.voicedS += frameS;
  }
  state.audioS += frameS;
  if (packet && packet.input) state.clippedS += packet.input.clipping_fraction * frameS;
  if (scoredPitchF0 != null) {
    state.pitchScoredS += frameS;
    if (
      scoringBands.target &&
      L.liveState(scoredPitchF0, scoringBands.target) === "in"
    ) {
      state.inTargetS += frameS;
    }
  }
  if (disp != null) state.dispersionSamples.push(disp);

  // Both displays advance on every packet (trace colour + summary stay
  // correct even when a gauge is hidden); visible gauges render from them.
  var pitchView = readouts.pitchDisplay.update(nowMs, voicedF0);
  var centerView = readouts.pitchCenter.update(nowMs, scoredPitchF0);
  var dispView = readouts.dispersionDisplay.update(nowMs, disp);
  state.resonanceTrace.push(dispView.phase === "idle" ? null : dispView.value);
  if (state.resonanceTrace.length > TRACE_LEN) state.resonanceTrace.shift();
  if (scoredPitchF0 != null) state.pitchSamples.push(scoredPitchF0);
  // Contour accumulation is also per packet (packet.exercise =
  // ExerciseFrameScore): every frame's verdict and observed point must be
  // counted, or a batched drain would undercount the on-contour %. The
  // contour PAINT rides the coalesced renderLive below.
  if (packet && packet.exercise) ingestExerciseScore(state.contour, packet.exercise, scoredPitchF0 != null);

  // Snapshot the per-packet render inputs; renderLive paints from this plus the
  // accumulated session state. The realtime frame carries rms_dbfs (level_dbfs
  // never existed — the old fallback chain read a phantom field first).
  state.live = {
    pitchView: pitchView,
    centerView: centerView,
    dispView: dispView,
    level: L.levelLabel(frame.rms_dbfs ?? null),
    levelFillPct: (L.levelFraction(frame.rms_dbfs ?? null) * 100).toFixed(0),
    clipping: packet && packet.input ? packet.input.clipping_fraction : null,
    // The trace colour tracks the last packet's pitch state (null in silence).
    traceColor: scoredPitchF0 != null && pitchView.state ? STATE_INK[pitchView.state] : null,
  };
  let segmentIndex: number | null = null;
  if (run.takeSegmentMachine) {
    const before = JSON.stringify(run.takeSegmentMachine.intervals());
    run.takeSegmentMachine.onFrame(frame, packet.exercise ?? null, voiced);
    const interval = run.takeSegmentMachine.attribute(frame);
    if (interval) {
      const sequence = state.takeDefinition!.sequences!.find(sequence => sequence.id === interval.sequence_id)!;
      segmentIndex = sequence.segments.findIndex(segment => segment.id === interval.segment_id);
    }
    if (state.take) copyExposure(state.take, run.takeSegmentMachine);
    if (before !== JSON.stringify(run.takeSegmentMachine.intervals())) persistExposure(surface);
  }
  registry.call('onPacket', packet.exercise, voiced, frameS, state.take, state, frame, segmentIndex);
  scheduleLiveRender(surface);
}

// Paint the live cockpit from the latest packet snapshot (state.live) plus the
// accumulated session state. Coalesced to one call per animation frame by
// scheduleLiveRender, so a batch of packets repaints the gauges + trace once.
// A frame queued just before Stop is dropped: resetTransport clears running
// and has already painted the idle state, which a stray paint must not undo.
export function renderLive(surface: PracticeSurface) {
  const { state, ui } = surface;
  const live = state.live;
  if (!live || !state.running || surface.figures.held()) return;
  // The clock and the voiced tally are session facts, not voicing facts —
  // tick them so silence doesn't freeze the readout.
  setText(ui.durationText, state.startMs ? clock((Date.now() - state.startMs) / 1000) : "0:00");
  var elapsedS = state.startMs ? (Date.now() - state.startMs) / 1000 : 0;
  var voicedPct = L.voicedPercent(state.voicedS, elapsedS);
  setText(ui.voicedText, voicedPct == null ? "—" : String(Math.round(voicedPct)));
  setText(ui.levelBarText, "· " + live.level.text);
  setClass(ui.levelBarText, live.level.quiet ? "" : "mono");
  var levelWidth = live.levelFillPct + "%";
  if (ui.levelFill.style.width !== levelWidth) ui.levelFill.style.width = levelWidth;
  setText(ui.clipText, live.clipping != null && live.clipping > 0
    ? "clipping " + (live.clipping * 100).toFixed(1) + "%"
    : "no clipping");
  var nowMs = Date.now();
  state.gauges.forEach(function (g) {
    var o = g.def.key === "f0" ? liveOpts(live.pitchView, live.centerView) : rollingOpts(live.dispView);
    g.render(o);
    announceReadout(state, g, o, nowMs);
  });
  surface.figures.renderSessionStats();
  // Contour paint from the per-packet tally (ingestExerciseScore); a no-op
  // unless a drill/phrase contour is armed for this exercise.
  renderExerciseContour(state.contour, ui);
  surface.figures.renderTrace(live.traceColor);
  registry.call('onRenderLive', state);
}

// One shared coalescer: rAF in the browser (and the jsdom harness), synchronous
// when requestAnimationFrame is absent so behaviour is identical, uncoalesced.
var scheduleLiveRender = L.createFrameScheduler<PracticeSurface>(
  (typeof window !== "undefined" && typeof window.requestAnimationFrame === "function")
    ? window.requestAnimationFrame.bind(window)
    : null,
  renderLive
);
