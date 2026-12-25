import { application } from './application/bootstrap';
import type { Contracts } from './application/contracts';
import * as L from './practice-logic';
import { registry, type PracticeSlots } from './practice/registry';
import { createRecapDecision } from './practice/recap-decision';
import { buildRecap } from './practice/recap-panel';
import { createFeedbackFading, savedFeedbackMode } from './practice/feedback-fading';
import { createLibraryLoader } from './practice/library-loader';
import type { PracticeState, PracticeUI } from './practice/types';
import {
  applyResonanceUnit,
  loadTarget,
  pitchReading,
  renderGoalBand,
  resonanceUnit,
  takeBands,
} from './practice/goal-bands';
import type { PracticeSurface, TakeRun } from './practice/surface';
import { createLiveReadouts, handlePacket, renderLive } from './practice/live-feed';
import { loadPracticeRecords } from './practice/take-finish';
import { freezeTake, seedRecap, seedRunning, start } from './practice/take-start';
import { takeBusy, takeState, type TakeInterruption } from './practice/take-machine';
import {
  clearSessionPanel,
  confirmPracticeDownload,
  persistExposure,
  segmentAction,
  setStartLabel,
  showGauges,
  stop,
  syncTransport,
} from './practice/transport';
import { updateBands } from './practice/live-gauges';
import { buildGaugePanel, rebuildGauges, syncGaugePicker } from './practice/gauge-panel';
import {
  buildSequenceControls,
  buildSessionControls,
  buildTransportControls,
} from './practice/transport-bar';
import { buildHero } from './practice/cockpit';
import { takeKeys } from './practice/practice-controls';
import { setPeek } from './practice/glance-peek';
import { createTakeFigures } from './practice/take-figures';
import {
  applySavedResonanceUnit,
  savedTakeAway,
  watchSavedAnalysis,
} from './practice/saved-analysis';
import { createMicrophone } from './practice/microphone';
import { prefs as P } from './prefs';
import { el } from './shared/dom-helpers';
import { runtimeUsableWithoutAsking } from './runtime-consent';
import { pageOutline } from './page-outline';
import { phoneLayout } from './phone-layout';
import { focusRenderedRoute, parseRoute } from './studio/routes';
import { createGaugeDefs } from './practice/gauge-defs';
import {
  applyActiveStage,
  effectiveStageKind,
  railLocked,
  resolveStage,
  updateExerciseInfo,
} from './practice/session-ladder';

const view = document.getElementById('practice-view')!;

