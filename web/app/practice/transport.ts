/*
 * The transport: Start/Stop's circle state, the tab bar and Running header it swaps out and in, Stop and the reset after a take, the session panel's
 * wipe between takes, the switch between the gauges and the recap, and the take's segment controls.
 */
import { application } from '../application/bootstrap';
import { placeSheetNotice } from '../components/sheet';
import { prefs as P } from '../prefs';
import { selectedExercise } from './reading-passage';
import { confirmRuntimeDownload } from '../runtime-consent';
import { setControlLocked } from '../shared/control-lock';
import { errorMessage } from '../shared/dom-helpers';
import { shell } from '../shell';
import { savedFeedbackMode } from './feedback-fading';
import { renderGoalBand } from './goal-bands';
import { updateBands } from './live-gauges';
import { registry } from './registry';
import { savedAnalysisPending } from './saved-analysis';
import { renderSessionHeader, renderSessionPlan } from './session-ladder';
import type { PracticeSurface } from './surface';
import { copyExposure, segmentMachine } from './take-context';
import { recapPending, takeBusy, takeKind, takeLive } from './take-machine';
import { syncTransportStatus } from './transport-status';
import { syncTakeSettings } from './take-settings';
import type { PracticeUI } from './types';

/** True when focus is on no control: on nothing, or on the page as a whole. */
export function focusOnPage() {
  const active = document.activeElement;
  return active === document.body || active?.id === 'practice-view';
}

// Esc ends a take from anywhere on the page. Focus on nothing, or on a control that leaves with the
// gauges, goes to Save and analyze; focus on anything still showing stays there.
export function showRecap(surface: PracticeSurface) {
  const { state, ui } = surface;
  const active = document.activeElement;
  const unplaced = focusOnPage() || ui.gaugePanel.contains(active);
  ui.gaugePanel.style.display = 'none';
  ui.recapPanel.style.display = '';
  ui.main.setAttribute('data-recap', '');
  renderSessionPlan(state, ui); // the rail locks while the recap decision pends
  syncTransport(surface);
  if (unplaced) ui.saveBtn.focus({ preventScroll: true });
}

// The recap's controls leave with it, so focus on one of them goes to the page. It does not go to
// the circle, where a second press of Enter on Save would start a take.
export function showGauges(surface: PracticeSurface) {
  const { state, ui } = surface;
  const active = document.activeElement;
  const leaving = [ui.recapPanel, ui.saveBtn, ui.discardBtn].some((node) => node.contains(active));
  ui.recapPanel.style.display = 'none';
  ui.main.removeAttribute('data-recap');
  ui.gaugePanel.style.display = '';
  syncTransport(surface);
  renderSessionPlan(state, ui); // re-render the rail with the current lock state
  if (!leaving) return;
  const page = document.getElementById('practice-view');
  page?.setAttribute('tabindex', '-1');
  page?.focus({ preventScroll: true });
}

// The transport circle reads Stop while a take runs and Start otherwise. It stays focusable
// while unavailable so a keyboard press keeps its place through startup and Stop. On phones the
// transport takes the tab bar's place from Start until the recap resolves. The sidebar collapses
// from Start until Stop, and the Running header shows on #practice while a take runs.
export function syncTransport(surface: PracticeSurface) {
  const { state, ui } = surface;
  const btn = ui.transportBtn;
  const kind = takeKind(state),
    running = takeLive(state),
    deciding = recapPending(state);
  ui.transport.setRunning(running);
  if (kind !== 'running') {
    ui.contrast.root.hidden = true;
    ui.guardrail.hidden = true;
  }
  setControlLocked(
    btn,
    ['starting', 'stopping', 'recap'].includes(kind) ||
      (!running && (savedAnalysisPending() || registry.transportLocked(state)))
  );
  btn.title = deciding ? 'Save or discard the finished take first' : '';
  const live = running || kind === 'starting';
  if (live) ui.main.setAttribute('data-take', 'live');
  else ui.main.removeAttribute('data-take');
  const docked = live || deciding;
  ui.transport.root.toggleAttribute('data-docked', docked);
  // The recap's Discard and Save take the circle's and the right end's place while the recap shows;
  // an interruption notice before it carries its own actions.
  ui.transport.root.toggleAttribute('data-recap', deciding && ui.main.hasAttribute('data-recap'));
  shell.setTransport(docked, live);
  // A guided take's Running header is the session header, which opens the session sheet.
  const guided = !!state.sessionMachine && !state.sessionMachine.view().free;
  if (running) ui.runningHeader.setExercise(state.takeDefinition?.title ?? 'Free practice');
  renderSessionHeader(state, ui);
  shell.setHeaderSlot(
    running && window.location.hash === '#practice'
      ? guided
        ? ui.runningSessionHeader.root
        : ui.runningHeader.root
      : null
  );
  // The idle level runs only at Idle: not during a take, its finish, or a kept take's decision.
  surface.microphone.follow(!docked);
  syncTransportStatus(surface);
  syncTakeSettings(surface);
  registry.call('onTransportSync', state);
}

