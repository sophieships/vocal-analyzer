import { application } from './application/bootstrap';
import { ApplicationError, type Contracts } from './application/contracts';
import * as L from './practice-logic';
import { registry, type PracticeSlots } from './practice/registry';
import { createTargetSketch } from './practice/target-sketch';
import { createRecapDecision } from './practice/recap-decision';
import { buildRecap } from './practice/recap-panel';
import { createFeedbackFading, savedFeedbackMode } from './practice/feedback-fading';
import { createLibraryLoader } from './practice/library-loader';
import type { PracticeState, PracticeUI } from './practice/types';
import { applyResonanceUnit, loadReferenceRanges, loadTarget, pitchRamp, pitchReading, renderTargetAside, resonanceUnit, takeBands } from './practice/goal-bands';
import type { PracticeSurface, TakeRun } from './practice/surface';
import { createLiveReadouts, handlePacket, renderLive } from './practice/live-feed';
import { finishSession, loadPracticeRecords } from './practice/take-finish';
import { freezeTake, start } from './practice/take-start';
import { clearSessionPanel, confirmPracticeDownload, persistExposure, segmentAction, setStartLabel, showGauges, stop, syncTransport } from './practice/transport';
import { updateBands } from './practice/live-gauges';
import { buildGaugePanel, rebuildGauges, renderReferenceNote, syncGaugePicker } from './practice/gauge-panel';
import { buildSequenceControls, buildSessionControls, buildTransportControls } from './practice/transport-bar';
import { buildHero } from './practice/cockpit';
import { takeKeys } from './practice/practice-controls';
import { setPeek } from './practice/glance-peek';
import { genderPrefs } from './gender-prefs';
import { createTakeFigures } from './practice/take-figures';
import { watchSavedAnalysis } from './practice/saved-analysis';
import { createMicrophone } from './practice/microphone';
import type { TakeInterruption } from './practice/interruptions';
import { prefs as P } from './prefs';
import { el } from './shared/dom-helpers';
import { runtimeUsableWithoutAsking } from './runtime-consent';
import { pageOutline } from './page-outline';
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
  pitchReferences: null,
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
  voiceStartMs: 0,
  stoppedAtMs: 0,
  levels: [],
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
const targetSketch = createTargetSketch({ state, ui, confirmDownload: () => confirmPracticeDownload(ui) });
const decision = createRecapDecision({ state, ui, writer: () => run.takeWriter, releaseWriter: () => { run.takeWriter = null; }, practice: () => run.takePractice,
  setStatus, clearSessionPanel: () => clearSessionPanel(surface), showGauges: () => showGauges(surface), showTakeNumbers: () => figures.show(), advanceStage: () => advanceStage(surface), loadPracticeRecords: () => loadPracticeRecords(state), watchSavedAnalysis: jobId => watchSavedAnalysis(ui, jobId) });
const figures = createTakeFigures({ state, ui });
const fading = createFeedbackFading({ state, ui, machine: () => run.takeSegmentMachine,
  endingFeedback: () => run.endingFeedback, stageKind: () => effectiveStageKind(state), persistExposure: () => persistExposure(surface), setStatus,
  showMode: (mode, locked) => ui.feedbackChip?.set(mode, locked) });
const { applyFeedbackMode } = fading;
const library = createLibraryLoader({ state, ui, runtimeUsable: runtimeUsableWithoutAsking, updateExerciseInfo: () => updateExerciseInfo(surface), applyActiveStage: () => applyActiveStage(surface) });
const { loadExercises, reloadExercisesAfterTake } = library;

const readouts = createLiveReadouts(state);

// The gauges the ring block can carry (catalog: ring.allowed_fields).
var GAUGE_DEFS = createGaugeDefs({
  state, takeBands: () => takeBands(state), pitchReading: value => pitchReading(state, value), pitchRamp: () => pitchRamp(state), pitchDisplay: readouts.pitchDisplay, dispersionDisplay: readouts.dispersionDisplay,
  exercise: () => state.take ? state.takeDefinition : state.exercisesById[state.exercise] ?? null,
});
const surface: PracticeSurface = {
  state, ui, run, slots: undefined as unknown as PracticeSlots, readouts, microphone: undefined as unknown as ReturnType<typeof createMicrophone>,
  gaugeDefs: GAUGE_DEFS, targetSketch, figures, fading, library, decision, setStatus,
};

// The registry modules place their own parts for the layout (a chain step above the gauges).
// Moving a node drops focus from a control inside it, so the control that had focus gets it back.
function placeForLayout() {
  var focused = document.activeElement;
  registry.call('onLayout', phoneLayout?.matches ? "phone" : "desktop", surface.slots, state);
  if (focused instanceof HTMLElement && focused !== document.activeElement) focused.focus();
}