// ── state ──────────────────────────────────────────────────────────────────
const state: PracticeState = {
  ready: false,
  liveTake: null,
  target: null,
  targetLoadFailed: false,
  targetLoaded: false,
  resonanceTarget: null, // {low, high} dispersion band, or null (profile targets nothing)
  take: null,
  takeDefinition: null,
  takeResonanceTarget: null,
  takeTargetLoadFailed: false,
  segmentCursors: new Map(),
  libraryProfile: null,
  targets: { targets: {}, target_directions: {}, near_margins: {} },
  resonanceUnit: 'dispersion_hz', // display.resonance_unit — Hz (default) or VTL cm
  exercise: '',
  exercisesById: {},
  exercisesLoaded: false,
  exercisesLoading: false,
  exercisesStale: false,
  exercisesKeepPlan: false,
  pitchSamples: [],
  audibleSibilantS: 0,
  dispersionSamples: [],
  trace: [],
  resonanceTrace: [],
  takeTrace: [],
  live: null,
  startMs: 0,
  voiceStartMs: 0,
  levels: [],
  voicedS: 0,
  pitchScoredS: 0, // voiced pitch time excluding ambiguous frames
  inTargetS: 0, // voiced time spent inside the pitch band this take
  audioS: 0, // streamed audio this take
  clippedS: 0, // streamed audio time whose samples clipped
  gaugeFields: ['f0'], // ring block fields from preferences.layout.practice
  gauges: [],
  plan: null,
  sessionMachine: null,
  feedbackMode: 'guide',
  contour: {
    active: false,
    id: null,
    duration: 0,
    min: 0,
    max: 0,
    within: 0,
    scored: 0,
    points: [],
    lastDot: null,
    reason: null,
  },
  selfRating: null,
  practiceRecords: [],
  practiceRecordsFailed: false,
};
// DOM handles created in build()
const ui = {} as PracticeUI;
let consentRoute = new AbortController();
const consentSignal = () => consentRoute.signal;
const run: TakeRun = {
  takeWriter: null,
  takePractice: {},
  endingFeedback: null,
  takeSegmentMachine: null,
  takeExposure: null,
  takeGeneration: 0,
  sequenceControls: undefined,
  recapAudioArtifact: null,
  recapLock: null,
};
const savedFollow = {
  ui,
  unit: () => state.resonanceUnit,
  away: () => !isActive(),
  syncTransport: () => syncTransport(surface),
  runtimeAgreed: (signal: AbortSignal) => confirmPracticeDownload(ui, signal),
};
const decision = createRecapDecision({
  state,
  ui,
  writer: () => run.takeWriter,
  releaseWriter: () => {
    run.takeWriter = null;
  },
  practice: () => run.takePractice,
  setStatus,
  clearSessionPanel: () => clearSessionPanel(surface),
  showGauges: () => showGauges(surface),
  showTakeNumbers: () => figures.show(),
  resolveStage: (outcome, switchToFree) => resolveStage(surface, outcome, switchToFree),
  reloadDeferred: () => library.reloadDeferred(),
  loadPracticeRecords: () => {
    void loadPracticeRecords(state);
  },
  watchSavedAnalysis: (jobId, name) => watchSavedAnalysis(savedFollow, jobId, name),
  consentSignal,
  analyzerAgreed: async (signal) => {
    if (await runtimeUsableWithoutAsking()) return true;
    return confirmPracticeDownload(ui, signal);
  },
});
const figures = createTakeFigures({ state, ui });
const fading = createFeedbackFading({
  state,
  ui,
  machine: () => run.takeExposure,
  endingFeedback: () => run.endingFeedback,
  stageKind: () => effectiveStageKind(state),
  persistExposure: () => persistExposure(surface),
  setStatus,
  showMode: (mode, locked) => ui.feedbackChip?.set(mode, locked),
});
const { applyFeedbackMode } = fading;
const library = createLibraryLoader({
  state,
  ui,
  updateExerciseInfo: () => updateExerciseInfo(surface),
  applyActiveStage: () => applyActiveStage(surface),
  railLocked: () => railLocked(state),
});
const { loadExercises, reloadExercisesAfterTake } = library;

const readouts = createLiveReadouts(state);

// The gauges the ring block can carry (catalog: ring.allowed_fields).
const GAUGE_DEFS = createGaugeDefs({
  state,
  takeBands: () => takeBands(state),
  pitchReading: (value) => pitchReading(state, value),
  pitchDisplay: readouts.pitchDisplay,
  dispersionDisplay: readouts.dispersionDisplay,
  exercise: () =>
    state.take ? state.takeDefinition : (state.exercisesById[state.exercise] ?? null),
});
const surface: PracticeSurface = {
  state,
  ui,
  run,
  // eslint-disable-next-line no-restricted-syntax -- initialized immediately after surface creation
  slots: undefined as unknown as PracticeSlots,
  readouts,
  // eslint-disable-next-line no-restricted-syntax -- initialized immediately after surface creation
  microphone: undefined as unknown as ReturnType<typeof createMicrophone>,
  gaugeDefs: GAUGE_DEFS,
  figures,
  fading,
  library,
  decision,
  setStatus,
};

// The registry modules place their own parts for the layout (a chain step above the gauges).
// Moving a node drops focus from a control inside it, so the control that had focus gets it back.
function placeForLayout() {
  const focused = document.activeElement;
  registry.call('onLayout', phoneLayout?.matches ? 'phone' : 'desktop', surface.slots, state);
  if (focused instanceof HTMLElement && focused !== document.activeElement) focused.focus();
}

