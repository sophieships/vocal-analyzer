import { application } from './application/bootstrap';
import { ApplicationError, type Contracts } from './application/contracts';
import * as L from './practice-logic';
import { registry, type PracticeSlots } from './practice/registry';
import { createTargetSketch } from './practice/target-sketch';
import { createRecapDecision } from './practice/recap-decision';
import { buildRecap } from './practice/recap-panel';
import { createFeedbackFading, savedFeedbackMode } from './practice/feedback-fading';
import { createLibraryLoader } from './practice/library-loader';
import type { GaugeDefinition, PracticeState, PracticeUI } from './practice/types';
import { applyResonanceUnit, loadTarget, pitchReading, renderTargetAside, resonanceUnit, takeBands, updateProvenance } from './practice/goal-bands';
import type { PracticeSurface, TakeRun } from './practice/surface';
import { createLiveReadouts, handlePacket, renderLive } from './practice/live-feed';
import { finishSession, loadPracticeRecords } from './practice/take-finish';
import { freezeTake, start } from './practice/take-start';
import { clearSessionPanel, confirmPracticeDownload, persistExposure, segmentAction, showGauges, stop, syncTransport } from './practice/transport';
import { updateBands } from './practice/live-gauges';
import { buildGaugePanel, rebuildGauges, syncGaugePicker } from './practice/gauge-panel';
import { buildBar, buildSequenceControls, buildSessionControls, buildTransportControls } from './practice/transport-bar';
import { buildAsideHandles, buildGoalChoice, buildHero, buildTraceSection } from './practice/cockpit';
import { createTakeFigures } from './practice/take-figures';
import { watchSavedAnalysis } from './practice/saved-analysis';
import { prefs as P } from './prefs';
import { el } from './shared/dom-helpers';
import { pageOutline } from './page-outline';
import { authErrorMessage } from './shared/auth-fetch';
import { phoneLayout } from './phone-layout';
import { createGaugeDefs } from './practice/gauge-defs';
import { advanceStage, applyActiveStage, effectiveStageKind, updateExerciseInfo } from './practice/session-ladder';

const view = document.getElementById("practice-view")!;

// ── state ──────────────────────────────────────────────────────────────────
var state: PracticeState = {
  ready: false,
  running: false,
  starting: false,
  cancelStartup: false,
  finishing: false,
  client: null,
  target: null,
  targetLoadFailed: false,
  targetLoaded: false,
  resonanceTarget: null, // {low, high} dispersion band, or null (profile targets nothing)
  take: null, takeDefinition: null, takeResonanceTarget: null, takeTargetLoadFailed: false,
  segmentCursors: new Map(), libraryProfile: null,
  targets: { targets: {}, target_directions: {}, near_margins: {} },
  resonanceUnit: "dispersion_hz", // display.resonance_unit — Hz (default) or VTL cm
  exercise: "",
  exercisesById: {},
  exercisesLoaded: false,
  exercisesLoading: false,
  exercisesStale: false,
  exercisesKeepPlan: false,
  pitchSamples: [],
  dispersionSamples: [],
  trace: [],
  resonanceTrace: [],
  live: null,
  heldJobId: null,
  startMs: 0,
  stoppedAtMs: 0,
  voicedS: 0,
  pitchScoredS: 0, // voiced pitch time after uncertain prior overrides are removed
  inTargetS: 0, // voiced time spent inside the pitch band this take
  audioS: 0, // streamed audio this take
  clippedS: 0, // streamed audio time whose samples clipped
  gaugeFields: ["f0"], // ring block fields from preferences.layout.practice
  gauges: [],
  plan: null,
  sessionMachine: null,
  feedbackMode: "guide",
  contour: { active: false, id: null, duration: 0, min: 0, max: 0, within: 0, scored: 0, points: [], lastDot: null, reason: null },
  selfRating: null,
  practiceRecords: [],
  practiceRecordsFailed: false,
};
// DOM handles created in build()
var ui = {} as PracticeUI;
const run: TakeRun = {
  takeWriter: null,
  takePractice: {},
  endingFeedback: null,
  takeSegmentMachine: null,
  takeGeneration: 0,
  sequenceControls: undefined,
  recapAudioArtifact: null,
  recapLock: null,
};
const targetSketch = createTargetSketch({ state, ui, confirmDownload: verb => confirmPracticeDownload(ui, verb) });
const decision = createRecapDecision({ state, ui, writer: () => run.takeWriter, releaseWriter: () => { run.takeWriter = null; }, practice: () => run.takePractice,
  setStatus, clearSessionPanel: () => clearSessionPanel(surface), showGauges: () => showGauges(surface), showTakeNumbers: () => figures.show(), advanceStage: () => advanceStage(surface), loadPracticeRecords: () => loadPracticeRecords(state), watchSavedAnalysis: jobId => watchSavedAnalysis(ui, jobId) });