function build() {
  while (view.firstChild) view.removeChild(view.firstChild);
  var main = el("main", { class: "va-practice" });
  ui.main = main;
  // The take's notices sit at the top of the content column: the browser's prompt, an interruption.
  ui.noticeSlot = el("div", { class: "va-practice__notices" });
  surface.microphone = createMicrophone({ noticeSlot: ui.noticeSlot, main, setStartLabel: label => setStartLabel(surface, label) });
  buildTransportControls(surface);
  buildSessionControls(surface);
  buildGaugePanel(surface);
  ui.recapPanel = buildRecap(ui, decision);
  // After a save, where the take went: the practice log lives on Home.
  ui.savedNoteText = el("span", { text: "Saved to your practice log. ", attrs: { role: "status" } });
  ui.savedNote = el("p", { class: "text-sm text-fog mt-5", style: "display:none", children: [
    ui.savedNoteText,
    el("a", { class: "edit-pencil", text: "View it on Home →", attrs: { href: "#home" } }),
  ] });
  main.append(ui.storageNotice, buildHero(surface));
  surface.slots = {
    sessionPanel: ui.gaugePanel, transportRow: ui.takeRow, gaugeZone: ui.gaugeZone,
    recapHeadline: ui.recapHeadline, recapNumbers: ui.recapNumbers,
    recapAfterNumbers: ui.recapAfterNumbers, recapDecision: ui.recapDecision, asideFooter: el("div"), main,
  };
  main.querySelector("aside")!.appendChild(surface.slots.asideFooter);
  view.append(main, ui.transport.root);

  buildSequenceControls(surface);
  registry.build(surface.slots, state, { syncTransport: () => syncTransport(surface), reloadExercises: reloadExercisesAfterTake, applyFeedbackMode });
  placeForLayout();
  if (phoneLayout) phoneLayout.addEventListener("change", placeForLayout);
  rebuildGauges(surface);
  applyFeedbackMode(); // seed data-fb from the default before prefs resolve
}

// Resolves whether the goal changed since the last load; a change reloads the list with a new plan.
function loadProfileName(): Promise<boolean> {
  return application.getConfig().then(function (cfg) {
    var goalChanged = state.goalProfile !== undefined && cfg.goal_profile !== state.goalProfile;
    state.goalProfile = cfg.goal_profile;
    renderTargetAside(state, ui);
    if (goalChanged) reloadExercisesAfterTake();
    if (state.ready && isActive()) showLoader(false);
    return goalChanged;
  }).catch(function (err) {
    console.warn("Practice profile name load failed; provenance stays generic.", err);
    return false;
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
  // Reveal with "flex", not "": the outline's column layout relies on
  // display:flex from its style string, and .style.display = "" wipes it.
  if (ui.loader) ui.loader.style.display = on ? "flex" : "none";
  if (ui.transport) ui.transport.root.style.display = on ? "none" : "";
  if (ui.main) ui.main.style.display = on ? "none" : "";
}

function activate() {
  if (!ui.gaugesRow) build();
  void genderPrefs.ready();
  P.load().then(() => registry.call('onActivate', P.get()!, state), error => {
    console.warn("Practice module activation skipped: preferences could not load.", error);
  });
  targetSketch.recheckCapability();
  if (state.ready) {
    // Revisit: targets are cached, so reveal immediately, then refresh each
    // visit in case a band was edited in Settings, or a recording saved or a backup
    // imported elsewhere moved the pitch anchor. Without a goal change the list
    // refresh keeps today's plan.
    showLoader(false);
    updateBands(state);
    loadTarget(surface);
    loadProfileName().then(function (goalChanged) { if (!goalChanged) void reloadExercisesAfterTake(true); });
    if (!state.pitchReferences) loadReferenceRanges(state).then(() => renderReferenceNote(state, ui));
    loadPracticeRecords(state);
    renderTargetAside(state, ui);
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
    renderTargetAside(state, ui);
    state.ready = true;
    if (isActive()) showLoader(false);
  }
  var prefs = P.load();
  Promise.allSettled([prefs, loadTarget(surface), loadProfileName(),
    loadReferenceRanges(state).then(() => renderReferenceNote(state, ui))]).then(reveal);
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
  if (ui.transport) syncTransport(surface); // the Running header belongs to #practice
});
// Space starts a take and Esc stops it while #practice shows; during a take Space peeks in Glance.
takeKeys({ active: () => isActive() && !!ui.transport, taking: () => state.running || state.starting,
  start: () => start(surface), stop: () => stop(surface), peek: on => { if (ui.main) setPeek(ui.main, on); } });

// Follow the saved gauge choice (preferences.layout.practice ring fields)
// wherever it changes — boot load, this surface's picker, or another tab.
if (P && P.subscribe) {
  P.subscribe(function (prefs) {
    renderTargetAside(state, ui); // override edits change the band's provenance line
    // Follow the saved feedback mode (this surface's control, boot, or another tab).
    if (!state.take) state.feedbackMode = savedFeedbackMode(prefs);
    applyFeedbackMode();
    // Follow the resonance display unit (Settings display pref) live: reshape
    // the built gauge/aside readouts without a rebuild when it flips.
    var unit = resonanceUnit();
    if (unit !== state.resonanceUnit) {
      state.resonanceUnit = unit;
      if (ui.gaugesRow) applyResonanceUnit(state);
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
// The target line names the profile, and the gauge draws the reference ranges with their honesty
// line, only while Practice's gender coding is on.
genderPrefs.subscribe(() => {
  renderTargetAside(state, ui);
  updateBands(state);
  renderReferenceNote(state, ui);
});
if (isActive()) activate();

export const practice = { activate: activate };

export const practiceTestHooks = {
  registry,
  reloadExercisesAfterTake,
  loadExercises,
  syncTransport: () => syncTransport(surface),
  finishSession: (interruption?: TakeInterruption) => finishSession(surface, interruption),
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