function build() {
  while (view.firstChild) view.removeChild(view.firstChild);
  const main = el('main', { class: 'va-practice' });
  ui.main = main;
  // The take's notices sit at the top of the content column: the browser's prompt, an interruption.
  ui.noticeSlot = el('div', { class: 'va-practice__notices' });
  surface.microphone = createMicrophone({
    noticeSlot: ui.noticeSlot,
    main,
    setStartLabel: (label) => setStartLabel(surface, label),
  });
  buildTransportControls(surface);
  buildSessionControls(surface);
  buildGaugePanel(surface);
  ui.recapPanel = buildRecap(ui, decision);
  main.append(ui.storageNotice, buildHero(surface));
  surface.slots = {
    sessionPanel: ui.gaugePanel,
    transportRow: ui.takeRow,
    gaugeZone: ui.gaugeZone,
    recapHeadline: ui.recapHeadline,
    recapNumbers: ui.recapNumbers,
    recapAfterNumbers: ui.recapAfterNumbers,
    recapDecision: ui.recapDecision,
    asideFooter: el('div', { class: 'va-practice__extras-slot' }),
    main,
  };
  ui.extras.appendChild(surface.slots.asideFooter);
  view.append(main, ui.transport.root);

  buildSequenceControls(surface);
  registry.build(surface.slots, state, {
    syncTransport: () => syncTransport(surface),
    reloadExercises: reloadExercisesAfterTake,
    applyFeedbackMode,
    moveSegment: (action) => segmentAction(surface, action),
  });
  placeForLayout();
  if (phoneLayout) phoneLayout.addEventListener('change', placeForLayout);
  rebuildGauges(surface);
  applyFeedbackMode(); // seed data-fb from the default before prefs resolve
}

// Resolves whether the goal changed since the last load; a change reloads the list with a new plan.
function loadProfileName(): Promise<boolean> {
  return application
    .getConfig()
    .then(function (cfg) {
      const goalChanged = state.goalProfile !== undefined && cfg.goal_profile !== state.goalProfile;
      state.goalProfile = cfg.goal_profile;
      renderGoalBand(state, ui);
      if (goalChanged) void reloadExercisesAfterTake();
      if (state.ready && isActive()) showLoader(false);
      return goalChanged;
    })
    .catch(function (err) {
      console.warn('Practice profile name load failed; provenance stays generic.', err);
      return false;
    });
}

// ── transport ──────────────────────────────────────────────────────────────
function setStatus(msg: string) {
  ui.status.textContent = msg;
}

// ── activation ─────────────────────────────────────────────────────────────

const gaugeRedrawWarning = "Couldn't update your practice gauges.";

// Until its targets are ready, Practice shows the outline of its transport
// bar and cockpit in place of the gauges, so they appear once, fully
// populated, instead of drawing a default band that jumps to the loaded one.
function showLoader(on: boolean) {
  if (on && !ui.loader) {
    ui.loader = pageOutline('Loading your practice targets', [
      { height: 52 },
      { height: 300, columns: 2 },
    ]);
    ui.loader.classList.add('va-practice__outline');
    view.appendChild(ui.loader);
  }
  // Reveal with "flex", not "": the outline's column layout relies on
  // display:flex from its style string, and .style.display = "" wipes it.
  if (ui.loader) ui.loader.style.display = on ? 'flex' : 'none';
  if (ui.transport) ui.transport.root.style.display = on ? 'none' : '';
  if (ui.main) ui.main.style.display = on ? 'none' : '';
}

