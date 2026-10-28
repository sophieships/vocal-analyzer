/*
 * The transport and the controls around it (PRACTICE.md decisions 7, 8, 12 and 13): the
 * transport's Start/Stop circle, the tab bar's Start, the Running header, the exercise picker
 * with the guided session's entry, the session header, the status line and the take's sequence
 * controls.
 */
import { button } from '../components/button';
import { icon } from '../components/icons';
import { transport } from '../components/transport';
import { clock } from '../recordings-format';
import { el } from '../shared/dom-helpers';
import { shell } from '../shell';
import { FEEDBACK_CHOICES } from './feedback-fading';
import { choiceChip, runningHeader } from './practice-controls';
import { sessionHeader } from './session-header';
import { enterGuidedSession, renderSessionPlan, updateExerciseInfo } from './session-ladder';
import { blindForStageChip, openSessionSheet } from './session-sheet';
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
// the choice, and under it the guided session's entry (free mode) or the stage's caption
// (guided). In guided mode the session header sits above the picker; while a take runs on a
// phone the Running header carries a second one, so each screen width shows one.
export function buildSessionControls(surface: PracticeSurface) {
  const { ui } = surface;
  ui.exerciseTitle = el("h2", { class: "va-exercise-picker__title", text: "Free practice" });
  ui.sessionEntryBtn = button({ label: "", kind: "secondary", dense: true, onPress: function () { enterGuidedSession(surface); } });
  ui.sessionEntryBtn.hidden = true;
  ui.stageCaption = el("p", { class: "va-caption", attrs: { hidden: "" } });
  const open = function (opener: HTMLElement) { openSessionSheet(surface, opener); };
  ui.sessionHeader = sessionHeader(open);
  ui.runningSessionHeader = sessionHeader(open);
  ui.stageLock = blindForStageChip();
  ui.stageLock.hidden = true;
  // The catalog's session block: the header and, on a stage that forces Blind, its locked chip.
  ui.sessionBlock = el("div", { class: "va-practice__session", attrs: { "data-block": "session_plan", hidden: "" },
    children: [ui.sessionHeader.root, ui.stageLock] });
  ui.exercisePicker = el("div", { class: "va-exercise-picker", children: [
    el("div", { class: "va-exercise-picker__main", children: [ui.exerciseTitle, icon("chevron-down"), ui.exerciseSelect] }),
    ui.stageCaption, ui.sessionEntryBtn,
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
