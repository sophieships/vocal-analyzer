/*
 * The session ladder: the guided plan's stages, the rail's exercise block and the live exercise
 * contour they arm, the session header's text, and the free-practice escape.
 */
import * as L from '../practice-logic';
import { clock } from '../recordings-format';
import * as SP from '../session-plan-logic';
import { CONTOUR_H, CONTOUR_W, resetExerciseContour } from './exercise-contour';
import { RES_MAX, RES_MIN } from './gauge-defs';
import { takeBands } from './goal-bands';
import { registry } from './registry';
import type { PracticeSurface } from './surface';
import type { Exercise, PracticeState, PracticeUI } from './types';
import { recapPending, takeBusy } from './take-machine';

// The active stage's kind, or null in free practice. This is what a saved
// record carries as stage_kind — machine-only, so a free-practice take
// honestly records no stage.
export function activeStageKind(state: PracticeState) {
  if (!state.sessionMachine) return null;
  const v = state.sessionMachine.view();
  return v.activeStage ? v.activeStage.stageKind : null;
}

// The stage kind that drives feedback forcing: the guided rung's kind, or —
// in free practice — the picked exercise's OWN stage_kind. Ear-first is part
// of what a carryover exercise IS, so picking one manually (or landing in
// free mode with one selected) still forces blind; the recorded stage_kind
// above stays machine-only.
export function effectiveStageKind(state: PracticeState) {
  const kind = activeStageKind(state);
  if (kind) return kind;
  const exercise = state.take
    ? state.takeDefinition
    : (state.exercisesById[state.exercise] ?? null);
  return exercise && exercise.stage_kind ? exercise.stage_kind : null;
}

// The ladder is read-only while the transport is busy or a recap decision is
// pending: a rung click mid-take would re-arm the exercise under a live
// stream, and one mid-recap made Save mark the never-practiced rung done.
export function railLocked(state: PracticeState) {
  return takeBusy(state) || recapPending(state);
}

// Free practice HAS scoring (the target-band tallies run on every take) — what
// it lacks is a script and an exercise contour to chase.
export const FREE_PRACTICE_COPY = 'Speak naturally inside your band.';
// What Blind asks the ear to notice when the exercise gives no focus of its own.
export const LISTEN_FOR = 'Where the sound sits, and whether it feels easy';

// Keep the picker's title and caption in step with the transport select.
export function updateExerciseInfo(surface: PracticeSurface) {
  const { state, ui } = surface;
  if (!ui.exerciseTitle) return;
  const exercise =
    takeBusy(state) && state.take
      ? state.takeDefinition
      : (state.exercisesById[state.exercise] ?? null);
  ui.exerciseTitle.textContent = exercise ? exercise.title : 'Free practice';
  ui.exerciseTag.hidden = exercise?.metric !== 'formant_dispersion_hz';
  ui.exerciseCopy.textContent = exercise
    ? exercise.summary || 'The live gauge scores this exercise as you go.'
    : FREE_PRACTICE_COPY;
  // External-focus cue card: shown when the exercise carries a cue, hidden
  // for free practice (or an exercise without one).
  if (ui.cueCard) {
    const cue = exercise && exercise.cue;
    ui.cueText.textContent = cue || '';
    ui.cueCard.style.display = cue ? '' : 'none';
    ui.listenFor.textContent = cue || LISTEN_FOR;
  }
  registry.call('onExerciseChange', exercise, state);
  setupExerciseContour(state, ui); // (re)draw or hide the live contour for this exercise
}

// ── guided session ladder ────────────────────────────────────────────────
// A stage's kind as a word: "Drill".
function kindName(stage: SP.Stage) {
  return stage.stageKind.charAt(0).toUpperCase() + stage.stageKind.slice(1);
}

