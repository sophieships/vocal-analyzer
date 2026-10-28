/*
 * The transport bar: Start/Stop, the exercise select, the guided session's entry and stepper,
 * and the take's sequence controls.
 */
import { icon } from '../components/icons';
import { el } from '../shared/dom-helpers';
import { shell } from '../shell';
import { enterGuidedSession, renderSessionPlan, stepStage, switchToFreePractice, updateExerciseInfo } from './session-ladder';
import type { PracticeSurface } from './surface';
import { start } from './take-start';
import { segmentAction, stop } from './transport';
import type { PracticeUI } from './types';

export function buildTransportControls(surface: PracticeSurface) {
  const { state, ui } = surface;
  // One button starts and stops a take, so it never moves; its text (and
  // with it the accessible name) says what a click does now (syncTransport).
  // When the server acknowledges quickly, the second click of a double
  // click on Start lands on Stop, so Stop ignores a click whose detail
  // (the click count) says it ended a double click.
  ui.transportLabel = el("span", { text: "Start" });
  ui.transportBtn = el("button", {
    class: "btn-amber rounded-lg px-4 h-9 text-sm flex items-center justify-center gap-2",
    attrs: { type: "button" },
    on: { click: function (e) {
      if (!state.running) start(surface);
      else if ((e as MouseEvent).detail < 2) stop(surface);
    } },
    children: [icon("mic", 14), ui.transportLabel],
  });
  // The tab bar's circle reads Start here and starts a take as this button does.
  shell.setActionCircle({ label: "Start", name: "Start a take", icon: "mic", onActivate: function () { const b = ui.transportBtn; if (!state.running && !b.disabled && b.getClientRects().length) b.click(); } });
  ui.status = el("span", { class: "text-xs text-fog2", text: "Ready" });
  ui.liveDot = el("span", { class: "dot-live idle", attrs: { "aria-hidden": "true" } });
  ui.exerciseSelect = el("select", { class: "sel", attrs: { "aria-label": "Exercise" }, on: { change: function (e) {
    // The select is disabled from the Start click to the take's end, so a
    // change event during a take can only be programmatic (an extension,
    // autofill) — refuse it and resync the control, or it would re-arm the
    // exercise (and drop the ladder to free) under a live stream.
    if (state.running || state.starting || state.finishing) {
      (e.target as HTMLSelectElement).value = state.exercise;
      return;
    }
    state.exercise = (e.target as HTMLSelectElement).value;
    // A manual pick that diverges from the active rung drops the ladder to
    // free practice (the rail stays visible; a rung click resumes the plan).
    // Without this the rail kept claiming the old stage active, and a saved
    // take recorded that stage's stage_kind/plan_id against an exercise that
    // was never the stage's. Mid-recap changes skip the switch: the recap's
    // snapshot is already taken, and the pending advance must still land on
    // the practiced rung (applyActiveStage re-syncs the select after it).
    if (state.sessionMachine && !state.lastSummary) {
      var v = state.sessionMachine.view();
      if (!v.free && (!v.activeStage || v.activeStage.exerciseId !== state.exercise)) {
        state.sessionMachine.switchToFree();
        renderSessionPlan(state, ui);
      }
    }
    updateExerciseInfo(surface);
    // A manually picked carryover exercise forces blind (and leaving one
    // restores the saved mode) — the fade must track the pick.
    surface.fading.applyFeedbackMode();
  } },
    children: [el("option", { text: "Free practice", attrs: { value: "" } })] });
}

