/*
 * The transport and the controls around it (PRACTICE.md decisions 7, 8 and 13): the transport's
 * Start/Stop circle, the tab bar's Start, the Running header, the exercise picker with the guided
 * session's entry and stepper, the status line and the take's sequence controls.
 */
import { icon } from '../components/icons';
import { transport } from '../components/transport';
import { clock } from '../recordings-format';
import { el } from '../shared/dom-helpers';
import { shell } from '../shell';
import { FEEDBACK_CHOICES } from './feedback-fading';
import { choiceChip, runningHeader } from './practice-controls';
import { enterGuidedSession, renderSessionPlan, stepStage, switchToFreePractice, updateExerciseInfo } from './session-ladder';
import type { PracticeSurface } from './surface';
import { start } from './take-start';
import { segmentAction, stop } from './transport';

export function buildTransportControls(surface: PracticeSurface) {
  const { state, ui } = surface;
  // One circle starts and stops a take. When the server acknowledges quickly, the second click
  // of a double click on Start lands on Stop, so Stop ignores a click whose detail (the click
  // count) says it ended a double click.
  ui.transport = transport({ clock: seconds => clock(seconds) ?? "0:00", onPress: function (e) {
    if (!state.running) start(surface);
    else if (e.detail < 2) stop(surface);
  } });
  ui.transportBtn = ui.transport.button;
  // The tab bar's circle reads Start on phones, where the transport shows only once a take begins.
  ui.startCircle = { label: "Start", icon: "mic", onActivate: function () { if (!state.running && !ui.transportBtn.disabled) start(surface); } };
  shell.setActionCircle(ui.startCircle);
  // While a take runs the exercise is a label (it cannot change mid-take) and feedback is a chip.
  ui.feedbackChip = choiceChip({ title: "Feedback", options: FEEDBACK_CHOICES, value: "guide", onChange: surface.fading.setFeedbackMode });
  ui.runningHeader = runningHeader(ui.feedbackChip);
  ui.status = el("p", { class: "va-practice__status", attrs: { role: "status" }, text: "Ready" });
  ui.storageNotice = el("p", { class: "va-practice__status", attrs: { role: "status", hidden: "" } });
  ui.exerciseSelect = el("select", { class: "va-exercise-picker__select", attrs: { "aria-label": "Exercise" }, on: { change: function (e) {
    // The select is disabled from the Start click to the take's end, so a change during a take
    // can only be programmatic (an extension, autofill): refuse it and resync the control.
    if (state.running || state.starting || state.finishing) {
      (e.target as HTMLSelectElement).value = state.exercise;
      return;
    }
    state.exercise = (e.target as HTMLSelectElement).value;
    // A manual pick that diverges from the active rung drops the ladder to free practice, so a
    // saved take never records a stage that was not practised. Mid-recap changes skip the
    // switch: the pending advance must still land on the practised rung.
    if (state.sessionMachine && !state.lastSummary) {
      var v = state.sessionMachine.view();
      if (!v.free && (!v.activeStage || v.activeStage.exerciseId !== state.exercise)) {
        state.sessionMachine.switchToFree();
        renderSessionPlan(state, ui);
      }
    }
    updateExerciseInfo(surface);
    // A manually picked carryover exercise forces Blind, and leaving one restores the saved mode.
    surface.fading.applyFeedbackMode();
  } },
    children: [el("option", { text: "Free practice", attrs: { value: "" } })] });
}

// The exercise picker: the exercise's title with a chevron, the native select over it to take
// the choice, and under it the guided session's entry (free mode) or its stepper (guided).
export function buildSessionControls(surface: PracticeSurface) {
  const { ui } = surface;
  ui.exerciseTitle = el("h2", { class: "va-exercise-picker__title", text: "Free practice" });
  ui.sessionEntryTitle = el("span", { class: "font-600", text: "" });
  ui.sessionEntryBtn = el("button", { class: "session-entry", attrs: { type: "button" },
    on: { click: function () { enterGuidedSession(surface); } },
    children: [el("span", { text: "Today's session is ready:" }), ui.sessionEntryTitle] });
  ui.sessionEntryBtn.style.display = "none";
  ui.stepPrev = el("button", { class: "step-btn", attrs: { type: "button", "aria-label": "Previous stage" }, text: "‹",
    on: { click: function () { stepStage(surface, -1); } } });
  ui.stepNext = el("button", { class: "step-btn", attrs: { type: "button", "aria-label": "Next stage" }, text: "›",
    on: { click: function () { stepStage(surface, 1); } } });
  ui.stepPips = el("span", { class: "step-pips", attrs: { "aria-hidden": "true" } });
  ui.stepLabel = el("span", { class: "text-sm font-600", text: "" });
  ui.stepMeta = el("span", { class: "text-fog2 text-xs mono", text: "" });
  ui.freePracticeLink = el("button", { class: "edit-pencil text-xs font-600", attrs: { type: "button" }, text: "exit to free practice",
    on: { click: function () { switchToFreePractice(surface); } } });
  ui.stepper = el("span", { class: "session-stepper", attrs: { role: "group", "aria-label": "Today's session" }, children: [
    ui.stepPrev, ui.stepPips,
    el("span", { class: "flex items-baseline gap-2 min-w-0", children: [ui.stepLabel, ui.stepMeta] }),
    ui.stepNext, ui.freePracticeLink,
  ] });
  ui.stepper.style.display = "none";
  // One wrapper carries the catalog block id whichever face is showing.
  ui.sessionControls = el("span", { class: "contents", attrs: { "data-block": "session_plan" }, children: [ui.sessionEntryBtn, ui.stepper] });
  ui.exercisePicker = el("div", { class: "va-exercise-picker", children: [
    el("div", { class: "va-exercise-picker__main", children: [ui.exerciseTitle, icon("chevron-down"), ui.exerciseSelect] }),
    ui.sessionControls,
  ] });
}

// Previous, Next and Finish step a sequenced take; they sit with the status under the gauge.
export function buildSequenceControls(surface: PracticeSurface) {
  const segments = el('div', { class: 'va-practice__sequence', attrs: { 'aria-label': 'Sequence controls' } });
  for (const [action, label] of [['previous', 'Previous'], ['next', 'Next'], ['finish', 'Finish']] as const) {
    segments.appendChild(el('button', { class: 'btn-ghost rounded-lg px-3 h-11 text-sm', text: label, attrs: { type: 'button' }, on: { click: () => segmentAction(surface, action) } }));
  }
  segments.hidden = true;
  surface.slots.transportRow.appendChild(segments);
  surface.run.sequenceControls = segments;
}