// A stage's kind and length, as the picker and the session sheet caption it: "Drill, 2 min", and
// "Carryover, 2 min, gauges off" for the stage that forces Blind.
export function stageCaption(stage: SP.Stage) {
  const parts = [kindName(stage)];
  if (stage.durationS != null) parts.push(Math.round(stage.durationS / 60) + ' min');
  if (SP.stageForcesBlind(stage.stageKind)) parts.push('gauges off');
  return parts.join(', ');
}

const SESSION_COMPLETE_COPY =
  'Session complete. Open the session to go back to a stage, or switch to free practice.';

// The stage the header and the sheet mark current: the active one, except once every stage is
// done and no take runs, when none is.
export function currentStageIndex(
  state: PracticeState,
  v: ReturnType<ReturnType<typeof SP.createSessionMachine>['view']>
) {
  return v.complete && !takeBusy(state) ? -1 : v.activeIndex;
}

// The session header's Stepper and line (PRACTICE.md decision 12). Between takes it reads
// "Today's session" and "1 of 4 done"; while a take runs, "2 of 4: Resonance target" and
// "Drill, 0:48 of 2:00", the take's clock against the stage's length. Nothing fills with time.
export function renderSessionHeader(state: PracticeState, ui: PracticeUI, nowMs = Date.now()) {
  if (!ui.sessionHeader || !state.sessionMachine) return;
  const v = state.sessionMachine.view();
  if (v.free) return;
  const n = v.stages.length;
  const done = v.stages.map(function (s) {
    return s.status === 'done';
  });
  const doneCount = done.filter(Boolean).length;
  const stage = v.activeStage;
  const taking = stage && takeBusy(state) ? stage : null;
  const time = clock(L.takeElapsedS(state.voiceStartMs, nowMs)) ?? '0:00';
  const model = {
    stages: v.stages.map(function (s) {
      return s.title;
    }),
    done: done,
    current: currentStageIndex(state, v),
    title: taking ? v.activeIndex + 1 + ' of ' + n + ': ' + taking.title : "Today's session",
    caption: taking
      ? kindName(taking) +
        ', ' +
        time +
        (taking.durationS != null ? ' of ' + clock(taking.durationS) : '')
      : v.complete
        ? 'All ' + n + ' stages done'
        : doneCount + ' of ' + n + ' done',
  };
  ui.sessionHeader.render(model);
  ui.runningSessionHeader.render(model);
}

// Render the guided controls from the machine's view. Free mode: the exercise select plus the
// entry button (with the plan title and progress). Guided mode: the select gives way to the
// session header above the picker, the picker captions the stage, a stage that forces Blind
// shows the locked chip, and the aside carries the plan's narrative.
export function renderSessionPlan(state: PracticeState, ui: PracticeUI) {
  if (!ui.sessionHeader || !state.sessionMachine) return;
  const v = state.sessionMachine.view();
  const doneCount = v.stages.filter(function (s) {
    return s.status === 'done';
  }).length;
  ui.exerciseSelect.style.display = v.free ? '' : 'none';
  ui.exercisePicker.toggleAttribute('data-guided', !v.free);
  ui.sessionEntryBtn.hidden = !v.free;
  ui.sessionBlock.hidden = v.free;
  const stage = v.free ? null : v.activeStage;
  ui.stageCaption.hidden = !stage;
  ui.stageCaption.textContent = stage ? stageCaption(stage) : '';
  ui.stageLock.hidden = !stage || !SP.stageForcesBlind(stage.stageKind);
  if (v.free) {
    ui.sessionEntryBtn.disabled = railLocked(state);
    ui.sessionEntryBtn.textContent =
      doneCount === 0
        ? "Today's session is ready: " + v.title
        : "Today's session: " +
          v.title +
          ', ' +
          (doneCount >= v.stages.length
            ? 'all ' + v.stages.length
            : doneCount + ' of ' + v.stages.length) +
          ' done';
    ui.sessionContext.hidden = true;
    return;
  }
  renderSessionHeader(state, ui);
  // The plan's story (title, this stage's place, the server's rationale, and
  // — once every rung is done — the terminal state, which used to be silent)
  // reads under the stage.
  ui.sessionContext.hidden = false;
  ui.sessionContext.textContent = v.complete
    ? SESSION_COMPLETE_COPY
    : (v.title ? v.title + ': ' : '') + (v.rationale || '');
}

