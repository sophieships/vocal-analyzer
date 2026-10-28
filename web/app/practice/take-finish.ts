/*
 * The end of a take: its summary and the record it saves, the recap's listen-back player and
 * numbers, and the recent practice records the recap compares against.
 */
import { application } from '../application/bootstrap';
import * as L from '../practice-logic';
import { clock } from '../recordings-format';
import * as SP from '../session-plan-logic';
import { errorMessage } from '../shared/dom-helpers';
import { heldRecapLock, holdLock } from '../shared/web-locks';
import { takeBands, takeLoadFailed } from './goal-bands';
import { recapNumbers } from './recap-numbers';
import { registry } from './registry';
import { activeStageKind, effectiveStageKind } from './session-ladder';
import type { PracticeSurface } from './surface';
import { persistExposure, resetTransport, showRecap, syncTransport } from './transport';
import type { Exercise, PracticeState, Recap } from './types';

export async function finishSession(surface: PracticeSurface, notice = "Stopped.") {
  const { state, run } = surface;
  run.endingFeedback = SP.resolveFeedbackMode(state.feedbackMode, effectiveStageKind(state), surface.fading.forcedFeedback()) || "guide";
  state.finishing = true;
  state.running = state.starting = false;
  surface.figures.hold();
  syncTransport(surface);
  surface.setStatus("Finishing…");
  if (run.takeSegmentMachine && state.client) run.takeSegmentMachine.onTakeEnd(state.client.captureClock.now(), !!state.stoppedAtMs);
  persistExposure(surface);
  registry.call('onTakeEnd', state.take, state);
  var endMs = state.stoppedAtMs || Date.now();
  var durationS = state.startMs ? (endMs - state.startMs) / 1000 : 0;
  // A null band (tracking-only profile) flows through: percentInTarget comes
  // back null and every banded readout below degrades to the medians. The
  // band is the take's frozen pair (takeBands) — the same one every packet
  // was tallied against — not whatever the profile says by Stop time.
  var takeExercise = state.take && state.takeDefinition;
  var takeTarget = takeExercise ? L.exerciseBand(takeExercise) : takeBands(state).target;
  var summary = L.summarize(
    state.pitchSamples,
    state.dispersionSamples,
    takeTarget ? takeTarget.low : null,
    takeTarget ? takeTarget.high : null
  );
  if (takeTarget && takeExercise && takeExercise.metric === "formant_dispersion_hz") {
    summary.percentInTarget = L.summarize(state.dispersionSamples, [], takeTarget.low, takeTarget.high).percentInTarget;
  }
  // Snapshot the exercise label now — resetTransport re-enables the select
  // while the recap is up, and a save must record what was practiced, not
  // whatever the dropdown says by the time Save is clicked. The record's
  // exercise field is a display label (PracticeRecordCreate), so store the
  // human title, not the library id the select carries.
  var exercise = state.take ? state.takeDefinition : (state.exercise ? state.exercisesById[state.exercise] : null);
  // Snapshot the guided-session context the take was practiced under, so Save
  // records what was actually done even though resetTransport re-enables the
  // controls (and a stage advance may move on) before Save is clicked.
  var stageKind = activeStageKind(state);
  state.lastSummary = {
    duration: durationS,
    summary: summary,
    exerciseTitle: exercise ? exercise.title : null,
    exerciseId: exercise ? exercise.id : null,
    exerciseAdherence: exercise ? L.onContourPercent(state.contour.within, state.contour.scored) : null,
    exerciseReason: exercise ? state.contour.reason : null,
    recordId: state.take!.record_id,
    heldJobId: state.heldJobId,
    // The band the take was actually scored against (or null for a
    // band-less take) — the frozen pair from Start, so neither a mid-take
    // refresh nor a Settings edit between Stop and Save can relabel the
    // record with a band the samples never saw.
    targetLow: takeTarget ? takeTarget.low : null,
    targetHigh: takeTarget ? takeTarget.high : null,
    // Guided-session metadata. stage_kind/plan_id are null in free practice;
    // feedback_mode always records the effective mode (fading works in free
    // practice too, so a free take honestly carries "guide"/"glance"/"blind").
    // The mode resolves against the EFFECTIVE stage kind — a manually picked
    // carryover exercise practices blind and must record blind — while the
    // recorded stage_kind stays the machine's (null outside the plan).
    feedbackMode: run.endingFeedback,
    stageKind: stageKind,
    // Plan attribution rides the stage: a free-practice take is not part of
    // the plan just because a plan exists today (the machine boots free, so
    // most takes are free) — recording plan_id with stage_kind null broke
    // the contract both fields document.
    planId: stageKind && state.plan ? state.plan.planId : null,
  };
  run.takePractice = registry.savePayload(state.take, state.lastSummary, summaryPayload(state.lastSummary));
  let writeError: unknown;
  if (run.takeWriter) {
    try { await run.takeWriter.update({ context: state.take!, practice: run.takePractice, ...(state.lastSummary.heldJobId ? { jobId: state.lastSummary.heldJobId } : {}) }); }
    catch (error) { writeError = error; }
  }
  state.heldJobId = null;
  run.endingFeedback = null;
  resetTransport(surface, writeError ? errorMessage(writeError) : notice);

  const recap = state.lastSummary;
  armRecapPlayer(surface, recap);
  fillRecap(surface, recap, takeExercise || null, durationS, summary, stageKind);
  showRecap(surface);
}