function activate() {
  if (!ui.gaugesRow) build();
  P.load().then(
    () => registry.call('onActivate', P.get()!, state),
    (error) => {
      console.warn('Practice module activation skipped: preferences could not load.', error);
    }
  );
  if (state.ready) {
    // Revisit: targets are cached, so reveal immediately, then refresh each
    // visit in case a band was edited in Settings, or a recording saved or a backup
    // imported elsewhere moved the pitch anchor. Without a goal change the list
    // refresh keeps today's plan.
    showLoader(false);
    updateBands(state);
    void loadTarget(surface);
    void loadProfileName().then(function (goalChanged) {
      if (!goalChanged) void reloadExercisesAfterTake(true);
    });
    void loadPracticeRecords(state);
    renderGoalBand(state, ui);
    focusRenderedRoute('practice');
    return;
  }
  // First visit: hold the loader until prefs (which gauges to show, applied by
  // the prefs subscriber), the target band, and the profile name resolve, then
  // reveal the fully-populated cockpit once. allSettled (not all) reveals even
  // if a fetch fails; the safety timer guards against a hung request.
  showLoader(true);
  void loadExercises(); // non-blocking: fills the (closed) exercise select in place
  void loadPracticeRecords(state); // non-blocking: seeds the recap's "vs recent" delta
  let revealed = false;
  function reveal() {
    if (revealed) return;
    revealed = true;
    try {
      updateBands(state); // draw the real band arc on the prefs-resolved gauges
      renderGoalBand(state, ui);
      state.ready = true;
      if (ui.status.textContent === gaugeRedrawWarning) setStatus('');
    } catch (error) {
      console.warn('Practice could not draw the initial gauges.', error);
      setStatus(gaugeRedrawWarning);
    } finally {
      if (isActive()) {
        showLoader(false);
        focusRenderedRoute('practice');
      }
    }
  }
  const prefs = P.load();
  void Promise.allSettled([prefs, loadTarget(surface), loadProfileName()]).then(reveal);
  setTimeout(reveal, 4000);
}
function isActive() {
  return parseRoute().route === 'practice';
}
window.addEventListener('hashchange', function () {
  // The saved take's card holds its recording only while Practice shows.
  savedTakeAway(!isActive());
  if (isActive()) {
    activate();
    return;
  }
  const audio = ui.recapPlayer?.audio;
  if (audio && !audio.paused) audio.pause();
  ui.closeComparison?.('leave');
  consentRoute.abort();
  consentRoute = new AbortController();
  // Navigating away mid-take used to leave the microphone hot with no
  // visible transport anywhere (the sticky bar lives inside this view).
  // Stop the take instead: the server finalizes the audio into a held job
  // and the recap renders into the hidden view, waiting for the user's
  // return — nothing is silently discarded. A startup-phase leave cancels:
  // whichever terminal the teardown reaches ends the startup with the cancel
  // story, and a started ack racing the stop is refused (take-machine.ts).
  state.liveTake?.machine.dispatch({ type: 'leave', atMs: Date.now() });
  if (ui.transport) syncTransport(surface); // the Running header belongs to #practice
});
// Space starts a take and Esc stops it while #practice shows; during a take Space peeks in Glance.
takeKeys({
  active: () => isActive() && !!ui.transport,
  taking: () => takeBusy(state),
  start: () => {
    // The circle holds focus from Start to Stop, also when Space started the take from the page.
    if (document.activeElement === document.body) ui.transportBtn.focus({ preventScroll: true });
    start(surface);
  },
  stop: () => stop(surface),
  peek: (on) => {
    if (ui.main) setPeek(ui.main, on);
  },
});

// Follow the saved gauge choice (preferences.layout.practice ring fields)
// wherever it changes — boot load, this surface's picker, or another tab.
if (P && P.subscribe) {
  P.subscribe(function (prefs) {
    renderGoalBand(state, ui); // override edits change the band's provenance line
    // Follow the saved feedback mode (this surface's control, boot, or another tab).
    if (!state.take) state.feedbackMode = savedFeedbackMode(prefs);
    applyFeedbackMode();
    // Follow the resonance display unit (Settings display pref) live: reshape
    // the built gauge/aside readouts without a rebuild when it flips.
    const unit = resonanceUnit();
    if (unit !== state.resonanceUnit) {
      state.resonanceUnit = unit;
      if (ui.gaugesRow) applyResonanceUnit(state);
      applySavedResonanceUnit();
    }
    const fields = L.gaugeFields(prefs && prefs.layout ? prefs.layout.practice : null);
    if (fields.join(',') === state.gaugeFields.join(',')) {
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
  /** Ends a take Stopped at `stoppedAtMs` into its recap, as its save would; resolves once it shows. */
  finishSession: (
    end: {
      stoppedAtMs?: number | null;
      heldJobId?: string | null;
      interruption?: TakeInterruption;
    } = {}
  ) => seedRecap(surface, end),
  seedRunning: () => seedRunning(surface),
  take: () => takeState(state),
  handlePacket: (packet: Contracts['RealtimePacket']) => handlePacket(surface, packet),
  renderLive: () => renderLive(surface),
  applyFeedbackMode: applyFeedbackMode,
  watchSavedAnalysis: (jobId: string, name: string) => watchSavedAnalysis(savedFollow, jobId, name),
  renderGoalBand: () => renderGoalBand(state, ui),
  freezeTake: () => freezeTake(surface),
  segmentAction: (action: 'next' | 'previous' | 'finish') => segmentAction(surface, action),
  state: state,
  ui: ui,
};