// Point the exercise selection at the active stage's exercise (guided
// default) and keep the transport select + rail labels in step. In free mode
// the select is left alone (the rail/feedback still re-render).
export function applyActiveStage(surface: PracticeSurface) {
  const { state, ui } = surface;
  if (!state.sessionMachine) return;
  const v = state.sessionMachine.view();
  if (v.activeStage && state.exercisesById[v.activeStage.exerciseId]) {
    state.exercise = v.activeStage.exerciseId;
    if (ui.exerciseSelect) ui.exerciseSelect.value = state.exercise;
    updateExerciseInfo(surface);
  } else if (v.activeStage) {
    // The plan referenced an exercise the library didn't deliver — a server
    // regression that would otherwise present as a silently dead rung.
    console.warn('Practice plan stage references unknown exercise', v.activeStage.exerciseId);
  }
  renderSessionPlan(state, ui);
  surface.fading.applyFeedbackMode(); // a carryover rung forces blind; other rungs restore the saved mode
}

// A stage chosen in the session sheet becomes the active one, done or not.
export function goToStage(surface: PracticeSurface, index: number) {
  const { state } = surface;
  if (!state.sessionMachine || railLocked(state)) return;
  state.sessionMachine.select(index);
  applyActiveStage(surface);
}

// Enter (or re-enter) the guided session from the entry button: the
// machine picks up at the first stage that still needs a take.
export function enterGuidedSession(surface: PracticeSurface) {
  const { state } = surface;
  if (!state.sessionMachine || railLocked(state)) return;
  state.sessionMachine.resume();
  applyActiveStage(surface);
}

// The session sheet's "Switch to free practice" escape hatch: drop guided
// sequencing and fall back to today's free-practice behavior exactly.
export function switchToFreePractice(surface: PracticeSurface) {
  const { state, ui } = surface;
  if (!state.sessionMachine || railLocked(state)) return;
  state.sessionMachine.switchToFree();
  state.exercise = '';
  if (ui.exerciseSelect) ui.exerciseSelect.value = '';
  updateExerciseInfo(surface);
  renderSessionPlan(state, ui);
  surface.fading.applyFeedbackMode(); // leaving a carryover rung restores the saved mode
}

export function resolveStage(
  surface: PracticeSurface,
  outcome: 'saved' | 'discarded',
  switchToFree: boolean
) {
  const { state } = surface;
  if (!state.sessionMachine) return;
  const v = state.sessionMachine.view();
  if (v.free || !v.activeStage) return;
  if (outcome === 'saved') state.sessionMachine.advance();
  if (switchToFree) {
    switchToFreePractice(surface);
    surface.ui.exerciseSelect.focus();
  } else if (outcome === 'saved') applyActiveStage(surface);
}

// ── live exercise contour ────────────────────────────────────────────────
// The [min,max] display range for an exercise's metric (matches the gauges).
function contourMetricRange(state: PracticeState, exercise: Exercise | null) {
  return exercise && exercise.metric === 'formant_dispersion_hz'
    ? { min: RES_MIN, max: RES_MAX }
    : L.pitchRange(L.exerciseBand(exercise) || takeBands(state).target);
}

// Re-arm the live contour for the current selection and tell the registered
// modules, whether the strip shows or not.
export function setupExerciseContour(state: PracticeState, ui: PracticeUI) {
  if (!ui.contourStrip) return;
  const exercise = state.take
    ? state.takeDefinition
    : (state.exercisesById[state.exercise] ?? null);
  const range = contourMetricRange(state, exercise);
  resetExerciseContour(state, ui, exercise, range);
  registry.call('onContourSetup', exercise, range, { width: CONTOUR_W, height: CONTOUR_H }, state);
}
