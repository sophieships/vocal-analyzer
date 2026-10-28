/*
 * The transport: Start/Stop's circle state, the tab bar and Running header it swaps in, Stop and the reset after a take, the session panel's
 * wipe between takes, the switch between the gauges and the recap, and the take's segment controls.
 */
import { application } from '../application/bootstrap';
import { prefs as P } from '../prefs';
import { confirmRuntimeDownload } from '../runtime-consent';
import { errorMessage } from '../shared/dom-helpers';
import { shell } from '../shell';
import { takeActivity } from '../take-activity';
import { savedFeedbackMode } from './feedback-fading';
import { renderTargetAside } from './goal-bands';
import { updateBands } from './live-gauges';
import { registry } from './registry';
import { renderSessionHeader, renderSessionPlan } from './session-ladder';
import type { PracticeSurface } from './surface';
import { copyExposure } from './take-context';
import type { PracticeUI } from './types';

export function showRecap(surface: PracticeSurface) {
  const { state, ui } = surface;
  ui.gaugePanel.style.display = "none";
  ui.savedNote.style.display = "none";
  ui.recapPanel.style.display = "";
  ui.main.setAttribute("data-recap", "");
  renderSessionPlan(state, ui); // the rail locks while the recap decision pends
  syncTransport(surface);
}

export function showGauges(surface: PracticeSurface) {
  const { state, ui } = surface;
  ui.recapPanel.style.display = "none";
  ui.main.removeAttribute("data-recap");
  ui.gaugePanel.style.display = "";
  syncTransport(surface);
  renderSessionPlan(state, ui); // re-render the rail with the current lock state
}

// The transport circle reads Stop while a take runs and Start otherwise. It is disabled while a
// take starts up (Start clicked, no server ack yet), while Stop finishes, and while a recap
// pends: the recap holds one decision (Save or Discard), and a Start mid-decision would abandon
// the unsaved take and strand its held job. On phones the transport takes the tab bar's place
// from Start until the recap resolves; the Running header shows on #practice while a take runs.
export function syncTransport(surface: PracticeSurface) {
  const { state, ui } = surface;
  var btn = ui.transportBtn;
  ui.transport.setRunning(state.running);
  var recapPending = !state.running && !!state.lastSummary;
  btn.disabled = state.finishing || state.starting || recapPending || (!state.running && registry.transportLocked(state));
  btn.title = recapPending ? "Save or discard the finished take first" : "";
  var live = state.running || state.starting;
  if (live) ui.main.setAttribute("data-take", "live");
  else ui.main.removeAttribute("data-take");
  var docked = live || state.finishing || recapPending;
  ui.transport.root.toggleAttribute("data-docked", docked);
  shell.setTransport(docked);
  // A guided take's Running header is the session header, which opens the session sheet.
  var guided = !!state.sessionMachine && !state.sessionMachine.view().free;
  if (state.running) ui.runningHeader.setExercise(state.takeDefinition?.title ?? "Free practice");
  renderSessionHeader(state, ui);
  shell.setHeaderSlot(state.running && window.location.hash === "#practice"
    ? (guided ? ui.runningSessionHeader.root : ui.runningHeader.root) : null);
  takeActivity.set(state.running || state.starting);
  // The idle level runs only at Idle: not during a take, its finish, or a kept take's decision.
  surface.microphone.follow(!docked);
  surface.targetSketch.render();
  registry.call('onTransportSync', state);
}

// The circle reads Try again after the browser refused the microphone or a take heard no voice
// (the Design System's Action circle), on the tab bar on phones and in the transport on desktop.
export function setStartLabel(surface: PracticeSurface, label: 'Start' | 'Try again') {
  const { ui } = surface;
  ui.startCircle = { ...ui.startCircle, label };
  shell.setActionCircle(ui.startCircle);
  ui.transport.setIdleLabel(label);
}

// Wipe one take's story off the session panel: tallies, samples, trace, and
// the aside's cells all back to their idle "—" state. Runs when a take
// starts (a fresh story) AND when the recap resolves — a discarded take's
// numbers must not keep narrating "this session", and a saved take's live
// in the practice log and the saved note, not on the panel.
export function clearSessionPanel(surface: PracticeSurface) {
  const { state, ui, run, readouts } = surface;
  surface.figures.release();
  run.recapAudioArtifact?.release();
  run.recapAudioArtifact = null;
  ui.recapPlayer?.clear();
  state.pitchSamples = [];
  state.dispersionSamples = [];
  state.trace = [];
  state.resonanceTrace = [];
  state.heldJobId = null;
  state.startMs = 0;
  state.voiceStartMs = 0;
  state.stoppedAtMs = 0;
  state.levels = [];
  state.voicedS = 0;
  state.pitchScoredS = 0;
  state.inTargetS = 0;
  state.audioS = 0;
  state.clippedS = 0;
  state.selfRating = null;
  state.live = null;
  readouts.pitchDisplay.reset();
  readouts.pitchCenter.reset();
  readouts.dispersionDisplay.reset();
  readouts.voicingGate.reset();
  // The take's story is over: thaw the scoring bands and redraw the arcs
  // and aside from the live profile pair (they may have moved while the
  // take held its frozen ones). startTake() re-freezes right after this runs.
  run.takeGeneration++;
  state.take = null;
  run.takeSegmentMachine = null;
  if (run.sequenceControls) run.sequenceControls.hidden = true;
  state.feedbackMode = savedFeedbackMode(P.get());
  surface.fading.applyFeedbackMode();
  updateBands(state);
  renderTargetAside(state, ui);
  surface.slots.recapHeadline.replaceChildren();
  surface.slots.recapNumbers.replaceChildren();
  surface.slots.recapAfterNumbers.replaceChildren();
  surface.slots.recapDecision.replaceChildren();
  registry.call('onReset', state);
}

