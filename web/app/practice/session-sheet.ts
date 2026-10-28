/*
 * The session sheet (PRACTICE.md decision 12): the session header opens it. It lists the stages,
 * done ones with a neutral check and "Saved", the current one with "Now"; choosing a stage makes
 * it the active one. Under the list are the feedback mode and "Switch to free practice". The
 * stages and the switch wait while a take runs or its recap waits for Save or Discard.
 */
import { button } from '../components/button';
import { chip } from '../components/chip';
import { icon } from '../components/icons';
import { segmented } from '../components/segmented';
import { openSheet } from '../components/sheet';
import * as SP from '../session-plan-logic';
import { el } from '../shared/dom-helpers';
import { FEEDBACK_CHOICES } from './feedback-fading';
import { currentStageIndex, effectiveStageKind, goToStage, railLocked, stageCaption, switchToFreePractice } from './session-ladder';
import type { PracticeSurface } from './surface';

// The locked chip a stage that forces Blind shows in place of the feedback choice.
export function blindForStageChip() {
  const node = chip({ text: "Blind for this stage", icon: "lock" });
  node.setAttribute("role", "note");
  return node;
}

function minutesText(seconds: number) {
  const minutes = Math.round(seconds / 60);
  return minutes === 1 ? "about 1 minute" : "about " + minutes + " minutes";
}

export function openSessionSheet(surface: PracticeSurface, opener: HTMLElement) {
  const { state } = surface;
  if (!state.sessionMachine) return;
  const v = state.sessionMachine.view();
  const locked = railLocked(state);
  const title = v.title || "Today's session";
  const total = v.stages.reduce((sum, stage) => sum + (stage.durationS ?? 0), 0);
  const kind = effectiveStageKind(state);
  const stages = v.stages.map((stage, i) => {
    const current = i === currentStageIndex(state, v);
    const done = stage.status === "done";
    const marker = el("span", { class: "va-session-sheet__marker", attrs: { "aria-hidden": "true" },
      text: done ? null : i + 1, children: [done ? icon("check", 16) : null] });
    if (done) marker.setAttribute("data-done", "");
    const row = el("button", { class: "va-session-sheet__stage", attrs: { type: "button" },
      on: { click: () => { sheet.close(); goToStage(surface, i); } },
      children: [
        marker,
        el("span", { class: "va-session-sheet__name", children: [
          el("span", { text: stage.title }), el("span", { class: "va-caption", text: stageCaption(stage) })] }),
        el("span", { class: "va-session-sheet__state", text: current ? "Now" : done ? "Saved" : "" }),
      ] });
    row.disabled = locked;
    const item = el("li", { children: [row] });
    if (current) item.setAttribute("aria-current", "step");
    return item;
  });
  const feedback = SP.stageForcesBlind(kind) ? blindForStageChip() : segmented({ label: "Feedback",
    options: [...FEEDBACK_CHOICES], value: SP.resolveFeedbackMode(state.feedbackMode, kind, surface.fading.forcedFeedback()),
    onChange: mode => surface.fading.setFeedbackMode(mode) });
  // A sequenced take's segment can force its own mode; the choice then waits for the segment.
  if (surface.fading.forcedFeedback()) feedback.querySelectorAll("button").forEach(node => { node.disabled = true; });
  const sheet = openSheet({ label: title, opener, className: "va-session-sheet", content: [
    el("h2", { class: "va-sheet__title", text: title }),
    el("p", { class: "va-caption", text: "Today's session, " + v.stages.length + " stages" + (total ? ", " + minutesText(total) : "") }),
    el("ol", { class: "va-session-sheet__stages", attrs: { "aria-label": "Stages" }, children: stages }),
    el("div", { class: "va-session-sheet__feedback", children: [el("span", { class: "va-session-sheet__label", text: "Feedback" }), feedback] }),
    button({ label: "Switch to free practice", kind: "secondary", disabled: locked, onPress: () => { sheet.close(); switchToFreePractice(surface); } }),
    locked ? el("p", { class: "va-caption", text: "The stages and free practice open again once this take is saved or discarded." }) : null,
  ] });
}