const figures = createTakeFigures({ state, ui, pitchBand: () => takeBands(state).target });
const fading = createFeedbackFading({ state, ui, machine: () => run.takeSegmentMachine,
  endingFeedback: () => run.endingFeedback, stageKind: () => effectiveStageKind(state), persistExposure: () => persistExposure(surface), setStatus });
const { applyFeedbackMode } = fading;
const library = createLibraryLoader({ state, ui,
  confirmDownload: verb => confirmPracticeDownload(ui, verb), updateExerciseInfo: () => updateExerciseInfo(surface), applyActiveStage: () => applyActiveStage(surface) });
const { loadExercises, reloadExercisesAfterTake } = library;

const readouts = createLiveReadouts(state);

// The gauges the ring block can carry (catalog: ring.allowed_fields).
var GAUGE_DEFS = createGaugeDefs({
  state, takeBands: () => takeBands(state), pitchReading: value => pitchReading(state, value), pitchDisplay: readouts.pitchDisplay, dispersionDisplay: readouts.dispersionDisplay,
  exercise: () => state.take ? state.takeDefinition : state.exercisesById[state.exercise] ?? null,
});
const surface: PracticeSurface = {
  state, ui, run, slots: undefined as unknown as PracticeSlots, readouts,
  gaugeDefs: GAUGE_DEFS, targetSketch, figures, fading, library, decision, setStatus,
};

// Phones show the guided-session controls on a row under Start/Stop and the
// gauge and feedback pickers under the gauges. Both move in the DOM, not by
// CSS `order`, so Tab follows the order on screen (#721).
// Moving a node drops focus from a control inside it, so the control that had
// focus gets it back.
function placeForLayout() {
  var focused = document.activeElement;
  if (phoneLayout && phoneLayout.matches) {
    ui.practiceTransport.after(ui.sessionControls);
    ui.gaugePanel.appendChild(ui.gaugeControls);
  } else {
    ui.practiceSetup.appendChild(ui.sessionControls);
    ui.gaugePanel.insertBefore(ui.gaugeControls, ui.gaugeZone);
  }
  registry.call('onLayout', phoneLayout?.matches ? "phone" : "desktop", surface.slots, state);
  if (focused instanceof HTMLElement && focused !== document.activeElement) focused.focus();
}

function build() {
  while (view.firstChild) view.removeChild(view.firstChild);
  buildTransportControls(surface);
  buildAsideHandles(ui);
  buildGaugePanel(surface);
  ui.recapPanel = buildRecap(ui, decision, () => start(surface));
  // Post-save confirmation that says where the session went (it reads as
  // lost otherwise — the practice log lives on Home, not on this surface).
  ui.savedNoteText = el("span", { text: "Saved to your practice log. ", attrs: { role: "status" } });
  ui.savedNote = el("p", { class: "text-sm text-fog mt-5", style: "display:none", children: [
    ui.savedNoteText,
    el("a", { class: "edit-pencil", text: "View it on Home →", attrs: { href: "#home" } }),
  ] });

  buildSessionControls(surface);

  var main = el("main", { class: "va-practice max-w-[1180px] mx-auto px-6" });

  buildBar(ui);
  view.appendChild(ui.bar);

  main.appendChild(buildHero(surface));

  main.appendChild(buildTraceSection(ui));
  surface.slots = {
    sessionPanel: ui.gaugePanel, transportRow: ui.practiceSetup, gaugeZone: ui.gaugeZone,
    recapHeadline: ui.recapHeadline, recapNumbers: ui.recapNumbers,
    recapAfterNumbers: ui.recapAfterNumbers, asideFooter: el("div"), main,
  };
  main.querySelector("aside")!.appendChild(surface.slots.asideFooter);
  ui.main = main;
  view.appendChild(main);

  buildGoalChoice(ui);
  view.appendChild(ui.goalChoice);
  buildSequenceControls(surface);
  registry.build(surface.slots, state, { syncTransport: () => syncTransport(surface), reloadExercises: reloadExercisesAfterTake, applyFeedbackMode });
  placeForLayout();
  if (phoneLayout) phoneLayout.addEventListener("change", placeForLayout);
  rebuildGauges(surface);
  applyFeedbackMode(); // seed data-fb from the default before prefs resolve
}

