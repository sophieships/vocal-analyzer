/*
 * The session ladder: the guided plan's stages, the rail's exercise block and the live exercise
 * contour they arm, and the free-practice escape.
 */
import * as L from '../practice-logic';
import * as SP from '../session-plan-logic';
import { el } from '../shared/dom-helpers';
import { CONTOUR_H, CONTOUR_W, resetExerciseContour } from './exercise-contour';
import { RES_MAX, RES_MIN } from './gauge-defs';
import { takeBands } from './goal-bands';
import { registry } from './registry';
import type { PracticeSurface } from './surface';
import type { Exercise, PracticeState, PracticeUI } from './types';

// The active stage's kind, or null in free practice. This is what a saved
// record carries as stage_kind — machine-only, so a free-practice take
// honestly records no stage.
export function activeStageKind(state: PracticeState) {
  if (!state.sessionMachine) return null;
  var v = state.sessionMachine.view();
  return v.activeStage ? v.activeStage.stageKind : null;
}

// The stage kind that drives feedback forcing: the guided rung's kind, or —
// in free practice — the picked exercise's OWN stage_kind. Ear-first is part
// of what a carryover exercise IS, so picking one manually (or landing in
// free mode with one selected) still forces blind; the recorded stage_kind
// above stays machine-only.
export function effectiveStageKind(state: PracticeState) {
  var kind = activeStageKind(state);
  if (kind) return kind;
  var exercise = state.take ? state.takeDefinition : state.exercisesById[state.exercise] ?? null;
  return exercise && exercise.stage_kind ? exercise.stage_kind : null;
}

// The ladder is read-only while the transport is busy or a recap decision is
// pending: a rung click mid-take would re-arm the exercise under a live
// stream, and one mid-recap made Save mark the never-practiced rung done.
function railLocked(state: PracticeState) {
  return state.running || state.starting || state.finishing || !!state.lastSummary;
}

// Free practice HAS scoring (the target-band tallies run on every take) — what
// it lacks is a script and an exercise contour to chase.
export var FREE_PRACTICE_COPY = "Speak naturally inside your target band — no script, no set exercise.";
// What Blind asks the ear to notice when the exercise gives no focus of its own.
export const LISTEN_FOR = "Where the sound sits, and whether it feels easy";

// Keep the rail's exercise block in step with the transport select.
export function updateExerciseInfo(surface: PracticeSurface) {
  const { state, ui } = surface;
  if (!ui.exerciseTitle) return;
  var exercise = (state.running || state.starting || state.finishing) && state.take ? state.takeDefinition : state.exercisesById[state.exercise] ?? null;
  ui.exerciseTitle.textContent = exercise ? exercise.title : "Free practice";
  ui.exerciseCopy.textContent = exercise
    ? (exercise.summary || "Follow the live gauge — it scores this exercise as you go.")
    : FREE_PRACTICE_COPY;
  // External-focus cue card: shown when the exercise carries a cue, hidden
  // for free practice (or an exercise without one).
  if (ui.cueCard) {
    var cue = exercise && exercise.cue;
    ui.cueText.textContent = cue || "";
    ui.cueCard.style.display = cue ? "" : "none";
    ui.listenFor.textContent = cue || LISTEN_FOR;
  }
  registry.call('onExerciseChange', exercise, state);
  setupExerciseContour(state, ui); // (re)draw or hide the live contour for this exercise
}

// ── guided session ladder ────────────────────────────────────────────────
// A short stage-kind + duration caption for a rail rung ("warmup · 2 min").
function stageMeta(stage: SP.Stage) {
  var parts = [];
  if (stage.stageKind) parts.push(stage.stageKind);
  if (stage.durationS != null) parts.push(Math.round(stage.durationS / 60) + " min");
  if (stage.stageKind === "carryover") parts.push("no gauges");
  return parts.join(" · ");
}

var SESSION_COMPLETE_COPY =
  "Session complete — every stage is done. Nice work. Revisit a stage with the arrows, "
  + "or exit to free practice.";