// Practice's question before it downloads the analysis runtime; `verb` names
// the action on the agree button.
export function confirmPracticeDownload(ui: PracticeUI, verb: string) {
  return confirmRuntimeDownload("practice", function (notice) { ui.main.prepend(notice); }, verb);
}

export function persistExposure(surface: PracticeSurface) {
  const { state, run } = surface;
  if (!state.take) return;
  if (run.takeSegmentMachine) copyExposure(state.take, run.takeSegmentMachine);
  if (run.takeWriter) {
    void run.takeWriter.update({ context: state.take }).catch(error => surface.setStatus(errorMessage(error)));
  }
  surface.fading.applyFeedbackMode();
}

export function segmentAction(surface: PracticeSurface, action: 'next' | 'previous' | 'finish') {
  const { state, run } = surface;
  if (!run.takeSegmentMachine || !state.client || !state.running) return;
  run.takeSegmentMachine[action](state.client.captureClock.now());
  persistExposure(surface);
}

export function stop(surface: PracticeSurface) {
  const { state } = surface;
  // The `finishing` guard makes Stop single-shot: the server round trip
  // runs seconds, and a second impatient click used to re-run this body —
  // un-freezing the stoppedAtMs snapshot (inflating the recap and the
  // saved duration by the wait) and sending a duplicate stop control frame.
  if (!state.running || state.finishing || !state.client) return;
  // Finish with `stop`: the server writes the durable WAV into a held job
  // (analysis deferred — finalize: hold was declared at start) so the Save
  // decision can run the same full analysis an upload gets. Discard deletes
  // the held job; nothing persists without an explicit Save.
  state.finishing = true;
  surface.figures.hold();
  syncTransport(surface);
  // Freeze the session length at the click, not after the server round
  // trip, so the recap doesn't inflate by the teardown latency.
  state.stoppedAtMs = Date.now();
  surface.setStatus("Finishing…");
  state.client.stop();
}

export function resetTransport(surface: PracticeSurface, msg: string) {
  const { state, ui, run, readouts } = surface;
  state.running = false;
  state.starting = false;
  state.finishing = false;
  state.cancelStartup = false;
  state.client = null;
  state.feedbackMode = savedFeedbackMode(P.get());
  surface.fading.applyFeedbackMode();
  // Drop the live render snapshot so a rAF frame queued before Stop (or a
  // stale one surviving into the next take) can never repaint old data —
  // renderLive's guard then holds by invariant, not timing.
  state.live = null;
  surface.library.reloadDeferred();
  // Failure paths end here without a recap: thaw the frozen bands so the
  // idle gauges follow the profile again. While a recap pends the freeze
  // stays — its cells still narrate the bands the take was scored against
  // — and clearSessionPanel thaws when the decision resolves.
  if (!state.lastSummary) {
    run.takeGeneration++;
    state.take = null;
    state.feedbackMode = savedFeedbackMode(P.get());
    surface.fading.applyFeedbackMode();
    updateBands(state);
    renderTargetAside(state, ui);
  }
  ui.exerciseSelect.disabled = false;
  readouts.pitchDisplay.reset();
  readouts.pitchCenter.reset();
  readouts.dispersionDisplay.reset();
  readouts.voicingGate.reset();
  // The next take announces from scratch rather than deduping against this take's final reading.
  surface.figures.idleGauges();
  // Failure paths (a startup error, a too-short take) end here without a
  // recap; the rail must unlock again. Recap paths re-lock via showRecap.
  if (!state.lastSummary) registry.call('onReset', state);
  syncTransport(surface);
  renderSessionPlan(state, ui);
  surface.setStatus(msg || "Ready");
}

// Delete a held take's WAV/job. On failure the job lingers until the
// server watchdog reaps it — log loudly, never block the next take.
export function deleteHeldJob(jobId: string) {
  application.deleteSession(jobId).catch(function (err) {
    console.error("Practice discard failed to delete the held take", err);
  });
}
