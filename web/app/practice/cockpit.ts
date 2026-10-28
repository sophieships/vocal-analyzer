/*
 * The practice cockpit's body: the stage (the take's notices, the guided session's header, the exercise picker, which stays
 * through the recap, then the gauge panel, the microphone's recovery page or the recap, the status and sequence row, the saved note) beside the aside's exercise copy, session context and target sketch.
 */
import { el } from '../shared/dom-helpers';
import { FREE_PRACTICE_COPY } from './session-ladder';
import type { PracticeSurface } from './surface';

function buildAside(surface: PracticeSurface) {
  const { ui } = surface;
  ui.exerciseCopy = el("p", { class: "text-sm text-fog mt-2 leading-relaxed", text: FREE_PRACTICE_COPY });
  // Guided-session context (the plan title, where this stage sits, and the server's rationale)
  // beside the exercise it applies to.
  ui.sessionContext = el("p", { class: "text-xs text-fog2 mt-3 leading-relaxed", style: "display:none", text: "" });
  return el("aside", { class: "practice-aside", children: [
    el("p", { class: "kicker mb-3", text: "Exercise" }),
    ui.exerciseCopy,
    ui.sessionContext,
    surface.targetSketch.build(),
  ] });
}

export function buildHero(surface: PracticeSurface) {
  const { ui } = surface;
  ui.takeRow = el("div", { class: "va-practice__take", children: [ui.status] });
  return el("section", { class: "va-practice__body", attrs: { "data-block": "ring" }, children: [
    el("div", { class: "va-practice__stage", children: [ui.noticeSlot, ui.sessionBlock, ui.exercisePicker, ui.gaugePanel, surface.microphone.recovery, ui.takeRow, ui.recapPanel, ui.savedNote] }),
    buildAside(surface),
  ] });
}