function loadProfileName() {
  return application.getConfig().then(function (cfg) {
    var goalChanged = state.goalProfile !== undefined && cfg.goal_profile !== state.goalProfile;
    state.goalProfile = cfg.goal_profile;
    state.goalProfileChosen = cfg.goal_profile_chosen;
    updateProvenance(state, ui);
    if (goalChanged) reloadExercisesAfterTake();
    if (state.ready && isActive()) showLoader(false);
    if (!cfg.goal_profile_chosen) return loadGoalChoices();
  }).catch(function (err) {
    console.warn("Practice profile name load failed; provenance stays generic.", err);
  });
}

// ── first-run goal choice ──────────────────────────────────────────────────

// Until a goal profile is chosen, Practice asks for one in place of the
// cockpit, so it never shows a target band for a profile nobody picked.
function loadGoalChoices() {
  return application.getProfiles().then(function (data) {
    var buttons = ui.goalChoiceButtons;
    while (buttons.firstChild) buttons.removeChild(buttons.firstChild);
    data.profiles.forEach(function (profile) {
      buttons.appendChild(el("button", {
        class: "btn-ghost rounded-xl px-4 h-10 text-sm", text: profile.display_name,
        attrs: { type: "button", "data-profile": profile.key },
        on: { click: function () { chooseGoal(profile.key); } },
      }));
    });
  }).catch(function (err) {
    console.warn("Practice goal profiles failed to load", err);
    ui.goalChoiceError.textContent = "Couldn't load the goals — reload the page to try again.";
  });
}

function setGoalChoiceDisabled(disabled: boolean) {
  ui.goalChoiceButtons.querySelectorAll("button").forEach(function (button) { button.disabled = disabled; });
}

function chooseGoal(profileKey: string) {
  setGoalChoiceDisabled(true);
  ui.goalChoiceError.textContent = "";
  application.updateConfig({ goal_profile: profileKey }).then(function (cfg) {
    state.goalProfile = cfg.goal_profile;
    state.goalProfileChosen = cfg.goal_profile_chosen;
    updateProvenance(state, ui);
    loadExercises(true);
    // The targets come from the profile just saved; reveal once they load.
    return loadTarget(surface).then(function () {
      if (isActive()) showLoader(false);
    });
  }, function (err: unknown) {
    console.warn("Practice goal choice failed to save", err);
    ui.goalChoiceError.textContent = authErrorMessage(err instanceof ApplicationError ? err.status : undefined)
      || "Couldn't save your goal — try again.";
    setGoalChoiceDisabled(false);
  });
}

// ── transport ──────────────────────────────────────────────────────────────
function setStatus(msg: string) { ui.status.textContent = msg; }

// ── activation ─────────────────────────────────────────────────────────────

// Until its targets are ready, Practice shows the outline of its transport
// bar and cockpit in place of the gauges, so they appear once, fully
// populated, instead of drawing a default band that jumps to the loaded one.
function showLoader(on: boolean) {
  if (on && !ui.loader) {
    ui.loader = pageOutline("Loading your practice targets", [{ height: 52 }, { height: 300, columns: 2 }]);
    ui.loader.classList.add("max-w-[1180px]", "mx-auto", "px-6");
    view.appendChild(ui.loader);
  }
  var asking = !on && state.goalProfileChosen === false;
  // Reveal with "flex", not "": the outline's column layout relies on
  // display:flex from its style string, and .style.display = "" wipes it.
  if (ui.loader) ui.loader.style.display = on ? "flex" : "none";
  if (ui.goalChoice) ui.goalChoice.style.display = asking ? "" : "none";
  if (ui.bar) ui.bar.style.display = on || asking ? "none" : "";
  if (ui.main) ui.main.style.display = on || asking ? "none" : "";
}