// The circle reads Try again after the browser refused the microphone or a take heard no voice
// (the Design System's Action circle), in the transport at every width; the microphone's problem
// comes and goes with it, so the transport's ends say so.
export function setStartLabel(surface: PracticeSurface, label: 'Start' | 'Try again') {
  surface.ui.transport.setIdleLabel(label);
  syncTransportStatus(surface);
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
  ui.closeComparison?.();
  ui.closeComparison = undefined;
  ui.recapPlayer?.clear();
  state.sibilants = null;
  state.audibleSibilantS = 0;
  state.pitchSamples = [];
  state.dispersionSamples = [];
  state.trace = [];
  state.resonanceTrace = [];
  state.takeTrace = [];
  state.startMs = 0;
  state.voiceStartMs = 0;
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
  state.contrast = null;
  run.takeSegmentMachine = run.takeExposure = null;
  if (run.sequenceControls) run.sequenceControls.hidden = true;
  state.feedbackMode = savedFeedbackMode(P.get());
  surface.fading.applyFeedbackMode();
  updateBands(state);
  renderGoalBand(state, ui);
  surface.slots.recapHeadline.replaceChildren();
  surface.slots.recapNumbers.replaceChildren();
  surface.slots.recapAfterNumbers.replaceChildren();
  surface.slots.recapDecision.replaceChildren();
  registry.call('onReset', state);
}

export function confirmPracticeDownload(ui: PracticeUI, signal?: AbortSignal) {
  return confirmRuntimeDownload(function (notice) {
    ui.noticeSlot.prepend(notice);
    placeSheetNotice(notice);
  }, signal);
}

export function persistExposure(surface: PracticeSurface) {
  const { state, run } = surface;
  if (!state.take) return;
  if (run.takeExposure) copyExposure(state.take, run.takeExposure);
  if (run.takeWriter) {
    void run.takeWriter
      .update({ context: state.take })
      .catch((error) => surface.setStatus(errorMessage(error)));
  }
  surface.fading.applyFeedbackMode();
}

export function segmentAction(surface: PracticeSurface, action: 'next' | 'previous' | 'finish') {
  const { state, run } = surface;
  if (takeKind(state) === 'running' && run.takeSegmentMachine && state.liveTake) {
    run.takeSegmentMachine[action](state.liveTake.client.captureClock.now());
    persistExposure(surface);
  } else if (!takeBusy(state) && !recapPending(state) && action !== 'finish') {
    const exercise = selectedExercise(state, P.get()?.reading_passage);
    segmentMachine(exercise, { cursors: state.segmentCursors }, state.sequenceId).machine?.[action](
      0
    );
  } else return;
  registry.call('onSegmentChange', state);
}

// Stop is single-shot: only a running take stops (take-machine.ts), and the session length freezes
// at the click, not after the server round trip, so the recap does not inflate by the teardown.
export function stop(surface: PracticeSurface, switchToFreePractice?: true) {
  surface.state.liveTake?.machine.dispatch({
    type: 'stop',
    atMs: Date.now(),
    switchToFreePractice,
  });
}

export function resetTransport(surface: PracticeSurface, msg: string) {
  const { state, ui, run, readouts } = surface;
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
    renderGoalBand(state, ui);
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
  // syncTransport wrote Ready's own caption; a message replaces it until the next state change.
  if (msg && msg !== 'Ready') surface.setStatus(msg);
}

// Delete a held take's WAV/job. On failure the job lingers until the
// server watchdog reaps it — log loudly, never block the next take.
export function deleteHeldJob(jobId: string) {
  application.deleteSession(jobId).catch(function (err) {
    console.error('Practice discard failed to delete the held take', err);
  });
}
