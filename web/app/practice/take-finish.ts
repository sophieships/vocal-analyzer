/*
 * The end of a take: its summary and the record it saves, the recap's listen-back player and
 * numbers, and the recent practice records the recap compares against.
 */
import { application } from '../application/bootstrap';
import * as L from '../practice-logic';
import * as SP from '../session-plan-logic';
import { errorMessage } from '../shared/dom-helpers';
import { heldRecapLock, holdLock } from '../shared/web-locks';
import { takeBands, takeLoadFailed } from './goal-bands';
import { endWithoutVoice, showInterruption } from './interruptions';
import { offerListening } from './listening';
import { recapNumbers } from './recap-numbers';
import { registry } from './registry';
import { activeStageKind, effectiveStageKind } from './session-ladder';
import type { PracticeSurface } from './surface';
import type { TakeState } from './take-machine';
import { persistExposure, resetTransport, showRecap, syncTransport } from './transport';
import { NOT_SAVED } from './transport-status';
import { takeLine } from './transport-status';
import type { Exercise, PracticeState, Recap } from './types';

// The recap's entry (take-machine.ts): a take that ended without Stop shows its interruption before
// the recap; one that heard no voice ends without a recap. `end.message` is for the status line
// once the take has ended, in place of the recap's "Not saved yet.".
export async function finishSession(
  surface: PracticeSurface,
  end: Extract<TakeState, { kind: 'recap' }>
) {
  const { state, ui, run } = surface;
  run.endingFeedback =
    SP.resolveFeedbackMode(
      state.feedbackMode,
      effectiveStageKind(state),
      surface.fading.forcedFeedback(true)
    ) || 'guide';
  surface.figures.hold();
  syncTransport(surface);
  surface.setStatus('Finishing…');
  if (run.takeExposure && state.liveTake)
    run.takeExposure.onTakeEnd(state.liveTake.client.captureClock.now(), end.stoppedAtMs !== null);
  persistExposure(surface);
  registry.call('onTakeEnd', state.take, state);
  const endMs = end.stoppedAtMs ?? Date.now();
  const durationS = state.startMs ? (endMs - state.startMs) / 1000 : 0;
  // A null band (tracking-only profile) flows through: percentInTarget comes
  // back null and every banded readout below degrades to the medians. The
  // band is the take's frozen pair (takeBands) — the same one every packet
  // was tallied against — not whatever the profile says by Stop time.
  const takeExercise = state.take && state.takeDefinition;
  const takeTarget = takeExercise ? L.exerciseBand(takeExercise) : takeBands(state).target;
  const summary = L.summarize(
    state.pitchSamples,
    state.dispersionSamples,
    takeTarget ? takeTarget.low : null,
    takeTarget ? takeTarget.high : null
  );
  if (takeTarget && takeExercise && takeExercise.metric === 'formant_dispersion_hz') {
    summary.percentInTarget = L.summarize(
      state.dispersionSamples,
      [],
      takeTarget.low,
      takeTarget.high
    ).percentInTarget;
  }
  // An unvoiced sibilant can be measurable without any pitch samples.
  if (!summary.sampleCount) summary.percentInTarget = null;
  // Snapshot the exercise label now — resetTransport re-enables the select
  // while the recap is up, and a save must record what was practiced, not
  // whatever the dropdown says by the time Save is clicked. The record's
  // exercise field is a display label (PracticeRecordCreate), so store the
  // human title, not the library id the select carries.
  const exercise = state.take
    ? state.takeDefinition
    : state.exercise
      ? state.exercisesById[state.exercise]
      : null;
  // Snapshot the guided-session context the take was practiced under, so Save
  // records what was actually done even though resetTransport re-enables the
  // controls (and a stage advance may move on) before Save is clicked.
  const stageKind = activeStageKind(state);
  state.lastSummary = {
    duration: durationS,
    summary: summary,
    exerciseTitle: exercise ? exercise.title : null,
    exerciseId: exercise ? exercise.id : null,
    exerciseAdherence: exercise
      ? L.onContourPercent(state.contour.within, state.contour.scored)
      : null,
    exerciseReason: exercise ? state.contour.reason : null,
    recordId: state.take!.record_id,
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
  run.takePractice = registry.savePayload(
    state.take,
    state.lastSummary,
    summaryPayload(state.lastSummary)
  );
  let writeError: unknown;
  if (run.takeWriter) {
    try {
      await run.takeWriter.update({
        context: state.take!,
        practice: run.takePractice,
        ...(end.heldJobId ? { jobId: end.heldJobId } : {}),
      });
    } catch (error) {
      writeError = error;
    }
  }
  run.endingFeedback = null;
  resetTransport(surface, writeError ? errorMessage(writeError) : end.message);
  const sibilantsOnly =
    summary.sampleCount === 0 &&
    (state.sibilants?.total_duration_s ?? 0) >= 0.1 &&
    state.audibleSibilantS >= 0.1;
  if (!summary.sampleCount && !sibilantsOnly) {
    await endWithoutVoice(surface);
    return;
  }

  const recap = state.lastSummary;
  armRecapPlayer(surface, recap, end.heldJobId);
  ui.saveHint.textContent = end.switchToFreePractice
    ? 'Save or discard this take to return to free practice.'
    : 'Saving moves you to the next stage.';
  ui.saveHint.style.display = stageKind ? '' : 'none';
  fillRecap(surface, recap, takeExercise || null, sibilantsOnly);
  if (end.interruption) showInterruption(surface, end.interruption);
  else {
    const transportFocused = document.activeElement === ui.transportBtn;
    showRecap(surface);
    if (end.switchToFreePractice) ui.recapPanel.focus();
    else if (transportFocused) ui.saveBtn.focus();
  }
}

// The save finished after the recap opened: the recap's player and the take log get its held job,
// and the status line drops the message the late save made untrue.
export function giveHeldJob(surface: PracticeSurface, jobId: string) {
  const { state, run } = surface;
  if (!state.lastSummary) return;
  armRecapPlayer(surface, state.lastSummary, jobId);
  surface.setStatus(NOT_SAVED);
  void run.takeWriter?.update({ jobId }).catch((error) => surface.setStatus(errorMessage(error)));
}

// Listen-back player: the take's length and levels, pointed at the held take's audio, or hidden
// when there is no held job (a connection drop left no audio to review). A fresh recap re-arms
// the player; a load failure says the audio is gone.
function armRecapPlayer(surface: PracticeSurface, recap: Recap, heldJobId: string | null) {
  const { state, ui, run } = surface;
  run.recapAudioArtifact?.release();
  run.recapAudioArtifact = null;
  ui.recapPlayer.setTake(recap.duration, state.levels);
  // Take recovery offers held takes that no recap holds. Saving or discarding moves the
  // take out of held, so the lock is released only when the next recap replaces this one.
  void run.recapLock?.then((release) => release?.());
  run.recapLock =
    heldJobId && 'locks' in navigator
      ? holdLock(navigator.locks, heldRecapLock(heldJobId)).catch((error) => {
          console.warn(
            'Another tab may offer this take for recovery while its recap is open.',
            error
          );
          return null;
        })
      : null;
  ui.recapPlayer.root.hidden = !heldJobId;
  if (!heldJobId) return;
  application
    .jobAudio(heldJobId)
    .then((artifact) => {
      if (state.lastSummary !== recap) {
        artifact.release();
        return;
      }
      run.recapAudioArtifact = artifact;
      ui.recapPlayer.load(artifact.url);
      if (
        recap.feedbackMode === 'blind' &&
        !surface.decision.revealed() &&
        !state.practiceRecordsFailed
      )
        ui.closeComparison = offerListening(ui, state.practiceRecords, artifact, (id, signal) =>
          application.sessionAudio(id, signal)
        );
    })
    .catch((error) => {
      if (state.lastSummary !== recap) return;
      console.warn('Practice take audio could not load', error);
      ui.recapPlayer.setGone(true);
    });
}

// Fresh recap: the take's line and player, the Rating, and the numbers waiting for the ear.
function fillRecap(
  surface: PracticeSurface,
  recap: Recap,
  takeExercise: Exercise | null,
  sibilantsOnly: boolean
) {
  const { state, ui } = surface;
  const durationS = recap.duration;
  ui.summaryHeadline.textContent = takeLine(recap);
  surface.decision.resetRatingGate(
    recapNumbers(
      ui,
      state,
      recap,
      takeExercise || null,
      takeLoadFailed(state),
      durationS,
      takeBands(state)
    )
  );
  const quality = L.takeQuality({
    durationS: durationS,
    voicedS: state.voicedS,
    clippingFraction: state.audioS > 0 ? state.clippedS / state.audioS : 0,
  });
  ui.takeQualityNote.textContent = quality.reason || '';
  ui.takeQualityNote.hidden = !quality.reason || (sibilantsOnly && quality.kind === 'little-voice');
  ui.saveError.style.display = 'none';
  for (const nodes of registry.collect('recapNodes', recap, state.take)) {
    surface.slots.recapHeadline.append(...(nodes?.headline || []));
    surface.slots.recapNumbers.append(...(nodes?.numbers || []));
    surface.slots.recapAfterNumbers.append(...(nodes?.afterNumbers || []));
    surface.slots.recapDecision.append(...(nodes?.decision || []));
  }
}

function summaryPayload(s: Recap) {
  return {
    duration_seconds: s.duration,
    target_low: s.summary.percentInTarget !== null ? s.targetLow : null,
    target_high: s.summary.percentInTarget !== null ? s.targetHigh : null,
    percent_in_target: s.summary.percentInTarget,
    exercise: s.exerciseTitle,
    exercise_id: s.exerciseId,
    exercise_adherence: s.exerciseAdherence,
    median_pitch_hz: s.summary.medianPitch,
    median_dispersion_hz: s.summary.medianDispersion,
    feedback_mode: s.feedbackMode,
    stage_kind: s.stageKind,
    plan_id: s.planId,
  };
}

// Load recent practice records so the recap can show a "vs your recent
// average" delta. Best-effort — a failure never blocks the surface — but
// tracked: the recap must render "couldn't load", not the factually wrong
// "your first take", to a user with history behind a failed fetch.
// Requests can overlap and answer out of order: older records never replace newer ones, and only
// the newest request can fail the load.
let recordsAsked = 0;
let recordsShown = 0;
export function loadPracticeRecords(state: PracticeState) {
  const request = ++recordsAsked;
  return application
    .listPracticeRecords()
    .then(function (data) {
      if (request < recordsShown) return;
      recordsShown = request;
      state.practiceRecords = (data && data.items) || [];
      state.practiceRecordsFailed = false;
      registry.call('onRecordsLoaded', state.practiceRecords, state);
    })
    .catch(function (err) {
      if (request !== recordsAsked) return;
      state.practiceRecordsFailed = true;
      console.warn('Practice records load failed; the recap says so instead of a delta.', err);
    });
}