function activate() {
  if (!ui.gaugesRow) build();
  P.load().then(() => registry.call('onActivate', P.get()!, state), error => {
    console.warn("Practice module activation skipped: preferences could not load.", error);
  });
  targetSketch.recheckCapability();
  if (state.ready) {
    // Revisit: targets are cached, so reveal immediately, then refresh each
    // visit in case a band was edited in Settings.
    showLoader(false);
    updateBands(state);
    loadTarget(surface);
    loadExercises();
    loadProfileName();
    loadPracticeRecords(state);
    updateProvenance(state, ui);
    return;
  }
  // First visit: hold the loader until prefs (which gauges to show, applied by
  // the prefs subscriber), the target band, and the profile name resolve, then
  // reveal the fully-populated cockpit once. allSettled (not all) reveals even
  // if a fetch fails; the safety timer guards against a hung request.
  showLoader(true);
  loadExercises(); // non-blocking: fills the (closed) exercise select in place
  loadPracticeRecords(state); // non-blocking: seeds the recap's "vs recent" delta
  var revealed = false;
  function reveal() {
    if (revealed) return;
    revealed = true;
    updateBands(state); // draw the real band arc on the prefs-resolved gauges
    updateProvenance(state, ui);
    state.ready = true;
    if (isActive()) showLoader(false);
  }
  var prefs = P.load();
  Promise.allSettled([prefs, loadTarget(surface), loadProfileName()]).then(reveal);
  setTimeout(reveal, 4000);
}
function isActive() { return (window.location.hash || "").replace(/^#/, "") === "practice"; }
window.addEventListener("hashchange", function () {
  if (isActive()) { activate(); return; }
  // Navigating away mid-take used to leave the microphone hot with no
  // visible transport anywhere (the sticky bar lives inside this view).
  // Stop the take instead: the server finalizes the audio into a held job
  // and the recap renders into the hidden view, waiting for the user's
  // return — nothing is silently discarded. A startup-phase leave CANCELS:
  // the cancelStartup token is set before the stop so every terminal the
  // teardown can reach — a stop/discard ack, the too-short error frame a
  // zero-audio stop provokes, or the start-promise rejection — resets the
  // startup with the cancel story instead of minting a recap or blaming a
  // recording that never existed (nothing was practiced, so there is
  // nothing to decide about; a started ack racing the stop is refused by
  // onStarted's own token check).
  if (state.client && (state.running || state.starting) && !state.finishing) {
    if (state.running) {
      stop(surface);
    } else {
      state.cancelStartup = true;
      state.client.stop();
    }
  }
});

// Follow the saved gauge choice (preferences.layout.practice ring fields)
// wherever it changes — boot load, this surface's picker, or another tab.
if (P && P.subscribe) {
  P.subscribe(function (prefs) {
    updateProvenance(state, ui); // override edits change the band's provenance line
    // Follow the saved feedback mode (this surface's control, boot, or another tab).
    if (!state.take) state.feedbackMode = savedFeedbackMode(prefs);
    applyFeedbackMode();
    // Follow the resonance display unit (Settings display pref) live: reshape
    // the built gauge/aside readouts without a rebuild when it flips.
    var unit = resonanceUnit();
    if (unit !== state.resonanceUnit) {
      state.resonanceUnit = unit;
      if (ui.gaugesRow) applyResonanceUnit(state, ui);
    }
    var fields = L.gaugeFields(prefs && prefs.layout ? prefs.layout.practice : null);
    if (fields.join(",") === state.gaugeFields.join(",")) {
      syncGaugePicker(state, ui);
      return;
    }
    state.gaugeFields = fields;
    rebuildGauges(surface);
  });
}
if (isActive()) activate();

export const practice = { activate: activate };

export const practiceTestHooks = {
  registry,
  reloadExercisesAfterTake,
  loadExercises,
  syncTransport: () => syncTransport(surface),
  finishSession: (notice?: string) => finishSession(surface, notice),
  handlePacket: (packet: Contracts["RealtimePacket"]) => handlePacket(surface, packet),
  renderLive: () => renderLive(surface),
  applyFeedbackMode: applyFeedbackMode,
  watchSavedAnalysis: (jobId: string) => watchSavedAnalysis(ui, jobId),
  renderTargetAside: () => renderTargetAside(state, ui),
  freezeTake: () => freezeTake(surface),
  segmentAction: (action: 'next' | 'previous' | 'finish') => segmentAction(surface, action),
  state: state,
  ui: ui,
};