// Render the guided controls from the machine's view. Free mode: the
// exercise select plus the entry pill (with the plan title and progress).
// Guided mode: the select swaps out for the stepper — prev/next, pips,
// "m/n · stage" — and the sidebar carries the plan's narrative. While the
// controls are locked (a take is running/starting or a recap decision
// pends) everything renders disabled — the guards below would no-op anyway,
// but a silently dead control reads as broken.
export function renderSessionPlan(state: PracticeState, ui: PracticeUI) {
  if (!ui.stepper || !state.sessionMachine) return;
  var v = state.sessionMachine.view();
  var locked = railLocked(state);
  var doneCount = v.stages.filter(function (s) { return s.status === "done"; }).length;
  ui.exerciseSelect.style.display = v.free ? "" : "none";
  ui.exercisePicker.toggleAttribute("data-guided", !v.free);
  ui.sessionEntryBtn.style.display = v.free ? "" : "none";
  ui.stepper.style.display = v.free ? "none" : "";
  if (v.free) {
    ui.sessionEntryBtn.disabled = locked;
    var progress = doneCount >= v.stages.length
      ? " · complete ✓"
      : (doneCount > 0 ? " · " + doneCount + "/" + v.stages.length + " done" : "");
    ui.sessionEntryTitle.textContent = (v.title || "") + progress;
    ui.sessionContext.style.display = "none";
    return;
  }
  var stage = v.activeStage;
  ui.stepLabel.textContent = stage
    ? (v.activeIndex + 1) + "/" + v.stages.length + " · " + stage.title
    : "";
  ui.stepMeta.textContent = stage ? stageMeta(stage) : "";
  ui.stepPrev.disabled = locked || v.activeIndex <= 0;
  ui.stepNext.disabled = locked || v.activeIndex >= v.stages.length - 1;
  ui.freePracticeLink.disabled = locked;
  while (ui.stepPips.firstChild) ui.stepPips.removeChild(ui.stepPips.firstChild);
  v.stages.forEach(function (s) {
    ui.stepPips.appendChild(el("span", { class: "step-pip step-pip-" + s.status }));
  });
  // The plan's story (title, this stage's place, the server's rationale, and
  // — once every rung is done — the terminal state, which used to be silent)
  // reads in the sidebar next to the exercise copy.
  ui.sessionContext.style.display = "";
  ui.sessionContext.textContent = v.complete
    ? SESSION_COMPLETE_COPY
    : (v.title ? v.title + " — " : "") + (v.rationale || "");
}

// Point the exercise selection at the active stage's exercise (guided
// default) and keep the transport select + rail labels in step. In free mode
// the select is left alone (the rail/feedback still re-render).
export function applyActiveStage(surface: PracticeSurface) {
  const { state, ui } = surface;
  if (!state.sessionMachine) return;
  var v = state.sessionMachine.view();
  if (v.activeStage && state.exercisesById[v.activeStage.exerciseId]) {
    state.exercise = v.activeStage.exerciseId;
    if (ui.exerciseSelect) ui.exerciseSelect.value = state.exercise;
    updateExerciseInfo(surface);
  } else if (v.activeStage) {
    // The plan referenced an exercise the library didn't deliver — a server
    // regression that would otherwise present as a silently dead rung.
    console.warn("Practice plan stage references unknown exercise", v.activeStage.exerciseId);
  }
  renderSessionPlan(state, ui);
  surface.fading.applyFeedbackMode(); // a carryover rung forces blind; other rungs restore the saved mode
}

// Stepper arrows: move to the adjacent stage (select also clears the
// free-practice escape, though the arrows only render in guided mode).
export function stepStage(surface: PracticeSurface, delta: number) {
  const { state } = surface;
  if (!state.sessionMachine || railLocked(state)) return;
  var v = state.sessionMachine.view();
  var next = v.activeIndex + delta;
  if (next < 0 || next >= v.stages.length) return;
  state.sessionMachine.select(next);
  applyActiveStage(surface);
}

// Enter (or re-enter) the guided session from the transport pill: the
// machine picks up at the first stage that still needs a take.
export function enterGuidedSession(surface: PracticeSurface) {
  const { state } = surface;
  if (!state.sessionMachine || railLocked(state)) return;
  state.sessionMachine.resume();
  applyActiveStage(surface);
}

// The transport's "switch to free practice" escape hatch: drop guided
// sequencing and fall back to today's free-practice behaviour exactly.
export function switchToFreePractice(surface: PracticeSurface) {
  const { state, ui } = surface;
  if (!state.sessionMachine || railLocked(state)) return;
  state.sessionMachine.switchToFree();
  state.exercise = "";
  if (ui.exerciseSelect) ui.exerciseSelect.value = "";
  updateExerciseInfo(surface);
  renderSessionPlan(state, ui);
  surface.fading.applyFeedbackMode(); // leaving a carryover rung restores the saved mode
}

// Advance the ladder after a take is saved (plan progress is per-visit;
// nothing is persisted server-side). Moves to the next rung.
export function advanceStage(surface: PracticeSurface) {
  const { state } = surface;
  if (!state.sessionMachine) return;
  var v = state.sessionMachine.view();
  if (v.free || !v.activeStage) return;
  state.sessionMachine.advance();
  applyActiveStage(surface);
}

// ── live exercise contour ────────────────────────────────────────────────
// The [min,max] display range for an exercise's metric (matches the gauges).
function contourMetricRange(state: PracticeState, exercise: Exercise | null) {
  return exercise && exercise.metric === "formant_dispersion_hz"
    ? { min: RES_MIN, max: RES_MAX }
    : L.pitchRange(L.exerciseBand(exercise) || takeBands(state).target);
}

// Re-arm the live contour for the current selection and tell the registered
// modules, whether the strip shows or not.
export function setupExerciseContour(state: PracticeState, ui: PracticeUI) {
  if (!ui.contourStrip) return;
  var exercise = state.take ? state.takeDefinition : state.exercisesById[state.exercise] ?? null;
  var range = contourMetricRange(state, exercise);
  resetExerciseContour(state, ui, exercise, range);
  registry.call('onContourSetup', exercise, range, { width: CONTOUR_W, height: CONTOUR_H }, state);
}