// Listen-back player: point it at the held take's audio, or hide it when
// there is no held job (a connection drop left no audio to review). A
// fresh recap re-arms the player; a load failure swaps in the gone-note.
function armRecapPlayer(surface: PracticeSurface, recap: Recap) {
  const { state, ui, run } = surface;
  run.recapAudioArtifact?.release();
  run.recapAudioArtifact = null;
  ui.recapAudio.removeAttribute("src");
  // Take recovery offers held takes that no recap holds (#805). Saving or discarding moves the
  // take out of held, so the lock is released only when the next recap replaces this one.
  void run.recapLock?.then(release => release?.());
  run.recapLock = recap.heldJobId && "locks" in navigator
    ? holdLock(navigator.locks, heldRecapLock(recap.heldJobId)).catch(error => {
      console.warn("Another tab may offer this take for recovery while its recap is open.", error);
      return null;
    })
    : null;
  if (recap.heldJobId) {
    ui.recapAudio.style.display = "";
    ui.recapAudioGone.style.display = "none";
    ui.recapPlayer.style.display = "";
    application.jobAudio(recap.heldJobId).then(artifact => {
      if (state.lastSummary !== recap) { artifact.release(); return; }
      run.recapAudioArtifact = artifact;
      ui.recapAudio.setAttribute("src", artifact.url);
    }).catch(error => {
      if (state.lastSummary !== recap) return;
      console.warn("Practice take audio could not load", error);
      ui.recapAudio.style.display = "none";
      ui.recapAudioGone.style.display = "";
    });
  } else {
    ui.recapPlayer.style.display = "none";
  }
}

// Fresh recap: the numbers, the headline's share in the band among them, wait for the ear.
function fillRecap(surface: PracticeSurface, recap: Recap, takeExercise: Exercise | null, durationS: number,
  summary: ReturnType<typeof L.summarize>, stageKind: ReturnType<typeof activeStageKind>) {
  const { state, ui } = surface;
  const numbers = recapNumbers(ui, state, recap, takeExercise || null, takeLoadFailed(state), clock(state.voicedS) ?? "0:00", takeBands(state));
  surface.decision.resetRatingGate((clock(durationS) ?? "0:00") + " practiced", numbers.share, numbers.render);
  var quality = L.takeQuality({
    durationS: durationS,
    voicedS: state.voicedS,
    clippingFraction: state.audioS > 0 ? state.clippedS / state.audioS : 0,
  });
  ui.takeQualityNote.textContent = quality.reason || "";
  ui.takeQualityNote.style.display = quality.reason ? "" : "none";
  // A session with no voiced audio is nothing worth logging — show the recap
  // but hide Save so an empty/aborted take can't enter the practice log.
  // Discard, then the only way on, becomes the primary action. A poor take
  // that had voice makes Try again the primary action and keeps Save.
  var voicedTake = summary.sampleCount > 0;
  var retryFirst = voicedTake && quality.kind !== "fine";
  ui.saveBtn.style.display = voicedTake ? "" : "none";
  ui.tryAgainBtn.style.display = retryFirst ? "" : "none";
  ui.saveBtn.classList.toggle("btn-amber", !retryFirst);
  ui.saveBtn.classList.toggle("btn-ghost", retryFirst);
  ui.discardBtn.classList.toggle("btn-amber", !voicedTake);
  ui.discardBtn.classList.toggle("btn-ghost", voicedTake);
  ui.saveBtn.disabled = false;
  ui.discardBtn.disabled = false;
  ui.tryAgainBtn.disabled = false;
  // The "moves you to the next stage" hint only applies inside a guided ladder.
  ui.saveHint.style.display = stageKind && summary.sampleCount > 0 ? "" : "none";
  ui.saveError.style.display = "none";
  for (const nodes of registry.collect('recapNodes', recap, state.take)) {
    surface.slots.recapHeadline.append(...(nodes?.headline || []));
    surface.slots.recapNumbers.append(...(nodes?.numbers || []));
    surface.slots.recapAfterNumbers.append(...(nodes?.afterNumbers || []));
  }
}


function summaryPayload(s: Recap) {
  return {
    duration_seconds: s.duration,
    target_low: s.summary.percentInTarget !== null ? s.targetLow : null,
    target_high: s.summary.percentInTarget !== null ? s.targetHigh : null,
    percent_in_target: s.summary.percentInTarget,
    exercise: s.exerciseTitle, exercise_id: s.exerciseId, exercise_adherence: s.exerciseAdherence,
    median_pitch_hz: s.summary.medianPitch, median_dispersion_hz: s.summary.medianDispersion,
    feedback_mode: s.feedbackMode, stage_kind: s.stageKind, plan_id: s.planId,
  };
}

// Load recent practice records so the recap can show a "vs your recent
// average" delta. Best-effort — a failure never blocks the surface — but
// tracked: the recap must render "couldn't load", not the factually wrong
// "your first take", to a user with history behind a failed fetch.
export function loadPracticeRecords(state: PracticeState) {
  return application.listPracticeRecords().then(function (data) {
    state.practiceRecords = (data && data.items) || [];
    state.practiceRecordsFailed = false;
    registry.call('onRecordsLoaded', state.practiceRecords, state);
  }).catch(function (err) {
    state.practiceRecordsFailed = true;
    console.warn("Practice records load failed; the recap says so instead of a delta.", err);
  });
}
