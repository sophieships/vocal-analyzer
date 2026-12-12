/*
 * The live feed: each realtime packet folded into the take's tallies, trace and steadied readouts,
 * and the coalesced paint of the cockpit from them.
 */
import type { Contracts } from '../application/contracts';
import * as L from '../practice-logic';
import { pitchDrift } from './contrast';
import { ingestExerciseScore, renderExerciseContour } from './exercise-contour';
import { pitchReading, takeBands } from './goal-bands';
import { announceReadout, liveOpts, rollingOpts, TRACE_LEN } from './live-gauges';
import { registry } from './registry';
import { renderSessionHeader } from './session-ladder';
import type { LiveReadouts, PracticeSurface } from './surface';
import { copyExposure } from './take-context';
import { persistExposure } from './transport';
import { syncTransportStatus } from './transport-status';
import type { PracticeState } from './types';
import { takeLive } from './take-machine';

export function createLiveReadouts(state: PracticeState): LiveReadouts {
  // Steadied readouts (practice-logic.ts): hold across the unvoiced gaps
  // inside normal speech, smooth the numeral/state over 150 ms (the gauge sets
  // the rate the number changes at, live-gauge.ts NUMBER_MIN_MS), but
  // keep per-frame `raw` for the marker position so scales keep their instant
  // feel. stateFor reads the bands at call time through takeBands(), so band
  // edits apply between takes without rebuilding the reducers while a live
  // take keeps its frozen pair. Both reducers always run — the trace color
  // and the summary stay correct even when a gauge is hidden.
  const pitchDisplay = L.createFeedbackDisplay({
    holdMs: 600,
    refreshMs: 150,
    // No band targeted → no verdict (the gauge's pill says "no band").
    stateFor: function (v) {
      const reading = pitchReading(state, v);
      return reading.state === 'none' ? null : reading.state;
    },
  });
  // A faint "center" marker alongside the live pitch needle: the running median
  // speaking pitch over the last ~4 s. Pitch is a gesture — the needle must stay
  // live to show contour — but the training outcome is where the median sits,
  // not whether every syllable is in the target band; this marks that central tendency
  // without flattening the contour. Reset with the other reducers per take.
  const pitchCenter = L.createRollingEstimate({ maxAgeMs: 4000, minSamples: 5 });
  // Resonance is a *posture* you hold, not a gesture you modulate, and the live
  // LPC dispersion estimate is sparse and low-confidence — chasing its per-frame
  // value invites correcting artifacts. So the gauge shows a recency-bounded
  // rolling median (where the last few seconds of voiced sound actually sat)
  // with an inter-quartile uncertainty band, not a twitchy needle. maxAgeMs ~3 s
  // rejects the jitter; a deliberate shift crosses the median once recent
  // samples outweigh the aging ones (~1.5 s of voicing) and fully settles over
  // the window. minSamples holds the readout behind a "stabilizing" state. The
  // gauge draws no target band and gives no verdict: the live estimator is not
  // yet comparable to the offline target band.
  const dispersionDisplay = L.createRollingEstimate({ maxAgeMs: 3000, minSamples: 5 });
  // Voicing-onset gate shared by every packet consumer (trace, tallies,
  // displays, summary samples): the first voiced frame after silence is junk
  // more often than signal. Reset with the other reducers per take.
  const voicingGate = L.createVoicingGate(2);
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
export function handlePacket(surface: PracticeSurface, packet: Contracts['RealtimePacket']) {
  const { state, run, readouts } = surface;
  const frame = packet.frame;
  const resonance = (packet && packet.resonance) || null;
  const nowMs = Date.now();
  // Onset-gated voicing: the first voiced packet after silence straddles
  // the onset and its F0 is routinely garbage — every consumer below
  // (trace, tallies, displays, summary samples) sees the gated verdict so
  // the junk frame never lands anywhere. See createVoicingGate for the
  // perceptual budget.
  const voiced = readouts.voicingGate.accept(!!frame.voiced);
  const voicedF0 = voiced && frame.f0_hz != null ? frame.f0_hz : null;
  const pitchAmbiguous = L.pitchAmbiguous(frame);
  const scoredPitchF0 = !pitchAmbiguous ? voicedF0 : null;
  // The realtime resonance estimate serializes as `formant_dispersion_hz`
  // (RealtimeResonanceEstimate.to_dict). It is a median over the server's
  // trailing 300 ms window, so it keeps arriving for a few hundred ms after
  // the voice stops; the same voicing gate drops it from silent frames.
  const disp = voiced ? (resonance?.formant_dispersion_hz ?? null) : null;

  // One trace slot per packet. Silence and pitch-ambiguous frames both show
  // as gaps, while the fixed slot cadence keeps the last-8-seconds axis true.
  state.trace.push(scoredPitchF0);
  if (state.trace.length > TRACE_LEN) state.trace.shift();
  state.takeTrace.push(scoredPitchF0);
  const frameS = frame.duration_s != null ? frame.duration_s : 0.02;
  const s = packet.sibilants;
  if (s?.center_of_gravity_hz != null) {
    if ((s.total_duration_s ?? 0) > (state.sibilants?.total_duration_s ?? 0)) state.sibilants = s;
    // The rolling detector uses relative power. Count only audible frames at the
    // live voicing floor, never the overlapping durations of successive windows.
    if (!frame.voiced && frame.rms_dbfs != null && frame.rms_dbfs >= -50)
      state.audibleSibilantS += frameS;
  }
  // Pitch dwell is per eligible voiced frame — ambiguous contextual holds
  // are omitted from both numerator and denominator.
  // No band targeted → no dwell tally. The tally scores against the take's
  // frozen band (takeBands), never the live profile band a mid-take refresh
  // may have moved.
  const scoringBands = takeBands(state);
  if (voiced) {
    state.voicedS += frameS;
    // The transport's clock starts at the first voiced frame (PRACTICE.md decision 8).
    if (!state.voiceStartMs) {
      state.voiceStartMs = nowMs;
      syncTransportStatus(surface); // Listening becomes Recording
    }
  }
  state.audioS += frameS;
  if (packet && packet.input) state.clippedS += packet.input.clipping_fraction * frameS;
  if (scoredPitchF0 != null) {
    state.pitchScoredS += frameS;
    if (scoringBands.target && L.liveState(scoredPitchF0, scoringBands.target) === 'in') {
      state.inTargetS += frameS;
    }
  }
  if (disp != null) state.dispersionSamples.push(disp);

  // Both displays advance on every packet (trace color + summary stay
  // correct even when a gauge is hidden); visible gauges render from them.
  const pitchView = readouts.pitchDisplay.update(nowMs, voicedF0);
  const centerView = readouts.pitchCenter.update(nowMs, scoredPitchF0);
  // The resonance window spans the take's last 3 s of voiced time, so a silent
  // frame neither adds a sample nor ages one out: through silence the median
  // stays where the voice left it. The readout fades on the pitch readout's
  // schedule, once the voice has been gone longer than its hold.
  const dispView = readouts.dispersionDisplay.update(state.voicedS * 1000, disp);
  const dispShown = pitchView.phase === 'idle' ? { ...dispView, phase: 'idle' } : dispView;
  // The trace draws the rolling median only while the voice sounds, so a
  // silent stretch is a gap like the pitch trace's, not the held median.
  state.resonanceTrace.push(voiced && dispView.phase !== 'idle' ? dispView.value : null);
  if (state.resonanceTrace.length > TRACE_LEN) state.resonanceTrace.shift();
  if (scoredPitchF0 != null) state.pitchSamples.push(scoredPitchF0);
  // Contour accumulation is also per packet (packet.exercise =
  // ExerciseFrameScore): every frame's verdict and observed point must be
  // counted, or a batched drain would undercount the on-contour %. The
  // contour PAINT rides the coalesced renderLive below.
  if (packet && packet.exercise)
    ingestExerciseScore(state.contour, packet.exercise, scoredPitchF0 != null);

  // Snapshot the per-packet render inputs; renderLive paints from this plus the
  // accumulated session state. The realtime frame carries rms_dbfs (level_dbfs
  // never existed — the old fallback chain read a phantom field first).
  state.live = {
    driftS: state.takeDefinition?.guardrail
      ? pitchDrift(state.live?.driftS ?? 0, frameS, scoredPitchF0, scoringBands.target)
      : 0,
    pitchView: pitchView,
    centerView: centerView,
    dispView: dispShown,
    resonanceScale: packet.resonance_scale ?? null,
    level: L.levelFraction(frame.rms_dbfs ?? null),
  };
  state.levels.push(state.live.level);
  let segmentIndex: number | null = null;
  if (run.takeSegmentMachine) {
    const before = JSON.stringify(run.takeSegmentMachine.intervals());
    run.takeSegmentMachine.onFrame(frame, packet.exercise ?? null, voiced);
    const interval = run.takeSegmentMachine.attribute(frame);
    if (interval) {
      const sequence = state.takeDefinition!.sequences!.find(
        (sequence) => sequence.id === interval.sequence_id
      )!;
      segmentIndex = sequence.segments.findIndex((segment) => segment.id === interval.segment_id);
      // Wait out the trailing resonance window after switching to B. Changing feedback
      // starts another exposure interval, but leaves the segment boundary intact.
      const overlapsA =
        segmentIndex === 1 && frame.timestamp_s < run.takeSegmentMachine.visitStart() + 0.3 - 1e-9;
      state.contrast?.add(segmentIndex, scoredPitchF0, overlapsA ? null : disp);
    }
    if (state.take) copyExposure(state.take, run.takeSegmentMachine);
    if (before !== JSON.stringify(run.takeSegmentMachine.intervals())) persistExposure(surface);
  }
  registry.call(
    'onPacket',
    packet.exercise,
    voiced,
    frameS,
    state.take,
    state,
    frame,
    segmentIndex
  );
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
  if (!live || !takeLive(state) || surface.figures.held()) return;
  // The clock is a session fact, not a voicing fact: it ticks through silence once the voice has
  // started. The time inside the band shows only in Guide, and only against a pitch band. A packet
  // carries audio from before it arrived, so the band's count can run ahead of the clock; it
  // never reads more than the clock.
  const nowMs = Date.now();
  const feedback = surface.fading.effectiveMode();
  const guide =
    !state.takeDefinition?.guardrail && feedback === 'guide' && !!takeBands(state).target;
  const quiet = live.driftS < 0.15 || feedback === 'blind';
  if (ui.guardrail.hidden !== quiet) ui.guardrail.hidden = quiet;
  const elapsedS = L.takeElapsedS(state.voiceStartMs, nowMs);
  ui.transport.render({
    elapsedS: state.voiceStartMs ? elapsedS : null,
    inBandS: guide && state.voiceStartMs ? Math.min(state.inTargetS, elapsedS) : null,
    level: live.level,
  });
  state.gauges.forEach(function (g) {
    if (feedback === 'blind' && state.takeDefinition?.guardrail) return;
    const o =
      g.def.key === 'f0' ? liveOpts(live.pitchView, live.centerView) : rollingOpts(live.dispView);
    g.render(o);
    announceReadout(state, g, o, nowMs);
  });
  // Contour paint from the per-packet tally (ingestExerciseScore); a no-op
  // unless a drill/phrase contour is armed for this exercise.
  renderExerciseContour(state.contour, ui);
  renderSessionHeader(state, ui, nowMs);
  registry.call('onRenderLive', state);
}

// One shared coalescer: rAF in the browser (and the jsdom harness), synchronous
// when requestAnimationFrame is absent so behavior is identical, uncoalesced.
const scheduleLiveRender = L.createFrameScheduler<PracticeSurface>(
  typeof window !== 'undefined' && typeof window.requestAnimationFrame === 'function'
    ? window.requestAnimationFrame.bind(window)
    : null,
  renderLive
);