export function buildSessionControls(surface: PracticeSurface) {
  const { ui } = surface;
  // Guided session controls, IN the transport bar (the old full-width card
  // rail pushed the gauges below the fold on laptop viewports). Free mode
  // shows the exercise select plus a "Today's session" entry pill; entering
  // swaps the select for a compact stepper — prev/next through the plan's
  // stages, progress pips, the active stage's name — in the same slot, so
  // Start/Stop never move and the bar stays one row. Both stay hidden until
  // a session_plan resolves (no plan = free practice only, as before).
  ui.sessionEntryTitle = el("span", { class: "font-600", text: "" });
  ui.sessionEntryBtn = el("button", {
    class: "session-entry",
    attrs: { type: "button" },
    on: { click: function () { enterGuidedSession(surface); } },
    children: [
      el("span", { class: "text-fog2", text: "Today's session" }),
      ui.sessionEntryTitle,
    ],
  });
  ui.sessionEntryBtn.style.display = "none";
  ui.stepPrev = el("button", {
    class: "step-btn",
    attrs: { type: "button", "aria-label": "Previous stage" },
    text: "‹",
    on: { click: function () { stepStage(surface, -1); } },
  });
  ui.stepNext = el("button", {
    class: "step-btn",
    attrs: { type: "button", "aria-label": "Next stage" },
    text: "›",
    on: { click: function () { stepStage(surface, 1); } },
  });
  ui.stepPips = el("span", { class: "step-pips", attrs: { "aria-hidden": "true" } });
  ui.stepLabel = el("span", { class: "text-sm font-600", text: "" });
  ui.stepMeta = el("span", { class: "text-fog2 text-xs mono", text: "" });
  ui.freePracticeLink = el("button", {
    class: "edit-pencil text-xs font-600",
    attrs: { type: "button" },
    text: "exit to free practice",
    on: { click: function () { switchToFreePractice(surface); } },
  });
  ui.stepper = el("span", {
    class: "session-stepper",
    attrs: { role: "group", "aria-label": "Today's session" },
    children: [
      ui.stepPrev,
      ui.stepPips,
      el("span", { class: "flex items-baseline gap-2 min-w-0", children: [ui.stepLabel, ui.stepMeta] }),
      ui.stepNext,
      ui.freePracticeLink,
    ],
  });
  ui.stepper.style.display = "none";
  // One wrapper carries the catalog block id whichever face is showing.
  ui.sessionControls = el("span", {
    class: "contents",
    attrs: { "data-block": "session_plan" },
    children: [ui.sessionEntryBtn, ui.stepper],
  });
}

export function buildBar(ui: PracticeUI) {
  // The transport strip (prototype): LIVE PRACTICE kicker · exercise select
  // on the left; live status + the Start/Stop button on the right. The
  // sticky bar keeps the button above the fold on every viewport. On phones
  // the setup controls fold away while a take runs (data-take, web/ui-src/input.css).
  ui.bar = el("div", { class: "practice-bar sticky top-[var(--shell-top)] z-30 backdrop-blur-md rule", children: [
    el("div", { class: "max-w-[1180px] mx-auto px-6 py-3 flex items-center gap-4 flex-wrap", children: [
      el("span", { class: "kicker shrink-0", text: "Live practice" }),
      ui.practiceSetup = el("div", { class: "practice-setup contents", children: [ui.exerciseSelect, ui.sessionControls] }),
      ui.practiceTransport = el("div", { class: "practice-transport ml-auto flex items-center gap-3", children: [
        el("span", { class: "flex items-center gap-2 text-xs text-fog2", children: [
          ui.liveDot,
          ui.status,
          el("span", { class: "hidden sm:inline", children: [ui.levelBarText] }),
        ] }),
        ui.transportBtn,
      ] }),
      ui.storageNotice = el("p", { class: "text-xs text-fog2 w-full", attrs: { role: "status", hidden: "" } }),
    ] }),
  ] });
}

export function buildSequenceControls(surface: PracticeSurface) {
  const segments = el('div', { attrs: { 'aria-label': 'Sequence controls' } });
  for (const [action, label] of [['previous', 'Previous'], ['next', 'Next'], ['finish', 'Finish']] as const) {
    segments.appendChild(el('button', { text: label, attrs: { type: 'button' }, on: { click: () => segmentAction(surface, action) } }));
  }
  segments.hidden = true;
  surface.slots.transportRow.appendChild(segments);
  surface.run.sequenceControls = segments;
}
