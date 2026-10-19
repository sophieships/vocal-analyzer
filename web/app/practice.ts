import { application } from './application/bootstrap';
import { ApplicationError, type Contracts } from './application/contracts';
import type { AudioArtifact, Subscription } from './application/operations';
import * as L from './practice-logic';
import { registry, type PracticeSlots } from './practice/registry';
import * as SP from './session-plan-logic';
import * as SL from './settings-logic';
import { patchSurfaceDisplays, prefs as P, type Preferences } from './prefs';
import { el, errorMessage, recordingDownloadButton, setAttr, setClass, setText } from './dom-helpers';
import { confirmRuntimeDownload, runtimeConsented, runtimeUsableWithoutAsking } from './runtime-consent';
import { pageOutline } from './page-outline';
import { authErrorMessage } from './auth-fetch';
import { realtimeClient, type RealtimeController } from './realtime-client';
import { app } from './studio/app';
import { home } from './home';
import { studioLibrary } from './studio/studio-library';
import { jobEvents } from './job-events';
import { jobProgressText } from './studio/status-region';
import { phoneLayout } from './phone-layout';
import { takeActivity } from './take-activity';
import type { LayoutBlock } from './application/generated';
import { heldRecapLock, holdLock } from './web-locks';

export type Exercise = Contracts['ExerciseLibrary']['items'][number];
export type Recap = {
  duration: number; summary: ReturnType<typeof L.summarize>;
  exerciseTitle: string | null; exerciseId: string | null; exerciseAdherence: number | null;
  recordId: string; heldJobId: string | null; targetLow: number | null; targetHigh: number | null;
  feedbackMode: string; stageKind: string | null; planId: string | null;
};
export type GaugeDefinition = {key: string; title: string; unit: string; round?: number; info: string; min: number; max: number; band?(): L.Band | null; display(): ReturnType<typeof L.createFeedbackDisplay> | ReturnType<typeof L.createRollingEstimate>};
type GaugeOptions = {phase: string; marker?: number | null; numeral?: number | null; state?: L.FeedbackState | null; label?: string | null; band?: {lo: number; hi: number} | null; ghost?: number | null};
export interface Gauge {
  def: GaugeDefinition;
  band: SVGPathElement; uncertainty: SVGPathElement; prog: SVGPathElement;
  ind: SVGCircleElement; ghost: SVGCircleElement; loLabel: SVGTextElement; hiLabel: SVGTextElement;
  hz: HTMLDivElement; pill: HTMLDivElement; tip: HTMLSpanElement; live: HTMLParagraphElement; root: HTMLDivElement; unitLabel: HTMLSpanElement;
  _lastReadout: string; _lastReadoutMs: number;
  updateBand(): void; renderIdle(label: string): void; render(options: GaugeOptions): void;
}
export interface PracticeState {
  ready: boolean; running: boolean; starting: boolean; cancelStartup: boolean; finishing: boolean;
  client: RealtimeController | null;
  target: L.Band | null; resonanceTarget: L.Band | null; targetLoadFailed: boolean; targetLoaded: boolean;
  take: {exercise: Exercise | null; target: L.Band | null; resonanceTarget: L.Band | null; targetLoadFailed: boolean} | null;
  resonanceUnit: string; exercise: string; exercisesById: Record<string, Exercise>; exercisesLoaded: boolean; exercisesLoading: boolean; exercisesStale: boolean; exercisesKeepPlan: boolean;
  pitchSamples: number[]; dispersionSamples: number[]; trace: Array<number | null>;
  live: {pitchView: L.FeedbackView; centerView: L.RollingView; dispView: L.RollingView; level: ReturnType<typeof L.levelLabel>; levelFillPct: string; clipping: number | null; traceColor: string | null} | null;
  heldJobId: string | null; startMs: number; stoppedAtMs: number; voicedS: number; pitchScoredS: number; inTargetS: number; audioS: number; clippedS: number;
  gaugeFields: string[]; gauges: Gauge[];
  plan: SP.Plan | null; sessionMachine: ReturnType<typeof SP.createSessionMachine> | null; feedbackMode: string;
  contour: {active: boolean; id: string | null; duration: number; min: number; max: number; within: number; scored: number; points: Array<L.Point | null>; lastDot: L.Point | null};
  selfRating: number | null; practiceRecords: Contracts['PracticeRecordList']['items']; practiceRecordsFailed: boolean;
  goalProfile?: string; goalProfileChosen?: boolean; lastSummary?: Recap | null;
}
interface PracticeUI {
  transportBtn: HTMLButtonElement;
  transportLabel: HTMLSpanElement;
  status: HTMLSpanElement;
  liveDot: HTMLSpanElement;
  exerciseSelect: HTMLSelectElement;
  exerciseTitle: HTMLHeadingElement;
  exerciseCopy: HTMLParagraphElement;
  pitchProvenance: HTMLSpanElement;
  resProvenance: HTMLSpanElement;
  timeInTargetText: HTMLDivElement;
  inTargetPctText: HTMLDivElement;
  targetText: HTMLSpanElement;
  resTargetText: HTMLSpanElement;
  voicedText: HTMLSpanElement;
  durationText: HTMLSpanElement;
  levelFill: HTMLElement;
  levelBar: HTMLDivElement;
  clipText: HTMLDivElement;
  levelBarText: HTMLSpanElement;
  trace: SVGPathElement;
  gaugePicker: HTMLDivElement;
  gaugesRow: HTMLDivElement;
  feedbackControl: HTMLDivElement;
  contourLabel: HTMLSpanElement;
  contourPct: HTMLSpanElement;
  contourTarget: SVGPathElement;
  contourTrace: SVGPathElement;
  contourDot: SVGCircleElement;
  contourStrip: HTMLDivElement;
  peekHint: HTMLParagraphElement;
  gaugeZone: HTMLDivElement;
  blindCard: HTMLDivElement;
  cueText: HTMLParagraphElement;
  cueCard: HTMLDivElement;
  gaugeControls: HTMLDivElement;
  gaugePanel: HTMLDivElement;
  retentionNote: HTMLSpanElement;
  savedNoteText: HTMLSpanElement;
  savedNote: HTMLParagraphElement;
  sessionEntryTitle: HTMLSpanElement;
  sessionEntryBtn: HTMLButtonElement;
  stepPrev: HTMLButtonElement;
  stepNext: HTMLButtonElement;
  stepPips: HTMLSpanElement;
  stepLabel: HTMLSpanElement;
  stepMeta: HTMLSpanElement;
  freePracticeLink: HTMLButtonElement;
  stepper: HTMLSpanElement;
  sessionControls: HTMLSpanElement;
  practiceSetup: HTMLDivElement;
  practiceTransport: HTMLDivElement;
  bar: HTMLDivElement;
  sessionContext: HTMLParagraphElement;
  resTargetLabel: HTMLDivElement;
  timeInTargetLabel: HTMLDivElement;
  inTargetLabel: HTMLDivElement;
  sketchBlock: HTMLDivElement;
  sketchButtons: Record<string, HTMLButtonElement>;
  sketchAudio: HTMLAudioElement;
  sketchNote: HTMLParagraphElement;
  summaryHeadline: HTMLParagraphElement;
  recapAudio: HTMLAudioElement;
  recapAudioGone: HTMLParagraphElement;
  recapPlayer: HTMLDivElement;
  ratingBlock: HTMLDivElement;
  summaryStats: HTMLDivElement;
  recapDelta: HTMLParagraphElement;
  takeQualityNote: HTMLParagraphElement;
  numbersBlock: HTMLDivElement;
  saveBtn: HTMLButtonElement;
  discardBtn: HTMLButtonElement;
  tryAgainBtn: HTMLButtonElement;
  summaryActions: HTMLDivElement;
  saveHint: HTMLParagraphElement;
  saveError: HTMLParagraphElement;
  loader: HTMLDivElement;
  goalChoice: HTMLElement;
  goalChoiceButtons: HTMLDivElement;
  goalChoiceError: HTMLParagraphElement;
  recapPanel: HTMLDivElement;
  recapHeadline: HTMLDivElement;
  recapNumbers: HTMLDivElement;
  recapAfterNumbers: HTMLDivElement;
  main: HTMLElement;
  gaugeButtons: Record<string, HTMLButtonElement>;
  feedbackButtons: Record<string, HTMLButtonElement>;
  ratingDots: HTMLButtonElement[];
}
const view = document.getElementById("practice-view")!;

// Ring geometry: a 270° arc (A0→A1, i.e. 135°→405°); pitch maps linearly along it.
var CX = 150, CY = 150, R = 120, A0 = 135, A1 = 405;
// Fixed display range for the ring + trace axis — covers typical speaking f0
// (low-male through high-female fundamental); independent of the target band.
var PITCH_MIN = 80, PITCH_MAX = 280;
// Resonance gauge range, in formant-dispersion Hz (the family's canonical
// default unit — never a 0-100 score). Wide enough for the live LPC
// estimator's spread and typical adult dispersion bands.
var RES_MIN = 400, RES_MAX = 1600;
// Trace length in packets: 8 s at the 20 ms packet cadence. One slot per
// packet (null = unvoiced) so the x axis is wall time, not voiced frames.
var TRACE_LEN = 400;
var PRACTICE_METRICS: NonNullable<Contracts["RealtimeConfig"]["enabled_metrics"]> = ["levels", "pitch", "resonance"];
// Exercise-contour strip geometry (viewBox units) + how many observed points
// the live trace keeps (one exercise loop at the 20 ms packet cadence covers
// the strip; the cap bounds memory during a long take).
var CONTOUR_W = 560, CONTOUR_H = 64;
var CONTOUR_POINTS_MAX = 600;
var STATE_FILL = { in: "var(--mint)", near: "var(--amber-fill)", out: "var(--azure)" };
var STATE_INK = { in: "var(--mint-ink)", near: "var(--amber-ink)", out: "var(--azure)" };
var STATE_LABEL = { in: "In the target band", near: "Near band", out: "Out of band" };


function svgEl<Tag extends keyof SVGElementTagNameMap>(tag: Tag, attrs: Record<string, string | number> = {}): SVGElementTagNameMap[Tag] {
  var n = document.createElementNS("http://www.w3.org/2000/svg", tag);
  Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, String(attrs[k])); });
  return n;
}
// A stable id minted once per recap so a retried Save (the POST landed but
// its response was lost) re-sends the SAME id — the server dedupes on it
// instead of writing a second practice row (#341). crypto.randomUUID is the
// norm; the timestamp+random fallback covers older/insecure-context browsers.
// Both stay well under PracticeRecordCreate.record_id's 64-char cap.
function recordId() {
  if (window.crypto && window.crypto.randomUUID) return window.crypto.randomUUID();
  // Two independent Math.random draws (~80 bits) plus the timestamp so two
  // recaps minted in the same millisecond on an old browser still differ —
  // the server's first-write-wins dedupe would otherwise drop the second.
  var rand = Math.random().toString(36).slice(2) + Math.random().toString(36).slice(2);
  return "rec-" + Date.now().toString(36) + "-" + rand.slice(0, 16);
}
function clock(seconds: number) {
  var s = Math.max(0, Math.round(seconds));
  return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
}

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
  take: null,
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
  contour: { active: false, id: null, duration: 0, min: 0, max: 0, within: 0, scored: 0, points: [], lastDot: null },
  selfRating: null,
  practiceRecords: [],
  practiceRecordsFailed: false,
};
// DOM handles created in build()
var ui = {} as PracticeUI;
var slots: PracticeSlots;
let recapAudioArtifact: AudioArtifact | null = null;
// Resolves to the release of the Web Lock the current recap holds for its held take.
let recapLock: Promise<(() => Promise<void>) | null> | null = null;
// "Hear the target" player. `generation` numbers each render request so a
// reply that lands after a take started, or after a newer request, is dropped.
var targetSketch = {
  available: false,
  vowel: "a" as L.TargetVowel,
  generation: 0,
  pendingKey: null as string | null,
  loadedKey: null as string | null,
  artifact: null as AudioArtifact | null,
  // The key whose render failed; it is not requested again until a vowel is picked.
  failedKey: null as string | null,
  // The key not rendered because the browser build's runtime is neither installed nor agreed
  // to; a vowel press asks before downloading it.
  waitingKey: null as string | null,
  // The server refused to synthesize although /config listed the renderer;
  // the block stays hidden for the life of the page.
  refused: false,
};

// The scoring bands in effect right now: the take's frozen pair while a take
// is live or its recap pends, the live profile bands otherwise. state.take
// is cleared only when the take's story fully resolves (clearSessionPanel),
// so a recap still narrates the bands its samples were scored against.
function freezeTake() {
  var armedExercise = state.exercisesById[state.exercise];
  var exerciseTarget = L.exerciseBand(armedExercise);
  state.take = {
    exercise: armedExercise || null,
    target: armedExercise && armedExercise.metric === "pitch_hz" ? exerciseTarget : state.target,
    resonanceTarget: armedExercise && armedExercise.metric === "formant_dispersion_hz"
      ? exerciseTarget : state.resonanceTarget,
    targetLoadFailed: state.targetLoadFailed,
  };
  updateBands();
  renderTargetAside();
}

function takeBands() {
  return state.take || { target: state.target, resonanceTarget: state.resonanceTarget };
}

// The load-failure provenance for the same scope: while a take is live or
// deciding, the recap must narrate the take's OWN story ("your target
// couldn't load" vs "you target no band"), not whatever the latest refresh
// did after the samples were already scored.
function takeLoadFailed() {
  return state.take ? state.take.targetLoadFailed : state.targetLoadFailed;
}

// Render the aside's target text from the bands governing scoring right now
// (takeBands): while a take is live or its recap pends this is the FROZEN
// pair — a refresh landing mid-take may move the live profile bands, and a
// sidebar asserting a band the samples are not scored against reads as a
// scoring bug. Between takes it follows the profile; before the first load
// resolves it stays quiet (the boot "—" must not become an assertion).
function renderTargetAside() {
  if (!ui.targetText) return;
  if (!state.take && !state.targetLoaded && !state.targetLoadFailed) return;
  var bands = takeBands();
  ui.targetText.textContent = bands.target
    ? Math.round(bands.target.low) + "–" + Math.round(bands.target.high) + " Hz"
    : takeLoadFailed() ? "Couldn't load" : "Not targeted";
  ui.resTargetText.textContent = bands.resonanceTarget
    ? resBandText(bands.resonanceTarget)
    : "Not targeted";
  updateResUnitLabels();
}

// Steadied readouts (practice-logic.ts): hold across the unvoiced gaps
// inside normal speech, pace the numeral/state so it stays readable, but
// keep per-frame `raw` for the ring position so scales keep their instant
// feel. stateFor reads the bands at call time through takeBands(), so band
// edits apply between takes without rebuilding the reducers while a live
// take keeps its frozen pair. Both reducers always run — the trace colour
// and the summary stay correct even when a gauge is hidden.
var pitchDisplay = L.createFeedbackDisplay({
  holdMs: 600,
  refreshMs: 150,
  // No band targeted → no verdict (the gauge shows the live value with a
  // neutral "Live" pill, matching the resonance gauge's no-band behaviour).
  stateFor: function (v) {
    var band = takeBands().target;
    return band ? L.pitchState(v, band.low, band.high, band.direction) : null;
  },
});
// A faint "centre" marker alongside the live pitch needle: the running median
// speaking pitch over the last ~4 s. Pitch is a gesture — the needle must stay
// live to show contour — but the training outcome is where the median sits,
// not whether every syllable is in the target band; this marks that central tendency
// without flattening the contour. Reset with the other reducers per take.
var pitchCenter = L.createRollingEstimate({ maxAgeMs: 4000, minSamples: 5 });
// Resonance is a *posture* you hold, not a gesture you modulate, and the live
// LPC dispersion estimate is sparse and low-confidence — chasing its per-frame
// value invites correcting artifacts. So the gauge shows a recency-bounded
// rolling median (where the last few seconds of voiced sound actually sat)
// with an inter-quartile uncertainty band, not a twitchy needle. maxAgeMs ~3 s
// rejects the jitter; a deliberate shift crosses the median once recent
// samples outweigh the aging ones (~1.5 s of voicing) and fully settles over
// the window. minSamples holds the readout behind a "stabilizing" state. The
// gauge draws no target band and gives no verdict: the live estimator is not
// yet comparable to the offline target band (#561, #662).
var dispersionDisplay = L.createRollingEstimate({ maxAgeMs: 3000, minSamples: 5 });
// Voicing-onset gate shared by every packet consumer (trace, tallies,
// displays, summary samples): the first voiced frame after silence is junk
// more often than signal. Reset with the other reducers per take.
var voicingGate = L.createVoicingGate(2);

// Minimum wall-clock gap between spoken ring readouts (the polite live
// region). The visible numeral is paced to ~7 Hz and held across short gaps
// (createFeedbackDisplay, a3cb137); a screen reader wants a far calmer
// cadence, so an announcement fires at most once per hold window (600 ms) and
// only when the reading actually changed.
var READOUT_MIN_GAP_MS = 600;

// The gauges the ring block can carry (catalog: ring.allowed_fields).
var GAUGE_DEFS: Record<string, GaugeDefinition> = {
  f0: {
    key: "f0",
    title: "Live pitch",
    unit: "Hz",
    info: "Your speaking pitch — the fundamental frequency of your voice — right now. "
      + "The solid needle is the live value (watch it move with your intonation); the faint "
      + "hollow tick is your running median over the last few seconds, and keeping that median "
      + "inside the band is the real goal. The arc reads green inside your target band and amber "
      + "just outside; values far outside either edge read blue.",
    min: PITCH_MIN,
    max: PITCH_MAX,
    band: function () { return takeBands().target; },
    display: function () { return pitchDisplay; },
  },
  formant_dispersion: {
    key: "formant_dispersion",
    title: "Live resonance · dispersion",
    unit: "Hz",
    // Round the readout to 10 Hz: the live estimate's spread is tens of Hz,
    // so single-Hz digits would imply precision it doesn't have.
    round: 10,
    info: "Resonance, shown as formant dispersion — how tightly your vocal-tract resonances are "
      + "spaced. Lower reads as a longer, darker-sounding tract; higher as a shorter, brighter "
      + "one. The marker is a rolling median of the last few seconds, not the jumpy instant "
      + "reading (a low-confidence live estimate), and the shaded arc shows how much recent "
      + "readings spread. It shows “Stabilizing…” until enough voiced sound builds up.",
    min: RES_MIN,
    max: RES_MAX,
    display: function () { return dispersionDisplay; },
  },
};
// ── resonance display unit (display.resonance_unit) ──────────────────────────
// The resonance gauge reads out formant dispersion in Hz by default (the
// canonical, source-of-truth metric) or VTL in cm (a derived DISPLAY unit,
// never a 0–100 score) when the user picks it in Settings. Only presentation
// changes — the ring geometry stays in Hz. The spoken live-region readout
// (ringReadout) shares these so it can't drift from the visible numeral+unit.
function resonanceUnit() {
  var prefs = P && P.get ? P.get() : null;
  return (prefs && prefs.display && prefs.display.resonance_unit) || "dispersion_hz";
}
function isResCm(def: GaugeDefinition) {
  return def.key === "formant_dispersion" && state.resonanceUnit === "vtl_cm";
}
function gaugeUnitLabel(def: GaugeDefinition) {
  return isResCm(def) ? "cm" : def.unit;
}
// The gauge's big readout in its display unit: dispersion Hz rounded to the
// def's step, or VTL cm (derived via settings-logic.ts, one decimal). "—" when
// there's no value.
function gaugeNumeralText(def: GaugeDefinition, value: number | null | undefined) {
  if (value == null) return "—";
  
  if (isResCm(def) && SL) {
    var cm = SL.vtlCm(value);
    return cm == null ? "—" : cm.toFixed(1);
  }
  return String(L.roundStep(value, def.round));
}
// The resonance target band as a display string. vtl_cm inverts the axis, so
// the endpoints swap (shared settings-logic.ts resonanceBand) to keep low ≤ high.
function resBandText(band: L.Band) {
  
  if (state.resonanceUnit === "vtl_cm" && SL) {
    var b = SL.resonanceBand({ low: band.low, high: band.high }, "vtl_cm");
    return b ? b.low.toFixed(1) + "–" + b.high.toFixed(1) + " cm" : "Not targeted";
  }
  return Math.round(band.low) + "–" + Math.round(band.high) + " Hz";
}
// The aside's resonance-target section label names the unit on show.
function updateResUnitLabels() {
  if (!ui.resTargetLabel) return;
  ui.resTargetLabel.textContent = state.resonanceUnit === "vtl_cm"
    ? "Resonance target · vocal tract length"
    : "Resonance target · formant dispersion";
}
// Re-apply the resonance unit to the already-built DOM after a Settings flip:
// the gauges' unit labels, the aside target line and its section label. The
// live numeral picks up the new unit on the next packet (idle gauges read
// "—"), so nothing here touches it.
function applyResonanceUnit() {
  state.gauges.forEach(function (g) {
    if (g.unitLabel) g.unitLabel.textContent = gaugeUnitLabel(g.def);
  });
  updateResUnitLabels();
  if (ui.resTargetText) {
    ui.resTargetText.textContent = state.resonanceTarget
      ? resBandText(state.resonanceTarget) : "Not targeted";
  }
}

// Canonical practice block list (catalog order) for layout PATCHes when the
// user has no saved practice layout yet.
var DEFAULT_PRACTICE_LAYOUT = [
  { id: "exercise_select", type: "exercise_select" },
  { id: "ring", type: "ring", fields: ["f0"] },
  { id: "target_band", type: "target_band" },
  { id: "trace", type: "trace" },
  { id: "summary", type: "summary" },
];
var GAUGE_CHOICES = [
  { key: "pitch", label: "Pitch", fields: ["f0"] },
  { key: "resonance", label: "Resonance", fields: ["formant_dispersion"] },
  { key: "both", label: "Both", fields: ["f0", "formant_dispersion"] },
];
var FEEDBACK_CHOICES = [
  { key: "guide", label: "Guide" },
  { key: "glance", label: "Glance" },
  { key: "blind", label: "Blind" },
];

// ── gauges ──────────────────────────────────────────────────────────────────
function makeGauge(def: GaugeDefinition) {
  var g = { def: def } as Gauge;
  function ang(v: number) {
    var range = def.key === "f0" ? L.pitchRange(takeBands().target) : { min: def.min, max: def.max };
    return A0 + L.pitchFraction(v, range.min, range.max) * (A1 - A0);
  }
  // No inline max-width: .practice-ring (web/ui-src/input.css) owns the size so short
  // viewports can shrink the ring (width: min(360px, 34vh)).
  var svg = svgEl("svg", { viewBox: "0 0 300 300", class: "w-full", style: "height:auto" });
  svg.appendChild(svgEl("path", { class: "ring-track", d: L.describeArc(CX, CY, R, A0, A1) }));
  g.band = svgEl("path", { class: "ring-band", d: "" });
  // The spread of recent readings (p25..p75) for a posture gauge — drawn over
  // the target band, under the marker, tinted by the verdict. Hidden for the
  // live "level fill" (pitch) gauges.
  g.uncertainty = svgEl("path", { class: "ring-uncertainty", d: "", visibility: "hidden" });
  g.prog = svgEl("path", { class: "ring-prog", d: "", stroke: STATE_FILL.out });
  g.ind = svgEl("circle", { class: "ind", r: "9", fill: "var(--amber-fill)", stroke: "var(--ink)", "stroke-width": "3", cx: "0", cy: "0", visibility: "hidden" });
  // Hollow "centre" tick: the running-median pitch, secondary to the needle.
  g.ghost = svgEl("circle", { class: "ring-ghost", r: "5", cx: "0", cy: "0", visibility: "hidden" });
  // Band-edge numerals just outside the arc (prototype): the ring says
  // where the band IS, not only that one exists.
  g.loLabel = svgEl("text", { class: "mono", "font-size": "10", fill: "var(--mint-ink)", "text-anchor": "middle", visibility: "hidden" });
  g.hiLabel = svgEl("text", { class: "mono", "font-size": "10", fill: "var(--mint-ink)", "text-anchor": "middle", visibility: "hidden" });
  svg.appendChild(g.band);
  svg.appendChild(g.uncertainty);
  svg.appendChild(g.prog);
  svg.appendChild(g.ghost);
  svg.appendChild(g.ind);
  svg.appendChild(g.loLabel);
  svg.appendChild(g.hiLabel);
  g.hz = el("div", { class: "mono text-[2.4rem] font-700 leading-none", text: "—" });
  g.pill = el("div", { class: "state-idle mt-2 text-sm font-700 tracking-wide uppercase", text: "Ready" });
  // Title + an info affordance: a lower-case-i button whose tooltip explains
  // what the gauge, marker, band and colours mean. Built per gauge, so it
  // reads correctly for pitch-only, resonance-only, or both. Hover or keyboard
  // focus reveals it (CSS :hover/:focus-within); role=tooltip + aria-describedby
  // tie it to the button for screen readers.
  var tipId = "gauge-tip-" + def.key;
  g.tip = el("span", { class: "gauge-tip", attrs: { role: "tooltip", id: tipId }, text: def.info });
  var infoBtn = el("button", {
    class: "gauge-info",
    attrs: { type: "button", "aria-label": "About the " + def.title + " gauge", "aria-describedby": tipId },
    children: [infoIcon()],
  });
  // The ring is otherwise purely visual: a visually-hidden polite live region
  // gives a screen reader the same held numeral + verdict the sighted user
  // reads. sr-only keeps it out of layout; announceReadout() throttles its
  // text to the display's hold-window cadence so it never floods per packet.
  g.live = el("p", { class: "sr-only", attrs: { "aria-live": "polite" } });
  g._lastReadout = "";  // last text announced (dedupe identical readings)
  g._lastReadoutMs = 0; // wall time of that announcement (cadence throttle)
  g.root = el("div", { class: "flex flex-col items-center w-full", children: [
    el("div", { class: "gauge-info-wrap flex items-center gap-1.5 mb-4", children: [
      el("p", { class: "kicker", text: def.title }),
      infoBtn,
      g.tip,
    ] }),
    el("div", { class: "relative practice-ring w-full", children: [
      svg,
      el("div", { class: "absolute inset-0 flex flex-col items-center justify-center", children: [
        el("div", { class: "flex items-baseline gap-1", children: [
          g.hz,
          g.unitLabel = el("span", { class: "text-fog2 text-sm", text: gaugeUnitLabel(def) }),
        ] }),
        g.pill,
      ] }),
    ] }),
    g.live,
  ] });

  g.updateBand = function () {
    var band = def.band ? def.band() : null;
    g.band.setAttribute(
      "d",
      band ? L.describeArc(CX, CY, R, ang(band.low), ang(band.high)) : ""
    );
    const edges: Array<[SVGTextElement, number | null]> = [[g.loLabel, band && band.low], [g.hiLabel, band && band.high]];
    edges.forEach(function (pair) {
      var node = pair[0], value = pair[1];
      if (value == null) {
        node.setAttribute("visibility", "hidden");
        return;
      }
      var pt = L.polar(CX, CY, R + 22, ang(value));
      node.setAttribute("x", pt.x.toFixed(1));
      node.setAttribute("y", (pt.y + 3).toFixed(1));
      node.textContent = String(Math.round(value));
      node.setAttribute("visibility", "visible");
    });
  };

  g.renderIdle = function (label: string) {
    setText(g.hz, "—");
    setClass(g.pill, "state-idle mt-2 text-sm font-700 tracking-wide uppercase");
    setText(g.pill, label);
    setAttr(g.prog, "d", "");
    setAttr(g.uncertainty, "visibility", "hidden");
    setAttr(g.ghost, "visibility", "hidden");
    setAttr(g.ind, "visibility", "hidden");
  };

  g.render = function (o: GaugeOptions) {
    if (o.phase === "idle") {
      // A calm resting state after the hold window — not a 50 Hz flash to
      // N/A on every unvoiced packet.
      g.renderIdle(state.running ? "Listening" : "Ready");
      return;
    }
    var st = o.state;
    var fill = st ? STATE_FILL[st] : "var(--amber-fill)";
    setText(g.hz, gaugeNumeralText(def, o.numeral));
    setClass(g.pill, (st ? "state-" + st : "state-idle") + " mt-2 text-sm font-700 tracking-wide uppercase");
    setText(g.pill, o.label || (st ? STATE_LABEL[st] : "Live"));
    setAttr(g.ind, "fill", fill);
    setAttr(g.ind, "visibility", "visible");
    if (o.marker != null) {
      // Position is per-frame while voiced (pitch) or the settled median
      // (resonance); during a pitch hold marker is null so it stays frozen.
      var pt = L.polar(CX, CY, R, ang(o.marker));
      setAttr(g.ind, "cx", pt.x.toFixed(1));
      setAttr(g.ind, "cy", pt.y.toFixed(1));
    }
    if (o.band && o.band.lo != null && o.band.hi != null) {
      // Posture gauge: show where recent readings spread, not a level fill —
      // an honest "around here, ± this much" for a low-confidence estimate.
      setAttr(g.uncertainty, "d", L.describeArc(CX, CY, R, ang(o.band.lo), ang(o.band.hi)));
      setAttr(g.uncertainty, "stroke", fill);
      setAttr(g.uncertainty, "visibility", "visible");
      setAttr(g.prog, "d", "");
    } else {
      // Gesture gauge: fill the arc up to the live position (the scale feel).
      setAttr(g.uncertainty, "visibility", "hidden");
      setAttr(g.prog, "stroke", fill);
      if (o.marker != null) setAttr(g.prog, "d", L.describeArc(CX, CY, R, A0, ang(o.marker)));
    }
    if (o.ghost != null) {
      var gp = L.polar(CX, CY, R, ang(o.ghost));
      setAttr(g.ghost, "cx", gp.x.toFixed(1));
      setAttr(g.ghost, "cy", gp.y.toFixed(1));
      setAttr(g.ghost, "visibility", "visible");
    } else {
      setAttr(g.ghost, "visibility", "hidden");
    }
  };

  registry.forEach(module => module.onGaugeBuilt?.(g, def, state));
  return g;
}

// Adapt a createFeedbackDisplay view (a per-frame "gesture" reducer) to the
// gauge render contract: the indicator tracks the live per-frame position
// (`raw`) while the numeral/state stay paced.
function liveOpts(view: L.FeedbackView, centerView: L.RollingView): GaugeOptions {
  return {
    phase: view.phase,
    marker: view.raw,
    numeral: view.value,
    state: view.state,
    ghost: centerView && centerView.value != null ? centerView.value : null,
  };
}

// Adapt a createRollingEstimate view (a "posture" reducer) to the gauge
// render contract: the marker sits at the settled median, the band shows the
// p25..p75 spread, and the pill reads "Stabilizing…" until enough voiced
// samples have accrued. There is never a verdict (see dispersionDisplay).
function rollingOpts(view: L.RollingView): GaugeOptions {
  if (view.phase === "idle") return { phase: "idle" };
  return {
    phase: view.phase,
    marker: view.value,
    numeral: view.value,
    state: null,
    band: view.lo != null && view.hi != null ? { lo: view.lo, hi: view.hi } : null,
    label: view.stable ? null : "Stabilizing…",
  };
}

// Mirror the gauge's held numeral + verdict into its polite live region, but
// only a genuinely new reading and no more than once per hold window — the
// paced view (`o`) already changes at ~7 Hz, yet a screen reader should hear a
// calm summary, not every refresh. The string shaping is pure
// (practice-logic.ts ringReadout); this half owns the DOM write + the cadence throttle.
function announceReadout(g: Gauge, o: GaugeOptions, nowMs: number) {
  if (!g.live) return;
  // Share the visible numeral+unit so the spoken line can't drift from what the
  // ring shows (dispersion Hz or the derived VTL cm).
  var numeral = o.numeral != null ? gaugeNumeralText(g.def, o.numeral) : null;
  var text = L.ringReadout(g.def.title, numeral, gaugeUnitLabel(g.def), o.state || null, o.label || null, state.running);
  // The ≥minGap + changed-text gate is pure (practice-logic.ts nextReadout);
  // this half owns the DOM write. State advances only when it announces.
  var next = L.nextReadout({ text: g._lastReadout, atMs: g._lastReadoutMs }, text, nowMs, READOUT_MIN_GAP_MS);
  if (!next.announce) return;
  g._lastReadout = next.text;
  g._lastReadoutMs = next.atMs;
  g.live.textContent = next.text;
}

// The "this session" cells score pitch per voiced frame against the target band whichever
// gauges are showing: live resonance is not scored against a band (see
// dispersionDisplay). The labels name the metric so the number is never an
// unattributed "in the target band". Values stay neutral ("—") until a take has run.
function renderSessionStats() {
  if (!ui.timeInTargetLabel) return;
  var cells = L.sessionCells({
    inTargetS: state.inTargetS,
    pitchScoredS: state.pitchScoredS,
    target: takeBands().target,
  });
  var slots = [[ui.timeInTargetText, ui.timeInTargetLabel], [ui.inTargetPctText, ui.inTargetLabel]];
  // Before a take the values stay "—" (no data yet); once running (or after
  // a take) they render the tallies.
  var live = state.running || state.startMs;
  cells.forEach(function (cell, i) {
    setText(slots[i][1], cell.label);
    if (!live) { setText(slots[i][0], "—"); return; }
    if (cell.timeS != null) setText(slots[i][0], clock(cell.timeS));
    else setText(slots[i][0], cell.pct == null ? "—" : cell.pct + "%");
  });
}

function rebuildGauges() {
  if (!ui.gaugesRow) return;
  state.gauges = state.gaugeFields
    .filter(function (f) { return GAUGE_DEFS[f]; })
    .map(function (f) { return makeGauge(GAUGE_DEFS[f]); });
  while (ui.gaugesRow.firstChild) ui.gaugesRow.removeChild(ui.gaugesRow.firstChild);
  ui.gaugesRow.className = "w-full grid gap-8 justify-items-center "
    + (state.gauges.length > 1 ? "grid-cols-1 sm:grid-cols-2" : "grid-cols-1");
  state.gauges.forEach(function (g) {
    ui.gaugesRow.appendChild(g.root);
    g.updateBand();
    g.renderIdle(state.running ? "Listening" : "Ready");
  });
  syncGaugePicker();
}

function updateBands() {
  state.gauges.forEach(function (g) { g.updateBand(); });
}

function syncGaugePicker() {
  if (!ui.gaugeButtons) return;
  GAUGE_CHOICES.forEach(function (choice) {
    var btn = ui.gaugeButtons[choice.key];
    var on = choice.fields.join(",") === state.gaugeFields.join(",");
    btn.classList.toggle("on", on);
    btn.setAttribute("aria-pressed", on ? "true" : "false");
  });
}

// Persist the gauge choice as the ring block's fields in the practice
// layout (catalog-validated server side). Optimistic: the prefs store
// notifies subscribers immediately and reverts on failure.
function setGauges(fields: string[]) {
  if (fields.join(",") === state.gaugeFields.join(",")) return;
  var prefs = P && P.get ? P.get() : null;
  var blocks = practiceLayoutBlocks(prefs);
  var hasRing = blocks.some(function (b) { return b.type === "ring"; });
  if (!hasRing) blocks.push({ id: "ring", type: "ring" });
  blocks = blocks.map(function (b) {
    return b.type === "ring" ? { id: b.id, type: b.type, fields: fields.slice() } : b;
  });
  if (P && P.patch) {
    var optimistic: Preferences | null = null;
    if (prefs) {
      optimistic = structuredClone(prefs);
      optimistic.layout = optimistic.layout || {};
      optimistic.layout.practice = blocks;
    } else {
      // The prefs GET hasn't resolved yet, so there is nothing to clone for
      // an optimistic store update — apply the click locally so it lands,
      // and still PATCH so it persists (the server response reconciles the
      // store; the old prefs-loaded-only branch silently dropped the click
      // and the late GET stomped the gauges back).
      state.gaugeFields = fields.slice();
      rebuildGauges();
    }
    P.patch({ layout: { practice: blocks } }, optimistic).catch(function (err) {
      console.warn("Practice gauge choice failed to save", err);
      setStatus("Couldn't save the gauge choice.");
    });
    return; // the subscription applies (and on failure reverts) the change
  }
  state.gaugeFields = fields.slice();
  rebuildGauges();
}

// ── feedback fading (guide/glance/blind) ─────────────────────────────────
// The saved surface feedback mode, defaulting to guide for a missing/unknown
// value (keeps today's always-on gauges).
function savedFeedbackMode(prefs: Preferences | null) {
  var sd = prefs && prefs.surface_display && prefs.surface_display.practice;
  var mode = sd && sd.feedback_mode;
  return SP && mode && SP.FEEDBACK_MODES.indexOf(mode) !== -1 ? mode : "guide";
}

// The active stage's kind, or null in free practice. This is what a saved
// record carries as stage_kind — machine-only, so a free-practice take
// honestly records no stage.
function activeStageKind() {
  if (!state.sessionMachine) return null;
  var v = state.sessionMachine.view();
  return v.activeStage ? v.activeStage.stageKind : null;
}

// The stage kind that drives feedback forcing: the guided rung's kind, or —
// in free practice — the picked exercise's OWN stage_kind. Ear-first is part
// of what a carryover exercise IS, so picking one manually (or landing in
// free mode with one selected) still forces blind; the recorded stage_kind
// above stays machine-only.
function effectiveStageKind() {
  var kind = activeStageKind();
  if (kind) return kind;
  var exercise = state.exercise ? state.exercisesById[state.exercise] : null;
  return exercise && exercise.stage_kind ? exercise.stage_kind : null;
}

// The ladder is read-only while the transport is busy or a recap decision is
// pending: a rung click mid-take would re-arm the exercise under a live
// stream, and one mid-recap made Save mark the never-practiced rung done.
function railLocked() {
  return state.running || state.starting || state.finishing || !!state.lastSummary;
}

// Drive the fade from the effective mode: sets data-fb on the practice main
// (CSS dims/hides the gauge zone and reveals the blind card) and syncs the
// segmented control. Stats keep accruing — only the visuals change.
function applyFeedbackMode() {
  if (!ui.main || !SP) return;
  var effective = SP.resolveFeedbackMode(state.feedbackMode, effectiveStageKind());
  ui.main.setAttribute("data-fb", effective);
  var forced = SP.stageForcesBlind(effectiveStageKind());
  FEEDBACK_CHOICES.forEach(function (choice) {
    var btn = ui.feedbackButtons[choice.key];
    if (!btn) return;
    // The selected pill mirrors the EFFECTIVE mode: a forced-blind stage
    // shows Blind selected (the truth the surface is enacting), not the
    // saved mode it will return to — a disabled Guide reading as pressed
    // told the user (and aria-pressed told their screen reader) the
    // opposite of what the gauges were doing.
    var on = choice.key === effective;
    btn.classList.toggle("on", on);
    btn.setAttribute("aria-pressed", on ? "true" : "false");
    // A carryover stage locks the control to blind (ear-first by design).
    btn.disabled = forced;
    btn.title = forced ? "This stage is ear-first — reviewed in the recap." : "";
  });
}

// Persist the feedback mode as surface_display.practice.feedback_mode through
// the shared prefs store (optimistic; the subscription reconciles/reverts).
// Mirrors setGauges: applies locally first so a click before the prefs GET
// resolves still lands and still PATCHes. The PATCH names ONLY feedback_mode —
// the server merges per field, so this can never clobber a stored
// gender_coding (the old whole-object body reset it to "inherit" whenever the
// click raced the prefs GET).
function setFeedbackMode(mode: string) {
  if ((mode !== "guide" && mode !== "glance" && mode !== "blind") || mode === state.feedbackMode) return;
  state.feedbackMode = mode;
  applyFeedbackMode();
  patchSurfaceDisplays(P, { practice: { feedback_mode: mode } }).catch(function (err) {
    console.warn("Practice feedback mode failed to save", err);
    setStatus("Couldn't save the feedback mode.");
  });
}

function practiceLayoutBlocks(prefs: Preferences | null) {
  var saved = prefs && prefs.layout && prefs.layout.practice;
  var blocks = saved && saved.length ? saved : DEFAULT_PRACTICE_LAYOUT;
  return blocks.map(function (b) {
    var out: LayoutBlock = { id: b.id, type: b.type };
    if (b.fields && b.fields.length) out.fields = b.fields.slice();
    return out;
  });
}

// Lower-case "i" in a circle for the gauge info affordance — createElementNS
// only (no innerHTML). currentColor so the button's :hover state tints it.
function infoIcon() {
  var svg = svgEl("svg", { width: "15", height: "15", viewBox: "0 0 24 24", fill: "none", "aria-hidden": "true" });
  svg.appendChild(svgEl("circle", { cx: "12", cy: "12", r: "9", stroke: "currentColor", "stroke-width": "1.6" }));
  svg.appendChild(svgEl("line", { x1: "12", y1: "11", x2: "12", y2: "16.5", stroke: "currentColor", "stroke-width": "1.6", "stroke-linecap": "round" }));
  svg.appendChild(svgEl("circle", { cx: "12", cy: "7.75", r: "1.05", fill: "currentColor" }));
  return svg;
}

// Mic glyph for the transport button while it reads Start (prototype).
function micIcon() {
  var svg = svgEl("svg", { width: "14", height: "14", viewBox: "0 0 24 24", fill: "none", "aria-hidden": "true" });
  svg.appendChild(svgEl("path", {
    d: "M12 18.5A6.5 6.5 0 0018.5 12M12 18.5A6.5 6.5 0 015.5 12M12 18.5V22M9 22h6"
      + "M12 2.5a3 3 0 013 3v6a3 3 0 11-6 0v-6a3 3 0 013-3z",
    stroke: "currentColor",
    "stroke-width": "1.7",
    "stroke-linecap": "round",
    "stroke-linejoin": "round",
  }));
  return svg;
}

// Square glyph for the transport button while it reads Stop.
function stopIcon() {
  var svg = svgEl("svg", { width: "14", height: "14", viewBox: "0 0 24 24", "aria-hidden": "true" });
  svg.appendChild(svgEl("rect", { x: "6", y: "6", width: "12", height: "12", rx: "2", fill: "currentColor" }));
  return svg;
}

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
  registry.forEach(module => module.onLayout?.(phoneLayout?.matches ? "phone" : "desktop", slots, state));
  if (focused instanceof HTMLElement && focused !== document.activeElement) focused.focus();
}

function build() {
  while (view.firstChild) view.removeChild(view.firstChild);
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
      if (!state.running) start();
      else if ((e as MouseEvent).detail < 2) stop();
    } },
    children: [micIcon(), ui.transportLabel],
  });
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
        renderSessionPlan();
      }
    }
    updateExerciseInfo();
    // A manually picked carryover exercise forces blind (and leaving one
    // restores the saved mode) — the fade must track the pick.
    applyFeedbackMode();
  } },
    children: [el("option", { text: "Free practice", attrs: { value: "" } })] });
  ui.exerciseTitle = el("h2", { class: "text-xl font-700 leading-snug", text: "Free practice" });
  ui.exerciseCopy = el("p", { class: "text-sm text-fog mt-2 leading-relaxed", text: FREE_PRACTICE_COPY });
  ui.pitchProvenance = el("span", { text: "from your goal profile" });
  ui.resProvenance = el("span", { text: "from your goal profile" });
  ui.timeInTargetText = el("div", { class: "mono text-2xl font-600", text: "—" });
  ui.inTargetPctText = el("div", { class: "mono text-2xl font-600", text: "—" });
  // Neutral "—" until loadTarget() resolves: the aside must not assert a
  // band it hasn't loaded yet (state.target starts null — there is no
  // fallback band anywhere on this surface).
  ui.targetText = el("span", { class: "mono text-fog", text: "—" });
  ui.resTargetText = el("span", { class: "mono text-fog", text: "—" });
  ui.voicedText = el("span", { class: "mono text-sm font-600", text: "—" });
  ui.durationText = el("span", { class: "mono", text: "0:00" });
  // Input level renders as a live meter + clipping caption (prototype);
  // the strip keeps a humanized text twin ("waiting for input" until a
  // signal arrives — never raw "-inf dBFS").
  ui.levelFill = el("i", { style: "width:0%" });
  ui.levelBar = el("div", { class: "bar live mt-2", children: [ui.levelFill] });
  ui.clipText = el("div", { class: "text-xs text-fog2 mt-1.5", text: "no clipping" });
  // Empty while idle — "Ready · waiting for input" would say nothing twice;
  // handlePacket fills it ("Listening · −13.9 dBFS") once audio flows.
  ui.levelBarText = el("span", { text: "" });
  ui.trace = svgEl("path", { fill: "none", stroke: "var(--azure)", "stroke-width": "2", "stroke-linecap": "round", d: "" });
  ui.gaugeButtons = {};
  ui.gaugePicker = el("div", { class: "seg", attrs: { role: "group", "aria-label": "Live gauges" } });
  GAUGE_CHOICES.forEach(function (choice) {
    var btn = el("button", { text: choice.label, attrs: { type: "button", "aria-pressed": "false" },
      on: { click: function () { setGauges(choice.fields); } } });
    ui.gaugeButtons[choice.key] = btn;
    ui.gaugePicker.appendChild(btn);
  });
  ui.gaugesRow = el("div", { class: "w-full grid grid-cols-1 gap-8 justify-items-center" });
  // Self-controlled feedback fading (prototype's Feedback segmented control):
  // Guide shows the gauges, Glance dims them (hover-to-peek, CSS), Blind hides
  // them for an ear-first take. Persisted as surface_display.practice.
  ui.feedbackButtons = {};
  ui.feedbackControl = el("div", { class: "seg", attrs: { role: "group", "aria-label": "Feedback fading" } });
  FEEDBACK_CHOICES.forEach(function (choice) {
    var btn = el("button", { text: choice.label, attrs: { type: "button", "aria-pressed": "false" },
      on: { click: function () { setFeedbackMode(choice.key); } } });
    ui.feedbackButtons[choice.key] = btn;
    ui.feedbackControl.appendChild(btn);
  });
  // Live exercise-contour strip (prototype's glide-contour + on-contour %):
  // the target contour (mint) with the live observed trace (amber) plotted on
  // the same exercise-time axis, plus the running on-contour percentage. Shown
  // only for a drill/phrase exercise that has a contour; driven by
  // packet.exercise (already streamed, previously ignored here).
  ui.contourLabel = el("span", { class: "text-fog2 text-[.62rem] font-700 uppercase tracking-wider", text: "" });
  ui.contourPct = el("span", { class: "mono text-sm font-700", style: "color:var(--mint-ink)", text: "—" });
  ui.contourTarget = svgEl("path", { fill: "none", stroke: "color-mix(in srgb, var(--mint) 45%, transparent)", "stroke-width": "6", "stroke-linecap": "round", "stroke-linejoin": "round", d: "" });
  ui.contourTrace = svgEl("path", { fill: "none", stroke: "var(--amber-fill)", "stroke-width": "2", "stroke-linecap": "round", "stroke-linejoin": "round", d: "" });
  ui.contourDot = svgEl("circle", { r: "4", fill: "var(--amber-fill)", cx: "0", cy: "0", visibility: "hidden" });
  var contourSvg = svgEl("svg", { viewBox: "0 0 " + CONTOUR_W + " " + CONTOUR_H, class: "w-full", preserveAspectRatio: "none", style: "height:64px" });
  contourSvg.appendChild(ui.contourTarget);
  contourSvg.appendChild(ui.contourTrace);
  contourSvg.appendChild(ui.contourDot);
  ui.contourStrip = el("div", { class: "contour-strip rule pt-4 mt-4 w-full", attrs: { "data-block": "exercise_contour" }, style: "display:none", children: [
    el("div", { class: "flex items-center justify-between mb-2", children: [ui.contourLabel, ui.contourPct] }),
    contourSvg,
  ] });
  // The gauges live inside a zone CSS can dim (glance) or hide (blind); the
  // reducers/tallies keep running regardless, so stats accumulate in any mode.
  ui.peekHint = el("p", { class: "peek-hint text-fog2 text-xs text-center mt-3", text: "gauges dimmed — hover to peek, or trust your ear" });
  ui.gaugeZone = el("div", { class: "gauge-zone w-full", children: [ui.gaugesRow, ui.contourStrip, ui.peekHint] });
  // Blind mode replaces the gauges with a calm ear-first card (breathing dot
  // via the bundle's `breathe` keyframe — inline styled, no innerHTML).
  ui.blindCard = el("div", { class: "blind-card w-full flex-col items-center justify-center text-center", style: "min-height:20rem;gap:1.1rem", children: [
    el("span", { attrs: { "aria-hidden": "true" }, style: "width:14px;height:14px;border-radius:999px;background:var(--azure);box-shadow:0 0 22px color-mix(in srgb, var(--azure) 55%, transparent);animation:breathe 2.2s ease-in-out infinite" }),
    el("div", { children: [
      el("div", { class: "font-700 text-lg", text: "Just you and your ear." }),
      el("p", { class: "text-fog text-sm mt-2 max-w-[30ch] mx-auto leading-relaxed", text: "Still listening — you'll get the full read in the recap." }),
    ] }),
  ] });
  // External-focus cue card (prototype): the exercise's coaching cue in
  // "brighter, like calling across a room" language — never internal-focus
  // ("raise your larynx"). Stays visible in every feedback mode; hidden for
  // free practice (no cue). Copy comes from exercise.cue.
  ui.cueText = el("p", { class: "text-sm leading-relaxed", style: "color:var(--chalk)", text: "" });
  ui.cueCard = el("div", { class: "cue-card mt-5 rounded-xl px-5 py-4 w-full", attrs: { "data-block": "cue" }, style: "display:none;border:1px solid var(--line);background:color-mix(in srgb, var(--amber-fill) 4%, transparent)", children: [
    el("p", { class: "text-fog2 text-[.62rem] font-700 uppercase tracking-wider mb-1.5", text: "Focus" }),
    ui.cueText,
  ] });
  // The hero's left bay is a two-state machine: live gauges while idle or
  // running, the session recap once a take ends. The recap borrows the same
  // prime space the gauges held, so the whole decision — headline, numbers,
  // Save / Discard — reads in one viewport with nothing to scroll to.
  ui.gaugePanel = el("div", { class: "w-full flex flex-col items-center", children: [
    // Gauge choice is per-surface customization: persisted as the ring
    // block's fields in preferences.layout.practice (additive, catalog-
    // validated), so it survives reloads like any layout edit.
    ui.gaugeControls = el("div", { class: "gauge-controls w-full flex items-center justify-between gap-4 mb-4 flex-wrap", children: [
      el("p", { class: "kicker", text: "Live gauges" }),
      el("div", { class: "flex items-center gap-3 flex-wrap", children: [
        ui.gaugePicker,
        // The two segmented controls sat unlabeled side by side — nothing
        // said which one fades the gauges (prototype labels it "Feedback").
        // Label and control share a wrapper so they wrap onto a line together;
        // where that line is too narrow (a phone at large text) the control
        // wraps under its label.
        el("div", { class: "flex items-center gap-3 flex-wrap", children: [
          el("span", { class: "text-fog2 text-[.62rem] font-700 uppercase tracking-wider", text: "Feedback" }),
          ui.feedbackControl,
        ] }),
      ] }),
    ] }),
    ui.gaugeZone,
    ui.blindCard,
    ui.cueCard,
  ] });
  ui.recapPanel = buildRecap();
  // Post-save confirmation that says where the session went (it reads as
  // lost otherwise — the practice log lives on Home, not on this surface).
  ui.retentionNote = el("span", { attrs: { role: "status" } });
  ui.savedNoteText = el("span", { text: "Saved to your practice log. ", attrs: { role: "status" } });
  ui.savedNote = el("p", { class: "text-sm text-fog mt-5", style: "display:none", children: [
    ui.savedNoteText,
    ui.retentionNote,
    el("a", { class: "edit-pencil", text: "View it on Home →", attrs: { href: "#home" } }),
  ] });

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
    on: { click: enterGuidedSession },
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
    on: { click: function () { stepStage(-1); } },
  });
  ui.stepNext = el("button", {
    class: "step-btn",
    attrs: { type: "button", "aria-label": "Next stage" },
    text: "›",
    on: { click: function () { stepStage(1); } },
  });
  ui.stepPips = el("span", { class: "step-pips", attrs: { "aria-hidden": "true" } });
  ui.stepLabel = el("span", { class: "text-sm font-600", text: "" });
  ui.stepMeta = el("span", { class: "text-fog2 text-xs mono", text: "" });
  ui.freePracticeLink = el("button", {
    class: "edit-pencil text-xs font-600",
    attrs: { type: "button" },
    text: "exit to free practice",
    on: { click: switchToFreePractice },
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

  var main = el("main", { class: "va-practice max-w-[1180px] mx-auto px-6" });

  // The transport strip (prototype): LIVE PRACTICE kicker · exercise select
  // on the left; live status + the Start/Stop button on the right. The
  // sticky bar keeps the button above the fold on every viewport. On phones
  // the setup controls fold away while a take runs (data-take, web/ui-src/input.css).
  ui.bar = el("div", { class: "practice-bar sticky top-16 z-30 backdrop-blur-md rule", children: [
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
    ] }),
  ] });
  view.appendChild(ui.bar);

  main.appendChild(el("section", { class: "reveal practice-hero rule pt-5 pb-5", attrs: { "data-block": "ring" }, children: [
    el("div", { class: "grid grid-cols-1 lg:grid-cols-[1fr_360px] gap-y-8 lg:gap-x-12", children: [
      el("div", { class: "flex flex-col items-center justify-center lg:pr-12 lg:border-r", style: "border-color:var(--line)", children: [
        ui.gaugePanel,
        ui.recapPanel,
        ui.savedNote,
      ] }),
      el("aside", { class: "practice-aside", children: [
        // The exercise the user picked, with its instruction copy (the
        // select in the transport carries only the name) — prototype's
        // EXERCISE block.
        el("p", { class: "kicker mb-3", text: "Exercise" }),
        ui.exerciseTitle,
        ui.exerciseCopy,
        // Guided-session context (the plan title, where this stage sits, and
        // the server's rationale) — the bar's stepper stays compact, so the
        // narrative lives here beside the exercise it applies to.
        ui.sessionContext = el("p", {
          class: "text-xs text-fog2 mt-3 leading-relaxed",
          style: "display:none",
          text: "",
        }),
        el("div", { class: "rule mt-5 pt-5", children: [
          el("div", { class: "set-label", text: "Pitch target" }),
          el("p", { class: "font-600 mt-1", children: [ui.targetText] }),
          el("p", { class: "text-xs text-fog2 mt-1.5", children: [
            ui.pitchProvenance,
            document.createTextNode(" · "),
            el("a", { class: "edit-pencil", text: "edit target", attrs: { href: "#settings" } }),
          ] }),
        ] }),
        // Symmetrical with pitch: the target band (not a live readout — the
        // gauges carry live values) plus the same Settings affordance. The
        // live estimator is not yet comparable to this offline band (#561),
        // so nothing on this surface scores live resonance against it, and
        // this is the one place that says so.
        el("div", { class: "rule mt-5 pt-5", children: [
          ui.resTargetLabel = el("div", { class: "set-label", text: "Resonance target · formant dispersion" }),
          el("p", { class: "font-600 mt-1", children: [ui.resTargetText] }),
          el("p", { class: "text-xs text-fog2 mt-1.5", children: [
            ui.resProvenance,
            document.createTextNode(" · "),
            el("a", { class: "edit-pencil", text: "edit target", attrs: { href: "#settings" } }),
          ] }),
          el("p", {
            class: "text-xs text-fog2 mt-1.5",
            text: "Live resonance is not yet comparable to the Studio target, so Practice shows it without a band or score.",
          }),
        ] }),
        buildTargetSketch(),
        // Live session stats (prototype's THIS SESSION block): dwell time in
        // the target band and the share of pitch inside it — derived from the streaming packets.
        // The labels name the metric (renderSessionStats), so the numbers
        // follow whichever gauges are active rather than always meaning pitch.
        // .session-cells lets blind mode veil these live scores (input.css).
        el("div", { class: "session-cells rule mt-5 pt-5", children: [
          el("p", { class: "kicker mb-4", text: "This session" }),
          el("div", { class: "grid grid-cols-2", children: [
            el("div", { class: "score-cell pr-4", children: [
              ui.timeInTargetText,
              ui.timeInTargetLabel = el("div", { class: "kicker mt-1.5", text: "time in pitch band" }),
            ] }),
            el("div", { class: "score-cell pl-4", children: [
              ui.inTargetPctText,
              ui.inTargetLabel = el("div", { class: "kicker mt-1.5", text: "pitch in the target band" }),
            ] }),
          ] }),
        ] }),
        el("div", { class: "practice-score grid grid-cols-3 mt-6", children: [
          scoreCell("duration", ui.durationText),
          el("div", { class: "score-cell px-4", children: [
            el("div", { class: "kicker", text: "voiced" }),
            el("div", { class: "mt-1.5", children: [
              ui.voicedText,
              el("span", { class: "text-xs text-fog2 ml-1", text: "%" }),
            ] }),
          ] }),
          el("div", { class: "score-cell px-4", children: [
            el("div", { class: "kicker", text: "input" }),
            ui.levelBar,
            ui.clipText,
          ] }),
        ] }),
      ] }),
    ] }),
  ] }));

  main.appendChild(el("section", { class: "reveal rule pt-4 pb-5", attrs: { "data-block": "trace" }, children: [
    el("div", { class: "flex items-center justify-between mb-3", children: [
      el("p", { class: "kicker", text: "Live pitch trace" }),
      el("span", { class: "text-[.62rem] text-fog2", text: "uncertain pitch gaps · last 8 s" }),
    ] }),
    (function () {
      // Height comes from .practice-trace (a viewport clamp) — with
      // preserveAspectRatio:none the trace stretches, so short laptop
      // viewports trade trace height for a no-scroll surface.
      var s = svgEl("svg", { viewBox: "0 0 600 140", class: "w-full practice-trace", preserveAspectRatio: "none" });
      s.appendChild(svgEl("line", { x1: "0", y1: "70", x2: "600", y2: "70", stroke: "var(--line)", "stroke-width": "1" }));
      s.appendChild(ui.trace);
      return s;
    })(),
  ] }));
  slots = {
    sessionPanel: ui.gaugePanel, transportRow: ui.practiceSetup, gaugeZone: ui.gaugeZone,
    recapHeadline: ui.recapHeadline, recapNumbers: ui.recapNumbers,
    recapAfterNumbers: ui.recapAfterNumbers, asideFooter: el("div"), main,
  };
  main.querySelector("aside")!.appendChild(slots.asideFooter);
  ui.main = main;
  view.appendChild(main);

  ui.goalChoice = el("section", { class: "max-w-[1180px] mx-auto px-6 pt-8 pb-8", style: "display:none",
    attrs: { "aria-labelledby": "practice-goal-heading" }, children: [
      el("h1", { class: "text-[1.7rem] font-700 tracking-tight", text: "Choose your goal",
        attrs: { id: "practice-goal-heading" } }),
      ui.goalChoiceButtons = el("div", { class: "flex flex-wrap gap-3 mt-5" }),
      ui.goalChoiceError = el("p", { class: "text-sm mt-3", attrs: { role: "alert" } }),
    ] });
  view.appendChild(ui.goalChoice);
  registry.forEach(module => module.build?.(slots, state));
  placeForLayout();
  if (phoneLayout) phoneLayout.addEventListener("change", placeForLayout);
  rebuildGauges();
  applyFeedbackMode(); // seed data-fb from the default before prefs resolve
}

// Free practice HAS scoring (the target-band tallies run on every take) — what
// it lacks is a script and an exercise contour to chase.
var FREE_PRACTICE_COPY = "Speak naturally inside your target band — no script, no set exercise.";

// Where each band actually comes from: a saved Settings override ("your
// custom band") or the goal profile's reference band, named. Honest
// provenance — the bands here never derive from a single reading.
var PROFILE_LABELS: Record<string, string> = {
  feminine_reference: "feminine reference",
  masculine_reference: "masculine reference",
  androgynous_reference: "androgynous reference",
  custom_tracking_only: "tracking-only",
};

function provenanceText(overridden: boolean, profileKey?: string) {
  if (overridden) return "your custom band";
  var label = profileKey ? PROFILE_LABELS[profileKey] : undefined;
  return label ? "from your " + label + " profile" : "from your goal profile";
}

function updateProvenance() {
  if (!ui.pitchProvenance) return;
  var prefs = P && P.get ? P.get() : null;
  var overrides = (prefs && prefs.target_overrides) || {};
  ui.pitchProvenance.textContent = provenanceText(!!overrides.pitch, state.goalProfile);
  ui.resProvenance.textContent = provenanceText(!!overrides.resonance, state.goalProfile);
}

function loadProfileName() {
  return application.getConfig().then(function (cfg) {
    var goalChanged = state.goalProfile !== undefined && cfg.goal_profile !== state.goalProfile;
    state.goalProfile = cfg.goal_profile;
    state.goalProfileChosen = cfg.goal_profile_chosen;
    updateProvenance();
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
    updateProvenance();
    loadExercises(true);
    // The targets come from the profile just saved; reveal once they load.
    return loadTarget().then(function () {
      if (isActive()) showLoader(false);
    });
  }, function (err: unknown) {
    console.warn("Practice goal choice failed to save", err);
    ui.goalChoiceError.textContent = authErrorMessage(err instanceof ApplicationError ? err.status : undefined)
      || "Couldn't save your goal — try again.";
    setGoalChoiceDisabled(false);
  });
}

// Keep the rail's exercise block in step with the transport select.
function updateExerciseInfo() {
  if (!ui.exerciseTitle) return;
  var exercise = state.exercise ? state.exercisesById[state.exercise] : null;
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
  }
  registry.forEach(module => module.onExerciseChange?.(exercise, state));
  setupExerciseContour(); // (re)draw or hide the live contour for this exercise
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
function renderSessionPlan() {
  if (!ui.stepper || !state.sessionMachine) return;
  var v = state.sessionMachine.view();
  var locked = railLocked();
  var doneCount = v.stages.filter(function (s) { return s.status === "done"; }).length;
  ui.exerciseSelect.style.display = v.free ? "" : "none";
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
function applyActiveStage() {
  if (!state.sessionMachine) return;
  var v = state.sessionMachine.view();
  if (v.activeStage && state.exercisesById[v.activeStage.exerciseId]) {
    state.exercise = v.activeStage.exerciseId;
    if (ui.exerciseSelect) ui.exerciseSelect.value = state.exercise;
    updateExerciseInfo();
    renderSessionStats();
  } else if (v.activeStage) {
    // The plan referenced an exercise the library didn't deliver — a server
    // regression that would otherwise present as a silently dead rung.
    console.warn("Practice plan stage references unknown exercise", v.activeStage.exerciseId);
  }
  renderSessionPlan();
  applyFeedbackMode(); // a carryover rung forces blind; other rungs restore the saved mode
}

// Stepper arrows: move to the adjacent stage (select also clears the
// free-practice escape, though the arrows only render in guided mode).
function stepStage(delta: number) {
  if (!state.sessionMachine || railLocked()) return;
  var v = state.sessionMachine.view();
  var next = v.activeIndex + delta;
  if (next < 0 || next >= v.stages.length) return;
  state.sessionMachine.select(next);
  applyActiveStage();
}

// Enter (or re-enter) the guided session from the transport pill: the
// machine picks up at the first stage that still needs a take.
function enterGuidedSession() {
  if (!state.sessionMachine || railLocked()) return;
  state.sessionMachine.resume();
  applyActiveStage();
}

// The transport's "switch to free practice" escape hatch: drop guided
// sequencing and fall back to today's free-practice behaviour exactly.
function switchToFreePractice() {
  if (!state.sessionMachine || railLocked()) return;
  state.sessionMachine.switchToFree();
  state.exercise = "";
  if (ui.exerciseSelect) ui.exerciseSelect.value = "";
  updateExerciseInfo();
  renderSessionStats();
  renderSessionPlan();
  applyFeedbackMode(); // leaving a carryover rung restores the saved mode
}

// Advance the ladder after a take is saved (plan progress is per-visit;
// nothing is persisted server-side). Moves to the next rung.
function advanceStage() {
  if (!state.sessionMachine) return;
  var v = state.sessionMachine.view();
  if (v.free || !v.activeStage) return;
  state.sessionMachine.advance();
  applyActiveStage();
}

// ── live exercise contour ────────────────────────────────────────────────
// The [min,max] display range for an exercise's metric (matches the gauges).
function contourMetricRange(exercise: Exercise | null) {
  return exercise && exercise.metric === "formant_dispersion_hz"
    ? { min: RES_MIN, max: RES_MAX }
    : L.pitchRange(L.exerciseBand(exercise) || takeBands().target);
}

// Only drill/phrase exercises with target points carry a live contour STRIP.
// The server still scores every armed exercise (a warmup streams score
// frames like any other); this only decides whether the strip renders —
// warmup keeps its gentle no-numbers framing, carryover stays ear-first, and
// free practice has no exercise at all.
function exerciseHasContour(exercise: Exercise | null) {
  return !!(
    exercise &&
    (exercise.stage_kind === "drill" || exercise.stage_kind === "phrase") &&
    exercise.targets &&
    exercise.targets.length
  );
}

// Draw the target contour for the armed exercise and reset the live tally, or
// hide the strip when the current selection has no contour. Called whenever
// the exercise selection changes (manual pick or a stage advance).
function setupExerciseContour() {
  if (!ui.contourStrip) return;
  var exercise = state.exercise ? state.exercisesById[state.exercise] : null;
  var range = contourMetricRange(exercise);
  const notifyContour = () => registry.forEach(module => module.onContourSetup?.(
    exercise, range, { width: CONTOUR_W, height: CONTOUR_H }, state));
  if (!exercise || exercise.scoring_enabled === false || !exercise.targets || !exercise.targets.length) {
    state.contour.active = false;
    ui.contourStrip.style.display = "none";
    notifyContour();
    return;
  }
  state.contour = {
    active: true,
    id: exercise.id,
    duration: exercise.duration_s,
    min: range.min,
    max: range.max,
    within: 0,
    scored: 0,
    points: [],
    lastDot: null,
  };
  ui.contourTarget.setAttribute(
    "d",
    L.contourPath(exercise.targets, exercise.duration_s, range.min, range.max, CONTOUR_W, CONTOUR_H)
  );
  ui.contourTrace.setAttribute("d", "");
  ui.contourDot.setAttribute("visibility", "hidden");
  ui.contourLabel.textContent = exercise.title + " contour";
  ui.contourPct.textContent = "—";
  ui.contourStrip.style.display = exerciseHasContour(exercise) ? "" : "none";
  notifyContour();
}

// Fold one streamed exercise-frame score into the live contour tally + trace
// buffer. Pure ACCUMULATION, no DOM: it must run once per packet (a batched
// drain has to count every frame's verdict and plot every observed point, or
// the on-contour % undercounts), while the paint below is coalesced per
// animation frame with the rest of the live render.
function ingestExerciseScore(score: Contracts["RealtimePacket"]["exercise"], gatedVoiced: boolean) {
  var c = state.contour;
  if (!c.active || !score || score.exercise_id !== c.id) return;
  // The server computes the verdict from the raw frame, upstream of the
  // client's voicing-onset gate — so a pitch-metric score for a frame the
  // gate refused carries onset-junk F0. Mirror the gate: no verdict
  // tallied, a gap in the trace, exactly as if the frame were unvoiced
  // (which, per the gate, it effectively still is). Dispersion-metric
  // scores don't ride frame voicing (the rolling estimate spans windows),
  // so they pass untouched.
  if (score.metric === "pitch_hz" && !gatedVoiced) {
    c.points.push(null);
    if (c.points.length > CONTOUR_POINTS_MAX) c.points.shift();
    return;
  }
  // Tally only frames with a real verdict: a malformed score frame (observed
  // value but no boolean within_target) must not silently count as a miss.
  L.accumulateExerciseScore(c, score, gatedVoiced);
  var pt = L.contourObservedPoint(score, c.duration, c.min, c.max, CONTOUR_W, CONTOUR_H);
  // A null (unvoiced / missing metric) breaks the trace so a gap shows.
  c.points.push(pt);
  if (c.points.length > CONTOUR_POINTS_MAX) c.points.shift();
  // The marker dot holds the last actually-observed point through unvoiced
  // gaps (same as when the dot was only moved on a non-null frame).
  if (pt) c.lastDot = pt;
}

// Paint the live contour from the accumulated tally: the trace path, the
// marker at the last observed point, and the on-contour %. Runs from the
// coalesced renderLive — once per animation frame, after every packet in
// the batch has been ingested above.
function renderExerciseContour() {
  var c = state.contour;
  if (!c.active) return;
  setAttr(ui.contourTrace, "d", L.contourTracePath(c.points));
  if (c.lastDot) {
    setAttr(ui.contourDot, "cx", c.lastDot.x.toFixed(1));
    setAttr(ui.contourDot, "cy", c.lastDot.y.toFixed(1));
    setAttr(ui.contourDot, "visibility", "visible");
  }
  var pct = L.onContourPercent(c.within, c.scored);
  setText(ui.contourPct, pct == null ? "—" : "on contour " + pct + "%");
}

function scoreCell(label: string, valueNode: HTMLElement) {
  return el("div", { class: "score-cell px-4", children: [
    el("div", { class: "kicker", text: label }),
    el("div", { class: "mt-1.5 text-sm font-600", children: [valueNode] }),
  ] });
}

// The recap panel that replaces the gauges in the hero after Stop. Read
// order matches decision order: headline, the numbers, then the one
// decision this state holds — Save or Discard.
function buildRecap() {
  ui.summaryHeadline = el("p", { class: "text-xl font-700 leading-snug mt-2", text: "" });
  // Why a poor take was poor, shown above the blurred numbers so it reads
  // before the decision.
  ui.takeQualityNote = el("p", { class: "text-sm mt-2 leading-relaxed", style: "display:none;color:var(--rust)" });
  // Listen-back: the held take's own audio (GET /jobs/{id}/audio). Native
  // controls keep it accessible; the block hides when the take wasn't held
  // (a connection drop leaves no audio, so the recap degrades to numbers).
  ui.recapAudio = el("audio", { class: "w-full mt-3", attrs: { controls: "", preload: "none" },
    // With preload=none a 404 (the held take expired and was reaped) only
    // surfaces when the user presses play — swap the dead native player for
    // an honest note instead of a browser-generic error.
    on: { error: function () {
      if (!ui.recapAudio.getAttribute("src")) return; // src cleared, not a load failure
      ui.recapAudio.style.display = "none";
      ui.recapAudioGone.style.display = "";
    } } });
  ui.recapAudioGone = el("p", { class: "text-fog2 text-sm mt-3", style: "display:none",
    text: "The take's audio is no longer available to play back." });
  ui.recapPlayer = el("div", { class: "recap-player w-full", style: "display:none", children: [
    el("p", { class: "kicker justify-center mb-2", text: "Listen back first" }),
    ui.recapAudio,
    ui.recapAudioGone,
  ] });
  // Ear-first self-rating (1–5). The numbers stay blurred until the user rates
  // OR explicitly asks to see them — the ear leads, and it is never forced.
  ui.ratingDots = [];
  var dotsRow = el("div", { class: "flex items-center justify-center gap-2.5 mt-3" });
  dotsRow.appendChild(el("span", { class: "text-fog2 text-xs mr-1", text: "not yet" }));
  [1, 2, 3, 4, 5].forEach(function (n) {
    var dot = el("button", { class: "rate-dot", text: String(n),
      attrs: { type: "button", "aria-label": n + " of 5" },
      on: { click: function () { rateTake(n); } } });
    ui.ratingDots.push(dot);
    dotsRow.appendChild(dot);
  });
  dotsRow.appendChild(el("span", { class: "text-fog2 text-xs ml-1", text: "close" }));
  ui.ratingBlock = el("div", { class: "w-full text-center mt-6", children: [
    el("p", { class: "font-600", text: "How close did that sound to the voice you're building?" }),
    el("p", { class: "text-fog2 text-xs mt-1", text: "by ear — before the numbers" }),
    dotsRow,
    el("a", { class: "reset-link mt-3 inline-block", attrs: { href: "#", role: "button" },
      text: "show the numbers without rating",
      on: { click: function (e) { e.preventDefault(); revealNumbers(); } } }),
  ] });
  // The numbers, blurred until rated/skipped. summaryStats keeps its existing
  // shape (finishSession fills it) so the objective read is unchanged.
  ui.summaryStats = el("div", { class: "w-full grid grid-cols-2 gap-x-10 gap-y-7 mt-5 text-center" });
  ui.recapDelta = el("p", { class: "text-fog2 text-sm mt-4 leading-relaxed", text: "" });
  ui.numbersBlock = el("div", { class: "recap-numbers blurred w-full mt-6", children: [
    el("p", { class: "kicker justify-center mb-3", text: "Now the numbers" }),
    ui.summaryStats,
    ui.recapDelta,
    ui.recapNumbers = el("div", { class: "w-full" }),
  ] });
  ui.saveBtn = el("button", { class: "btn-amber rounded-xl px-5 h-10 text-sm", text: "Save and analyze", attrs: { type: "button" }, on: { click: saveSummary } });
  ui.discardBtn = el("button", { class: "btn-ghost rounded-xl px-4 h-10 text-sm", text: "Discard", attrs: { type: "button" }, on: { click: discardSummary } });
  ui.tryAgainBtn = el("button", { class: "btn-amber rounded-xl px-5 h-10 text-sm", text: "Try again", attrs: { type: "button" }, style: "display:none", on: { click: retryTake } });
  ui.summaryActions = el("div", { class: "flex items-center justify-center gap-3 mt-8", children: [ui.discardBtn, ui.saveBtn, ui.tryAgainBtn] });
  // Saving a take in a guided session also advances the ladder; say so.
  ui.saveHint = el("p", { class: "text-fog2 text-xs mt-3", style: "display:none", text: "Saving files this take and moves you to the next stage." });
  // Save failures report here, under the button the user just clicked —
  // the top-bar status line is across the page and easy to miss.
  ui.saveError = el("p", { class: "text-xs mt-3", style: "display:none;color:var(--rust)" });
  return el("div", { class: "w-full flex flex-col items-center text-center", attrs: { "data-block": "summary" }, style: "display:none", children: [
    el("p", { class: "kicker justify-center mb-2", text: "Take recap" }),
    ui.summaryHeadline,
    ui.recapHeadline = el("div", { class: "w-full" }),
    ui.takeQualityNote,
    ui.recapPlayer,
    ui.ratingBlock,
    ui.numbersBlock,
    ui.recapAfterNumbers = el("div", { class: "w-full" }),
    ui.summaryActions,
    ui.saveHint,
    ui.saveError,
  ] });
}

// Ear-first rating: record the 1–5 self-rating, light the dots up to it, and
// reveal the numbers. Ignored once the take has been saved (buttons gone).
function rateTake(n: number) {
  state.selfRating = n;
  ui.ratingDots.forEach(function (dot, i) { dot.classList.toggle("on", i < n); });
  revealNumbers();
}

// Reveal the objective numbers (un-blur). Reached by rating or by the explicit
// "show the numbers" escape — the gate never forces a rating.
function revealNumbers() {
  if (ui.numbersBlock) ui.numbersBlock.classList.remove("blurred");
}

// Reset the rating gate for a fresh recap: clear the rating, re-blur the
// numbers, and dim every dot.
function resetRatingGate() {
  state.selfRating = null;
  if (ui.numbersBlock) ui.numbersBlock.classList.add("blurred");
  (ui.ratingDots || []).forEach(function (dot) { dot.classList.remove("on"); });
}

function showRecap() {
  ui.gaugePanel.style.display = "none";
  ui.savedNote.style.display = "none";
  ui.recapPanel.style.display = "";
  renderSessionPlan(); // the rail locks while the recap decision pends
  syncTransport();
}

function showGauges() {
  ui.recapPanel.style.display = "none";
  ui.gaugePanel.style.display = "";
  syncTransport();
  renderSessionPlan(); // re-render the rail with the current lock state
}

// The transport button reads Stop while a take runs and Start otherwise.
// It is disabled while a take starts up (Start clicked, no server ack yet),
// while Stop finishes, and while a recap pends: the recap holds ONE decision
// (Save / Discard), a Start mid-decision would silently abandon the unsaved
// take and strand its held job, and Save is the screen's one primary action
// until then, so the button drops to secondary.
function syncTransport() {
  var btn = ui.transportBtn;
  var label = state.running ? "Stop" : "Start";
  if (ui.transportLabel.textContent !== label) {
    ui.transportLabel.textContent = label;
    btn.replaceChild(state.running ? stopIcon() : micIcon(), btn.firstChild as Node);
  }
  var recapPending = !state.running && !!state.lastSummary;
  btn.disabled = state.running ? state.finishing : state.starting || recapPending || registry.transportLocked(state);
  btn.title = recapPending ? "Save or discard the finished take first" : "";
  btn.classList.toggle("btn-amber", !recapPending);
  btn.classList.toggle("btn-ghost", recapPending);
  if (state.running || state.starting) ui.bar.setAttribute("data-take", "live");
  else ui.bar.removeAttribute("data-take");
  takeActivity.set(state.running || state.starting);
  renderTargetSketch();
  registry.forEach(module => module.onTransportSync?.(state));
}

function buildTargetSketch() {
  ui.sketchButtons = {};
  var picker = el("div", { class: "seg mt-2", attrs: { role: "group", "aria-label": "Vowel" } });
  L.TARGET_VOWELS.forEach(function (choice) {
    var btn = el("button", { text: choice.label, attrs: { type: "button", "aria-pressed": "false" },
      on: { click: function () {
        targetSketch.vowel = choice.vowel;
        targetSketch.failedKey = null;
        targetSketch.waitingKey = null;
        if (runtimeConsented()) { renderTargetSketch(); return; }
        // The browser build renders with the analysis runtime, so a press asks before
        // downloading it; it does not ask when the runtime is installed.
        confirmPracticeDownload("hear the target").then(renderTargetSketch, function (err: unknown) {
          console.warn("Practice could not check the analysis runtime", err);
        });
      } } });
    ui.sketchButtons[choice.vowel] = btn;
    picker.appendChild(btn);
  });
  ui.sketchAudio = el("audio", { class: "w-full mt-3", attrs: { controls: "", preload: "none" },
    // The player is hidden during a take, but a media key can still start it.
    on: { play: function () { if (takeActive()) ui.sketchAudio.pause(); } } });
  ui.sketchNote = el("p", { class: "text-xs text-fog2 mt-2", text: "" });
  ui.sketchBlock = el("div", { class: "rule mt-5 pt-5", style: "display:none", children: [
    el("div", { class: "set-label", text: "Hear the target" }),
    picker,
    ui.sketchAudio,
    ui.sketchNote,
  ] });
  return ui.sketchBlock;
}

// Error codes meaning this install cannot synthesize at all: the server
// without the optional renderer, or a browser runtime without its render wheel.
var SYNTHESIS_MISSING = ["synthesis_unavailable", "CAPABILITY_UNAVAILABLE"];

function loadSynthesisCapability() {
  application.getCapabilities().then(function (caps) {
    var synthesis = caps.optional.synthesis;
    targetSketch.available = !!(synthesis && synthesis.klattwerk);
    renderTargetSketch();
  }, function (err: unknown) {
    console.warn("Practice could not read the synthesis capability", err);
  });
}

function takeActive() {
  return state.running || state.starting || state.finishing;
}

function releaseTargetSketch() {
  targetSketch.artifact?.release();
  targetSketch.artifact = null;
  targetSketch.loadedKey = null;
  ui.sketchAudio.removeAttribute("src");
}

// Show the block for the profile bands (the server renders those, not an
// exercise's) and render the sketch when the bands or vowel changed.
function renderTargetSketch() {
  if (!ui.sketchBlock) return;
  var view = L.targetSketchRequest({
    pitchTarget: state.target, resonanceTarget: state.resonanceTarget, vowel: targetSketch.vowel,
    synthesisAvailable: targetSketch.available && !targetSketch.refused, takeActive: takeActive(),
  });
  ui.sketchBlock.style.display = view.reason === "unavailable" || view.reason === "missing_band" ? "none" : "";
  L.TARGET_VOWELS.forEach(function (choice) {
    var btn = ui.sketchButtons[choice.vowel];
    var on = choice.vowel === targetSketch.vowel;
    btn.classList.toggle("on", on);
    btn.setAttribute("aria-pressed", on ? "true" : "false");
    btn.disabled = !view.request;
  });
  ui.sketchAudio.style.display = view.request ? "" : "none";
  ui.sketchNote.textContent = view.reason === "take_active" ? "Stop the take first"
    : targetSketch.failedKey ? "Couldn't render the target sound" : "";
  if (!view.request) {
    if (!ui.sketchAudio.paused) ui.sketchAudio.pause();
    targetSketch.generation += 1;
    targetSketch.pendingKey = null;
    if (view.reason === "missing_band") releaseTargetSketch();
    return;
  }
  var bands = [state.target!, state.resonanceTarget!];
  var key = [bands[0].low, bands[0].high, bands[1].low, bands[1].high, view.request.vowel].join(",");
  // The browser build renders nothing until the runtime is installed or its download agreed.
  if (key === targetSketch.waitingKey && !runtimeConsented()) {
    ui.sketchAudio.style.display = "none";
    return;
  }
  if (key === targetSketch.loadedKey || key === targetSketch.pendingKey
    || key === targetSketch.failedKey) return;
  var generation = ++targetSketch.generation;
  targetSketch.pendingKey = key;
  targetSketch.failedKey = null;
  ui.sketchNote.textContent = "";
  // The loaded audio is for another vowel or older bands; never leave it playable.
  if (!ui.sketchAudio.paused) ui.sketchAudio.pause();
  releaseTargetSketch();
  var request = view.request;
  runtimeUsableWithoutAsking().then(function (usable) {
    return usable ? application.synthesizeSketch(request) : null;
  }).then(function (sketch) {
    if (generation !== targetSketch.generation) {
      sketch?.audio.release();
      return;
    }
    targetSketch.pendingKey = null;
    if (!sketch) {
      targetSketch.waitingKey = key;
      renderTargetSketch();
      return;
    }
    targetSketch.artifact = sketch.audio;
    targetSketch.loadedKey = key;
    ui.sketchAudio.setAttribute("src", sketch.audio.url);
  }, function (err: unknown) {
    if (generation !== targetSketch.generation) return;
    targetSketch.pendingKey = null;
    if (err instanceof ApplicationError && SYNTHESIS_MISSING.indexOf(err.code) !== -1) {
      targetSketch.refused = true;
    } else {
      console.warn("Practice could not render the target sketch", err);
      targetSketch.failedKey = key;
    }
    renderTargetSketch();
  });
}

// ── readout updates ────────────────────────────────────────────────────────
function renderTrace(color: string | null) {
  var range = L.pitchRange(takeBands().target);
  setAttr(ui.trace, "d", L.tracePath(state.trace, range.min, range.max, 600, 140));
  if (color) setAttr(ui.trace, "stroke", color);
}

// ── transport ──────────────────────────────────────────────────────────────
function setStatus(msg: string) { ui.status.textContent = msg; }

// Wipe one take's story off the session panel: tallies, samples, trace, and
// the aside's cells all back to their idle "—" state. Runs when a take
// starts (a fresh story) AND when the recap resolves — a discarded take's
// numbers must not keep narrating "this session", and a saved take's live
// in the practice log and the saved note, not on the panel.
function clearSessionPanel() {
  recapAudioArtifact?.release();
  recapAudioArtifact = null;
  ui.recapAudio?.removeAttribute("src");
  state.pitchSamples = [];
  state.dispersionSamples = [];
  state.trace = [];
  state.heldJobId = null;
  state.startMs = 0;
  state.stoppedAtMs = 0;
  state.voicedS = 0;
  state.pitchScoredS = 0;
  state.inTargetS = 0;
  state.audioS = 0;
  state.clippedS = 0;
  state.selfRating = null;
  state.live = null;
  pitchDisplay.reset();
  pitchCenter.reset();
  dispersionDisplay.reset();
  voicingGate.reset();
  // The take's story is over: thaw the scoring bands and redraw the arcs
  // and aside from the live profile pair (they may have moved while the
  // take held its frozen ones). startTake() re-freezes right after this runs.
  state.take = null;
  updateBands();
  renderTargetAside();
  renderTrace(null);
  ui.voicedText.textContent = "—";
  ui.durationText.textContent = "0:00";
  ui.levelFill.style.width = "0%";
  ui.clipText.textContent = "no clipping";
  renderSessionStats(); // reset the cells to "—"
  slots.recapHeadline.replaceChildren();
  slots.recapNumbers.replaceChildren();
  slots.recapAfterNumbers.replaceChildren();
  registry.forEach(module => module.onReset?.(state));
}

// Practice's question before it downloads the analysis runtime; `verb` names
// the action on the agree button.
function confirmPracticeDownload(verb: string) {
  return confirmRuntimeDownload("practice", function (notice) { ui.main.prepend(notice); }, verb);
}

// The first take on a device downloads the analysis runtime, so Start asks first.
// Agreeing also builds the exercise list a refusal on opening Practice left empty.
function start() {
  if (state.running || state.starting || !realtimeClient || registry.transportLocked(state)) return;
  confirmPracticeDownload("start").then(function (agreed) {
    if (!agreed) return;
    startTake();
    loadExercises();
  }, function (err) {
    setStatus("The analysis runtime could not be checked: " + errorMessage(err));
  });
}

function startTake() {
  // Guard on `starting` too, not just `running`: running only flips true on
  // the server's started ack, so during the multi-second startup window
  // (mic permission prompt + WS handshake) a second click used to sail past
  // the guard and create a SECOND RealtimeClient — two mic streams feeding
  // the same reducers (double-counted tallies) with the first client leaked.
  // The flag also keeps showGauges() below from re-enabling the Start
  // button mid-startup; every terminal path (onStarted, or a failure
  // reaching resetTransport) settles both the flag and the button.
  if (state.running || state.starting || !realtimeClient || registry.transportLocked(state)) return;
  state.starting = true;
  // A cancel token can only belong to the startup it cancelled; a fresh
  // take must never inherit one (onStarted would refuse to arm it).
  state.cancelStartup = false;
  syncTransport();
  // Lock the exercise pick with the button: the startup window (mic
  // permission + WS handshake) is seconds long, and a pick landing inside
  // it would relabel a take the server armed for the old exercise.
  ui.exerciseSelect.disabled = true;
  clearSessionPanel();
  // Freeze the scoring bands AND their provenance for the whole take
  // (AFTER clearSessionPanel, which thaws; see takeBands): a targets
  // refresh resolving mid-take — activate() fires one on every revisit —
  // must not switch the band under samples already scored against
  // another, and the recap must narrate the take's own load story.
  freezeTake();
  setupExerciseContour(); // redraw the target contour and clear the on-contour tally
  registry.forEach(module => module.onTakeStart?.(state.take, state));
  showGauges();
  ui.savedNote.style.display = "none";
  // Every callback below is identity-guarded: it acts only while THIS
  // client is still state.client. A superseded client's terminals can land
  // arbitrarily late — the canonical case is a startup abandoned during
  // the mic-permission prompt, whose getUserMedia rejection fires whenever
  // the prompt finally resolves, possibly after a NEWER take has started.
  // Unguarded, that stale rejection reset the newer take's transport out
  // from under it: a hot mic with running=true but state.client null — no
  // Stop, no leave-stop, only a reload. Identity makes staleness
  // structural instead of a timing accident.
  var client: RealtimeController;
  client = realtimeClient.create({
    onPacket: handlePacket,
    // Refuse to arm a startup the surface already cancelled (the leave
    // path below sets cancelStartup before its stop(), and the client
    // also suppresses onStarted once a stop was requested — this guard
    // covers both, so `starting` survives for the terminals to read).
    onStarted: function () {
      if (state.client !== client || state.cancelStartup) return;
      state.running = true; state.starting = false; state.finishing = false; state.startMs = Date.now(); syncTransport(); ui.exerciseSelect.disabled = true; ui.liveDot.classList.remove("idle"); setStatus("Listening…");
    },
    // Stop finalizes the WAV into a held job (finalize: hold declared at
    // start) — Save submits its analysis, Discard deletes it. The recap
    // appears on either terminal so a legacy discard can't strand the UI.
    // EXCEPT for a cancelled startup (`starting` still set: the server
    // never acked a real start; or cancelStartup: the leave path asked for
    // cancellation before any ack could race the stop) — nothing was
    // practiced, and a recap would demand a Save/Discard decision about
    // nothing while locking Start behind it. Drop whatever job the server
    // minted and reset instead.
    // `notice` is set when capture ended early (size limit, live preview
    // failure, tab hidden, microphone lost) and the audio recorded so far was
    // saved as the held take.
    onStopped: function (jobId, notice) {
      if (state.client !== client) return;
      if (state.starting || state.cancelStartup) {
        if (jobId) deleteHeldJob(jobId);
        resetTransport("Practice take cancelled.");
        return;
      }
      state.heldJobId = jobId || null; finishSession();
      if (notice) setStatus(notice + " The take up to that point was kept — save or discard it.");
    },
    onDiscarded: function () {
      if (state.client !== client) return;
      if (state.starting || state.cancelStartup) { resetTransport("Practice take cancelled."); return; }
      finishSession();
    },
    // A drop mid-take must not cost the session: the recap is computed
    // client-side from packets already streamed, so finish into the recap
    // (Save still offered) instead of throwing the take away. A cancelled
    // startup that terminates via an error frame (a zero-audio stop makes
    // the server refuse finalization as too short) is still a cancel — the
    // user asked to leave, not a recording that failed.
    // A take whose audio could not be saved arrives as `recording` and is
    // offered for download next to the message.
    onError: function (msg, recording) {
      if (state.client !== client) return;
      if (state.cancelStartup) { resetTransport("Practice take cancelled."); return; }
      if (state.running && state.pitchSamples.length) {
        finishSession();
        setStatus((msg || "Connection lost.") + (recording ? "" : " The take was kept — save or discard it."));
      } else {
        resetTransport(msg || "Microphone error.");
      }
      if (recording) ui.status.append(" ", recordingDownloadButton(recording, "btn-ghost rounded-lg px-3 h-8 text-xs"));
    },
    // The client's status hints ("Live preview running.", "Discarding live
    // preview…") describe the Studio preview panel, not a practice take —
    // once the surface is running or finishing it owns its label
    // ("Listening…", "Finishing…"), so only pre-start hints pass through.
    onStatus: function (msg) {
      if (state.client !== client) return;
      if (!state.running && !state.finishing) setStatus(startupStatus(msg));
    },
  });
  state.client = client;
  Promise.resolve().then(function () {
    return app.getRealtimeConfig();
  }).then(function (config) {
    if (state.client !== client) return;
    if (state.cancelStartup) { resetTransport("Practice take cancelled."); return; }
    // The server wants the full exercise definition object (RealtimeConfig
    // rejects a bare id string), so resolve the selected id through the
    // library map.
    var exercise = state.exercise ? state.exercisesById[state.exercise] : null;
    if (exercise) config.exercise = exercise;
    // Practice reads frame pitch, levels, resonance and the exercise score from
    // each packet (handlePacket); the rolling, sibilant and quality estimates
    // in the shared realtime config are not computed for a take.
    config.enabled_metrics = PRACTICE_METRICS;
    // Hold the finalized WAV for the Save decision instead of auto-running
    // analysis; the label pre-names the eventual session after the exercise.
    var finalize = {
      mode: "hold" as const,
      label: exercise ? "Practice — " + exercise.title : "Practice — free practice",
    };
    setStatus(startupStatus("Requesting microphone…"));
    return client.start({ config: config, finalize: finalize });
  }).catch(function (err) {
    // Same identity guard as the callbacks: a superseded startup's late
    // rejection (see the closure comment above) is not ours to act on.
    if (state.client !== client) return;
    if (state.cancelStartup) { resetTransport("Practice take cancelled."); return; }
    resetTransport((err && err.message) || "Could not start the microphone.");
  });
}

function stop() {
  // The `finishing` guard makes Stop single-shot: the server round trip
  // runs seconds, and a second impatient click used to re-run this body —
  // un-freezing the stoppedAtMs snapshot (inflating the recap and the
  // saved duration by the wait) and sending a duplicate stop control frame.
  if (!state.running || state.finishing || !state.client) return;
  // Finish with `stop`: the server writes the durable WAV into a held job
  // (analysis deferred — finalize: hold was declared at start) so the Save
  // decision can run the same full analysis an upload gets. Discard deletes
  // the held job; nothing persists without an explicit Save.
  state.finishing = true;
  syncTransport();
  // Freeze the session length at the click, not after the server round
  // trip, so the recap doesn't inflate by the teardown latency.
  state.stoppedAtMs = Date.now();
  setStatus("Finishing…");
  state.client.stop();
}

function resetTransport(msg: string) {
  state.running = false;
  state.starting = false;
  state.finishing = false;
  state.cancelStartup = false;
  state.client = null;
  // Drop the live render snapshot so a rAF frame queued before Stop (or a
  // stale one surviving into the next take) can never repaint old data —
  // renderLive's guard then holds by invariant, not timing.
  state.live = null;
  ui.liveDot.classList.add("idle");
  if (state.exercisesStale) {
    state.exercisesStale = false;
    loadExercises(true, state.exercisesKeepPlan);
  }
  // Failure paths end here without a recap: thaw the frozen bands so the
  // idle gauges follow the profile again. While a recap pends the freeze
  // stays — its cells still narrate the bands the take was scored against
  // — and clearSessionPanel thaws when the decision resolves.
  if (!state.lastSummary) {
    state.take = null;
    updateBands();
    renderTargetAside();
  }
  ui.exerciseSelect.disabled = false;
  pitchDisplay.reset();
  pitchCenter.reset();
  dispersionDisplay.reset();
  voicingGate.reset();
  state.gauges.forEach(function (g) {
    g.renderIdle("Ready");
    // Clear the spoken readout + its throttle so the next take announces from
    // scratch rather than deduping against last take's final reading.
    g._lastReadout = "";
    g._lastReadoutMs = 0;
    if (g.live) g.live.textContent = "";
  });
  // The aside meter must not freeze at its last live fill through the recap.
  ui.levelBarText.textContent = "";
  ui.levelFill.style.width = "0%";
  ui.clipText.textContent = "no clipping";
  // Failure paths (a startup error, a too-short take) end here without a
  // recap; the rail must unlock again. Recap paths re-lock via showRecap.
  if (!state.lastSummary) registry.forEach(module => module.onReset?.(state));
  syncTransport();
  renderSessionPlan();
  setStatus(msg || "Ready");
}

// Ingest one packet's DATA every time (trace, tallies, rolling estimates,
// samples) — that must never be dropped — then request a single coalesced
// paint. The server batches a drain's packets into one WS frame that
// realtime-client fans back out into N synchronous handlePacket calls in one
// tick (worst on backpressure recovery); the heavy DOM/SVG paint (gauges + the
// up-to-400-point trace path) then only needs to run once, for the latest
// state, instead of N times with only the last visible (M9). All of this
// packet's data is folded into state below, so the coalesced frame still
// reflects every packet in the batch — only the redundant paints are dropped.
function handlePacket(packet: Contracts["RealtimePacket"]) {
  var frame = packet.frame;
  var resonance = (packet && packet.resonance) || null;
  var nowMs = Date.now();
  // Onset-gated voicing: the first voiced packet after silence straddles
  // the onset and its F0 is routinely garbage — every consumer below
  // (trace, tallies, displays, summary samples) sees the gated verdict so
  // the junk frame never lands anywhere. See createVoicingGate for the
  // perceptual budget.
  var voiced = voicingGate.accept(!!frame.voiced);
  var voicedF0 = voiced && frame.f0_hz != null ? frame.f0_hz : null;
  var pitchAmbiguous = L.pitchAmbiguous(frame);
  var scoredPitchF0 = !pitchAmbiguous ? voicedF0 : null;
  // The realtime resonance estimate serializes as `formant_dispersion_hz`
  // (RealtimeResonanceEstimate.to_dict).
  var disp = resonance?.formant_dispersion_hz ?? null;

  // One trace slot per packet. Silence and pitch-ambiguous frames both show
  // as gaps, while the fixed slot cadence keeps the last-8-seconds axis true.
  state.trace.push(scoredPitchF0);
  if (state.trace.length > TRACE_LEN) state.trace.shift();
  var frameS = frame.duration_s != null ? frame.duration_s : 0.02;
  // Pitch dwell is per eligible voiced frame — ambiguous contextual holds
  // are omitted from both numerator and denominator.
  // No band targeted → no dwell tally. The tally scores against the take's
  // frozen band (takeBands), never the live profile band a mid-take refresh
  // may have moved.
  var scoringBands = takeBands();
  if (voiced) {
    state.voicedS += frameS;
  }
  state.audioS += frameS;
  if (packet && packet.input) state.clippedS += packet.input.clipping_fraction * frameS;
  if (scoredPitchF0 != null) {
    state.pitchScoredS += frameS;
    if (
      scoringBands.target &&
      L.pitchState(scoredPitchF0, scoringBands.target.low, scoringBands.target.high) === "in"
    ) {
      state.inTargetS += frameS;
    }
  }
  if (disp != null) state.dispersionSamples.push(disp);

  // Both displays advance on every packet (trace colour + summary stay
  // correct even when a gauge is hidden); visible gauges render from them.
  var pitchView = pitchDisplay.update(nowMs, voicedF0);
  var centerView = pitchCenter.update(nowMs, scoredPitchF0);
  var dispView = dispersionDisplay.update(nowMs, disp);
  if (scoredPitchF0 != null) state.pitchSamples.push(scoredPitchF0);
  // Contour accumulation is also per packet (packet.exercise =
  // ExerciseFrameScore): every frame's verdict and observed point must be
  // counted, or a batched drain would undercount the on-contour %. The
  // contour PAINT rides the coalesced renderLive below.
  if (packet && packet.exercise) ingestExerciseScore(packet.exercise, scoredPitchF0 != null);

  // Snapshot the per-packet render inputs; renderLive paints from this plus the
  // accumulated session state. The realtime frame carries rms_dbfs (level_dbfs
  // never existed — the old fallback chain read a phantom field first).
  state.live = {
    pitchView: pitchView,
    centerView: centerView,
    dispView: dispView,
    level: L.levelLabel(frame.rms_dbfs ?? null),
    levelFillPct: (L.levelFraction(frame.rms_dbfs ?? null) * 100).toFixed(0),
    clipping: packet && packet.input ? packet.input.clipping_fraction : null,
    // The trace colour tracks the last packet's pitch state (null in silence).
    traceColor: scoredPitchF0 != null && pitchView.state ? STATE_INK[pitchView.state] : null,
  };
  registry.forEach(module => module.onPacket?.(packet.exercise, voiced, frameS, state.take, state));
  scheduleLiveRender();
}

// Paint the live cockpit from the latest packet snapshot (state.live) plus the
// accumulated session state. Coalesced to one call per animation frame by
// scheduleLiveRender, so a batch of packets repaints the gauges + trace once.
// A frame queued just before Stop is dropped: resetTransport clears running
// and has already painted the idle state, which a stray paint must not undo.
function renderLive() {
  const live = state.live;
  if (!live || !state.running) return;
  // The clock and the voiced tally are session facts, not voicing facts —
  // tick them so silence doesn't freeze the readout.
  setText(ui.durationText, state.startMs ? clock((Date.now() - state.startMs) / 1000) : "0:00");
  var elapsedS = state.startMs ? (Date.now() - state.startMs) / 1000 : 0;
  var voicedPct = L.voicedPercent(state.voicedS, elapsedS);
  setText(ui.voicedText, voicedPct == null ? "—" : String(Math.round(voicedPct)));
  setText(ui.levelBarText, "· " + live.level.text);
  setClass(ui.levelBarText, live.level.quiet ? "" : "mono");
  var levelWidth = live.levelFillPct + "%";
  if (ui.levelFill.style.width !== levelWidth) ui.levelFill.style.width = levelWidth;
  setText(ui.clipText, live.clipping != null && live.clipping > 0
    ? "clipping " + (live.clipping * 100).toFixed(1) + "%"
    : "no clipping");
  var nowMs = Date.now();
  state.gauges.forEach(function (g) {
    var o = g.def.key === "f0" ? liveOpts(live.pitchView, live.centerView) : rollingOpts(live.dispView);
    g.render(o);
    announceReadout(g, o, nowMs);
  });
  renderSessionStats();
  // Contour paint from the per-packet tally (ingestExerciseScore); a no-op
  // unless a drill/phrase contour is armed for this exercise.
  renderExerciseContour();
  renderTrace(live.traceColor);
  registry.forEach(module => module.onRenderLive?.(state));
}

// One shared coalescer: rAF in the browser (and the jsdom harness), synchronous
// when requestAnimationFrame is absent so behaviour is identical, uncoalesced.
var scheduleLiveRender = L.createFrameScheduler<void>(
  (typeof window !== "undefined" && typeof window.requestAnimationFrame === "function")
    ? window.requestAnimationFrame.bind(window)
    : null,
  renderLive
);

// ── post-Stop summary ────────────────────────────────────────────────────
function finishSession() {
  registry.forEach(module => module.onTakeEnd?.(state.take, state));
  var endMs = state.stoppedAtMs || Date.now();
  var durationS = state.startMs ? (endMs - state.startMs) / 1000 : 0;
  // A null band (tracking-only profile) flows through: percentInTarget comes
  // back null and every banded readout below degrades to the medians. The
  // band is the take's frozen pair (takeBands) — the same one every packet
  // was tallied against — not whatever the profile says by Stop time.
  var takeExercise = state.take && state.take.exercise;
  var takeTarget = takeExercise ? L.exerciseBand(takeExercise) : takeBands().target;
  var summary = L.summarize(
    state.pitchSamples,
    state.dispersionSamples,
    takeTarget ? takeTarget.low : null,
    takeTarget ? takeTarget.high : null
  );
  if (takeTarget && takeExercise && takeExercise.metric === "formant_dispersion_hz") {
    summary.percentInTarget = L.summarize(state.dispersionSamples, [], takeTarget.low, takeTarget.high).percentInTarget;
  }
  // Snapshot the exercise label now — resetTransport re-enables the select
  // while the recap is up, and a save must record what was practiced, not
  // whatever the dropdown says by the time Save is clicked. The record's
  // exercise field is a display label (PracticeRecordCreate), so store the
  // human title, not the library id the select carries.
  var exercise = state.take ? state.take.exercise : (state.exercise ? state.exercisesById[state.exercise] : null);
  // Snapshot the guided-session context the take was practiced under, so Save
  // records what was actually done even though resetTransport re-enables the
  // controls (and a stage advance may move on) before Save is clicked.
  var stageKind = activeStageKind();
  state.lastSummary = {
    duration: durationS,
    summary: summary,
    exerciseTitle: exercise ? exercise.title : null,
    exerciseId: exercise ? exercise.id : null,
    exerciseAdherence: exercise ? L.onContourPercent(state.contour.within, state.contour.scored) : null,
    // Mint the record id once, here, so every Save attempt for THIS recap
    // (the first plus any network-blip retry) carries the same id and the
    // server dedupes them into one row (#341). Minting it in saveSummary
    // would hand each retry a fresh id and defeat the dedupe.
    recordId: recordId(),
    // The held job travels with the recap it belongs to — a connection
    // drop (no stop round-trip) leaves it null and Save degrades honestly
    // to a summary-only record.
    heldJobId: state.heldJobId,
    // The band the take was actually scored against (or null for a
    // band-less take) — the frozen pair from Start, so neither a mid-take
    // refresh nor a Settings edit between Stop and Save can relabel the
    // record with a band the samples never saw.
    targetLow: takeTarget ? takeTarget.low : null,
    targetHigh: takeTarget ? takeTarget.high : null,
    // Guided-session metadata. stage_kind/plan_id are null in free practice;
    // feedback_mode always records the effective mode (fading works in free
    // practice too, so a free take honestly carries "guide"/"glance"/"blind").
    // The mode resolves against the EFFECTIVE stage kind — a manually picked
    // carryover exercise practices blind and must record blind — while the
    // recorded stage_kind stays the machine's (null outside the plan).
    feedbackMode: SP.resolveFeedbackMode(state.feedbackMode, effectiveStageKind()) || "guide",
    stageKind: stageKind,
    // Plan attribution rides the stage: a free-practice take is not part of
    // the plan just because a plan exists today (the machine boots free, so
    // most takes are free) — recording plan_id with stage_kind null broke
    // the contract both fields document.
    planId: stageKind && state.plan ? state.plan.planId : null,
  };
  state.heldJobId = null;
  resetTransport("Stopped.");
  resetRatingGate(); // fresh recap: numbers blurred until the ear rates them

  // Listen-back player: point it at the held take's audio, or hide it when
  // there is no held job (a connection drop left no audio to review). A
  // fresh recap re-arms the player; a load failure swaps in the gone-note.
  recapAudioArtifact?.release();
  recapAudioArtifact = null;
  ui.recapAudio.removeAttribute("src");
  const recap = state.lastSummary;
  // Take recovery offers held takes that no recap holds (#805). Saving or discarding moves the
  // take out of held, so the lock is released only when the next recap replaces this one.
  void recapLock?.then(release => release?.());
  recapLock = recap.heldJobId && "locks" in navigator
    ? holdLock(navigator.locks, heldRecapLock(recap.heldJobId)).catch(error => {
      console.warn("Another tab may offer this take for recovery while its recap is open.", error);
      return null;
    })
    : null;
  if (recap.heldJobId) {
    ui.recapAudio.style.display = "";
    ui.recapAudioGone.style.display = "none";
    ui.recapPlayer.style.display = "";
    application.jobAudio(recap.heldJobId).then(artifact => {
      if (state.lastSummary !== recap) { artifact.release(); return; }
      recapAudioArtifact = artifact;
      ui.recapAudio.setAttribute("src", artifact.url);
    }).catch(error => {
      if (state.lastSummary !== recap) return;
      console.warn("Practice take audio could not load", error);
      ui.recapAudio.style.display = "none";
      ui.recapAudioGone.style.display = "";
    });
  } else {
    ui.recapPlayer.style.display = "none";
  }

  var bandLabel = takeExercise && takeExercise.metric === "formant_dispersion_hz" ? "live resonance in the target band" : "pitch in the target band";
  ui.summaryHeadline.textContent = summary.percentInTarget == null
    ? clock(durationS) + " practiced"
    : clock(durationS) + " practiced · " + Math.round(summary.percentInTarget) + "% " + bandLabel;
  while (ui.summaryStats.firstChild) ui.summaryStats.removeChild(ui.summaryStats.firstChild);
  var medP = summary.medianPitch == null ? "—" : summary.medianPitch.toFixed(0) + " Hz";
  var medD = summary.medianDispersion == null ? "—" : L.roundStep(summary.medianDispersion, 10) + " Hz";
  // Pitch target-band % when a band was targeted; a band-less take keeps the
  // medians only. Live resonance is never scored against the profile's
  // resonance band; only an enabled resonance exercise scores it, against
  // that exercise's own band.
  var stats = [["median pitch", medP], ["formant disp.", medD]];
  if (summary.percentInTarget != null) {
    stats.push([bandLabel, Math.round(summary.percentInTarget) + "%"]);
  }
  if (state.lastSummary.exerciseAdherence != null) {
    stats.push(["exercise adherence", state.lastSummary.exerciseAdherence + "%"]);
  }
  stats.push(["voiced time", clock(state.voicedS)]);
  stats.forEach(function (pair) {
      ui.summaryStats.appendChild(el("div", { children: [
        el("div", { class: "mono text-2xl font-600", text: pair[1] }),
        el("div", { class: "kicker justify-center mt-1.5", text: pair[0] }),
      ] }));
    });
  // Delta vs the user's recent average for this exercise (loaded practice
  // records) — supportive framing. Three honest branches: a real comparison,
  // a records-fetch failure (must NOT claim "your first" to someone with
  // months of history), and a genuinely empty log.
  var recentAvg = L.recentPercentAverage(state.practiceRecords, state.lastSummary.exerciseTitle);
  var delta = L.percentDelta(summary.percentInTarget, recentAvg);
  // Five honest branches: a real comparison; a band-less take because the
  // TARGET LOAD FAILED (never claim "you target no band" behind a fetch
  // error); a band-less take because the profile targets none; a
  // records-fetch failure (must NOT claim "your first" to someone with
  // history); a genuinely empty log.
  ui.recapDelta.textContent = delta
    ? recapDeltaText(delta)
    : (takeExercise && takeExercise.scoring_enabled === false
      ? "This exercise is not scored — the medians above stand on their own."
      : summary.percentInTarget == null
      ? (takeLoadFailed()
        ? "Your pitch target couldn't be loaded, so this take wasn't scored against a band — the medians still stand."
        : "No pitch band is targeted, so there's no target-band score — the medians tell the story.")
      : state.practiceRecordsFailed
        ? "Couldn't load your recent takes to compare — the numbers above stand on their own."
        : "This one's your first for this exercise — future takes will compare against it.");
  var quality = L.takeQuality({
    durationS: durationS,
    voicedS: state.voicedS,
    clippingFraction: state.audioS > 0 ? state.clippedS / state.audioS : 0,
  });
  ui.takeQualityNote.textContent = quality.reason || "";
  ui.takeQualityNote.style.display = quality.reason ? "" : "none";
  // A session with no voiced audio is nothing worth logging — show the recap
  // but hide Save so an empty/aborted take can't enter the practice log.
  // Discard, then the only way on, becomes the primary action. A poor take
  // that had voice makes Try again the primary action and keeps Save.
  var voicedTake = summary.sampleCount > 0;
  var retryFirst = voicedTake && quality.kind !== "fine";
  ui.saveBtn.style.display = voicedTake ? "" : "none";
  ui.tryAgainBtn.style.display = retryFirst ? "" : "none";
  ui.saveBtn.classList.toggle("btn-amber", !retryFirst);
  ui.saveBtn.classList.toggle("btn-ghost", retryFirst);
  ui.discardBtn.classList.toggle("btn-amber", !voicedTake);
  ui.discardBtn.classList.toggle("btn-ghost", voicedTake);
  ui.saveBtn.disabled = false;
  ui.discardBtn.disabled = false;
  ui.tryAgainBtn.disabled = false;
  // The "moves you to the next stage" hint only applies inside a guided ladder.
  ui.saveHint.style.display = stageKind && summary.sampleCount > 0 ? "" : "none";
  ui.saveError.style.display = "none";
  registry.forEach(module => {
    const nodes = module.recapNodes?.(recap, state.take);
    slots.recapHeadline.append(...(nodes?.headline || []));
    slots.recapNumbers.append(...(nodes?.numbers || []));
    slots.recapAfterNumbers.append(...(nodes?.afterNumbers || []));
  });
  showRecap();
}

// Supportive one-liner for the target-band delta vs the recent average. Never
// punitive: a dip reads as "a little under", not a failure.
function recapDeltaText(delta: NonNullable<ReturnType<typeof L.percentDelta>>) {
  var avg = Math.round(delta.average);
  var mag = Math.abs(Math.round(delta.delta));
  if (delta.direction === "up") return "Up " + mag + " points from your recent " + avg + "% average.";
  if (delta.direction === "down") return "A little under your recent " + avg + "% average — some days sit lower, that's normal.";
  return "Right around your recent " + avg + "% average.";
}

// Delete a held take's WAV/job. On failure the job lingers until the
// server watchdog reaps it — log loudly, never block the next take.
function deleteHeldJob(jobId: string) {
  application.deleteSession(jobId).catch(function (err) {
    console.error("Practice discard failed to delete the held take", err);
  });
}

// Discard keeps the active rung: the user discards a take to do it again.
function discardSummary() {
  registry.forEach(module => module.onDiscard?.(state.take, state));
  var held = state.lastSummary && state.lastSummary.heldJobId;
  state.lastSummary = null;
  if (held) deleteHeldJob(held);
  clearSessionPanel(); // a discarded take's numbers must not linger as "this session"
  showGauges();
}

function retryTake() {
  discardSummary();
  start();
}

// Saved-analysis watcher lifecycle. Only one take's analysis is followed at
// a time (this surface shows a single saved-take note), so a new Save closes
// the prior take's SSE follow and bumps a generation token that neuters any
// callback — or in-flight probe — a superseded watcher has already scheduled.
// Without this, take A's watcher/probe could resolve late and overwrite take
// B's note. Mirrors home.ts's practiceWatchers map.
var savedAnalysisWatcher: Subscription | null = null;
var savedAnalysisToken = 0;
// True from a linked Save until its analysis reaches a terminal state.
var savedAnalysisRunning = false;
// In the browser build one acoustic worker serves both analysis and live
// capture, and a live take is granted the worker only when the running
// analysis finishes; the native server runs the two independently. Null
// until the first linked Save reads the application's capabilities.
var liveWaitsForAnalysis: boolean | null = null;

// A take started while a saved take is being analyzed waits for the worker;
// say so in the startup status instead of leaving "Requesting microphone…"
// on screen for the length of the analysis.
function startupStatus(msg: string) {
  return savedAnalysisRunning && liveWaitsForAnalysis
    ? msg + " The take will start when the running analysis finishes."
    : msg;
}

// Ceiling for the post-exhaustion probe so a hung GET /jobs/{id} can't pin
// the note on "checking…" indefinitely (home.ts's probe has no analogue —
// its rows just stay unresolved; this note is user-facing, so it must land).
var SAVED_ANALYSIS_PROBE_TIMEOUT_MS = 10000;

// After a linked Save, follow the analysis to its terminal state — no
// surface shows errored jobs, so without this a failed analysis would be
// presented as eternally "running". Same shared watcher Home uses for
// uploads (parse-guarded frames, capped reconnects).
function watchSavedAnalysis(jobId: string) {
  // Supersede the prior take: stop its SSE follow and claim a fresh
  // generation. Any callback the old watcher/probe already queued sees a
  // stale token and no-ops instead of clobbering this take's note.
  if (savedAnalysisWatcher) savedAnalysisWatcher.close();
  savedAnalysisWatcher = null;
  savedAnalysisToken += 1;
  var token = savedAnalysisToken;
  savedAnalysisRunning = true;
  if (liveWaitsForAnalysis === null) {
    application.getCapabilities().then(caps => {
      liveWaitsForAnalysis = caps.environment === "browser";
    }, (error: unknown) => {
      console.warn("Practice could not read the application capabilities", error);
    });
  }
  function current() {
    return token === savedAnalysisToken;
  }
  // The terminal notes (ready, failed, needs refresh, gone) end the follow.
  // A progress event read before the terminal state but delivered after it
  // (the browser build publishes each store change without ordering) must
  // not replace the terminal note.
  var settled = false;
  function settle() {
    if (!current()) return false;
    settled = true;
    savedAnalysisRunning = false;
    return true;
  }
  function showProgress(progress: Contracts['JobProgress']) {
    if (!current() || settled) return;
    ui.savedNoteText.textContent = "Saved. " + jobProgressText(progress) + " ";
  }
  function refreshSavedAnalysisLists() {
    // The take is now a done session: tell the surfaces that list it.
    // Without this ping Home kept the practice card unlinked ("no Open
    // in Studio") until the next hard navigation. Refresh each surface
    // independently and swallow-and-log failures: one surface throwing must
    // not skip the other, and neither may bubble into the probe chain and
    // revert the just-set terminal note (it would be relabeled "probe failed").
    try {
      if (home && home.reload) {
        home.reload();
      }
    } catch (err) {
      console.warn("Practice saved-analysis Home refresh failed", err);
    }
    try {
      if (studioLibrary) studioLibrary.refresh();
    } catch (err) {
      console.warn("Practice saved-analysis Studio refresh failed", err);
    }
  }
  function showReady() {
    if (!settle()) return;
    ui.savedNoteText.textContent = "Saved — the full analysis is ready. ";
    refreshSavedAnalysisLists();
  }
  function showFailed() {
    if (!settle()) return;
    ui.savedNoteText.textContent = "Saved the summary — the full analysis failed. ";
  }
  function showNeedsRefresh() {
    if (!settle()) return;
    ui.savedNoteText.textContent =
      "Saved — refresh Home or Studio to check the full analysis status. ";
  }
  function showGone() {
    if (!settle()) return;
    ui.savedNoteText.textContent =
      "Saved the summary — the full analysis is no longer available. ";
  }
  function probeAfterExhaustion() {
    if (!current()) return;
    ui.savedNoteText.textContent = "Saved — checking the full analysis status. ";
    // Time-bound the probe: a hung request must resolve to a terminal note
    // rather than leaving "checking…" on screen forever. AbortError lands in
    // the catch below, which degrades to the refresh hint.
    let timer: ReturnType<typeof setTimeout>;
    const timeout = new Promise<never>((_resolve, reject) => {
      timer = setTimeout(() => reject(new Error("Saved analysis probe timed out")), SAVED_ANALYSIS_PROBE_TIMEOUT_MS);
    });
    Promise.race([application.getJob(jobId), timeout])
      .then(job => {
        if (job.status === "done") showReady();
        else if (job.status === "error") showFailed();
        else showNeedsRefresh();
      })
      .catch((error: unknown) => {
        if (!current()) return;
        if (error instanceof ApplicationError && error.status === 404) { showGone(); return; }
        console.warn("Practice saved-analysis probe failed", error);
        showNeedsRefresh();
      })
      .finally(() => clearTimeout(timer));
  }

  try {
    savedAnalysisWatcher = jobEvents.watchJob(jobId, {
      onProgress: showProgress,
      onDone: showReady,
      onError: function (info) {
        if (info.transient) return;
        if (info.exhausted) {
          probeAfterExhaustion();
          return;
        }
        // Terminal server error frame: keep the diagnostic (job-events carries
        // the server's message/payload) rather than dropping it behind the
        // generic note — otherwise a failure's cause is unrecoverable.
        console.warn("Practice saved-analysis failed", info.message, info.payload);
        showFailed();
      },
    });
  } catch (error) {
    console.warn("Practice saved-analysis watcher could not attach", error);
    showNeedsRefresh();
  }

}

function saveSummary() {
  if (!state.lastSummary) return;
  var s = state.lastSummary;
  // The recap holds ONE decision: while the save is in flight, every button
  // locks. Discard used to stay clickable, and a click mid-save deleted the
  // held job out from under the analysis the save had just submitted.
  ui.saveBtn.disabled = true; // one record per session — no double-submit
  ui.discardBtn.disabled = true;
  ui.tryAgainBtn.disabled = true;
  ui.saveError.style.display = "none";
  // Save = run the full analysis on the held take (same pipeline as an
  // upload), then write the summary record linking to it. The submit
  // resolves three ways: linked (submitted now, or a retried Save finds it
  // already queued/analyzing/done), expired (the held take is gone — the
  // watchdog deletes abandoned holds — degrade to a summary-only record
  // and say so), or a retryable failure (throw; the recap stays).
  const ALREADY_SUBMITTED = ["queued", "transcribing", "analyzing", "done"];
  const submitAnalysis = !s.heldJobId
    ? Promise.resolve({ linked: false, expired: false })
    : application.submitHeldJob(s.heldJobId).then(() => ({ linked: true, expired: false }))
      .catch((error: unknown) => {
        if (error instanceof ApplicationError) {
          if (error.status === 404) return { linked: false, expired: true };
          if (error.status === 409) {
            const status = error.details?.status;
            return typeof status === "string" && ALREADY_SUBMITTED.includes(status)
              ? { linked: true, expired: false }
              : { linked: false, expired: true };
          }
        }
        throw error;
      });
  let outcome: {linked: boolean; expired: boolean};
  submitAnalysis.then(function (resolved) {
    outcome = resolved;
    // The band snapshotted when the take FINISHED (null when none was
    // targeted) — not whatever Settings says by Save time — and its target-band
    // score, which is null exactly when there is no band (the server accepts
    // and stores the absence rather than a fabricated 0%).
    const band = s.targetLow != null && s.targetHigh != null && s.summary.percentInTarget != null
      ? {target_low: s.targetLow, target_high: s.targetHigh, percent_in_target: s.summary.percentInTarget}
      : {target_low: null, target_high: null, percent_in_target: null};
    return application.createPracticeRecord({
        ...registry.savePayload(state.take, s),
        // Stable per recap: a retried Save re-sends this id so the server
        // no-ops the duplicate instead of writing a second row (#341).
        record_id: s.recordId,
        duration_seconds: s.duration,
        ...band,
        exercise: s.exerciseTitle,
        exercise_id: s.exerciseId,
        exercise_adherence: s.exerciseAdherence,
        median_pitch_hz: s.summary.medianPitch,
        median_dispersion_hz: s.summary.medianDispersion,
        // Guided-session metadata (stage_kind/plan_id null in free practice;
        // feedback_mode always set — see finishSession's snapshot). The
        // self-rating is read now — the user set it in the recap before Save.
        self_rating: state.selfRating,
        feedback_mode: s.feedbackMode,
        stage_kind: s.stageKind,
        plan_id: s.planId,
        // Never link a session that will not exist — a dangling id renders
        // as "no session" on Home, which would bury the expiry silently.
        session_id: outcome.linked ? s.heldJobId : null,
    } as Contracts["PracticeRecordCreate"]);
  }).then(function (saved) {
    registry.forEach(module => module.onSaved?.(saved, state));
    var retentionNote = saved.retention_dropped_count ? " Retention limit: " + saved.retention_dropped_count + " oldest practice record(s) removed." : "";
    setStatus("Saved to your practice log." + retentionNote);
    // Hand the bay back to the gauges, ready for the next take, with a
    // quiet confirmation under the transport that says where the save went.
    ui.savedNoteText.textContent = outcome.linked
      ? "Saved. " + jobProgressText({ phase: "queued" }) + " "
      : (outcome.expired
        ? "Saved the summary — the take's audio had expired, so no full analysis. "
        : "Saved to your practice log. ");
    ui.retentionNote.textContent = retentionNote;
    if (outcome.linked && s.heldJobId) watchSavedAnalysis(s.heldJobId);
    state.lastSummary = null;
    clearSessionPanel(); // the take lives in the log/saved note now, not the panel
    showGauges();
    advanceStage(); // move the ladder to the next rung after a saved take
    loadPracticeRecords(); // keep the recap delta fresh for the next take
    ui.savedNote.style.display = "";
  }).catch(function (err: unknown) {
    console.error("Practice save failed", err);
    // A failed save re-opens the whole decision — retry the save or discard.
    ui.saveBtn.disabled = false;
    ui.discardBtn.disabled = false;
    ui.tryAgainBtn.disabled = false;
    // An auth refusal (401/403) is fixable — point at the key field instead
    // of blaming the session content. Other 4xx will fail identically
    // forever — don't tell the user to retry a request the server refused.
    // An error that never reached a server (the browser build's own store)
    // carries its own advice, such as reloading or freeing space.
    var status = err instanceof ApplicationError ? err.status : undefined;
    var serverFailure = status != null || (err instanceof ApplicationError && err.code === "NETWORK_ERROR");
    ui.saveError.textContent = authErrorMessage(status)
      || (status != null && status >= 400 && status < 500
        ? "The server refused this session (HTTP " + status + ") — it can't be saved as-is."
        : serverFailure
          ? "Couldn't save — check the server and try again."
          : "Couldn't save — " + errorMessage(err));
    ui.saveError.style.display = "";
  });
}

// ── target bands from the effective profile (the loop) ─────────────────────
function loadTarget() {
  return application.getTargets().then(function (data) {
    state.targetLoadFailed = false;
    state.targetLoaded = true;
    var t = data && data.targets && data.targets.pitch;
    if (t && t.low != null && t.high != null) {
      state.target = { low: t.low, high: t.high, direction: data.target_directions && data.target_directions.pitch };
    } else {
      // A tracking-only profile targets no pitch band: say so, the same way
      // resonance does, AND clear the band itself so no arc, verdict, tally,
      // or saved record can score against a band the user never set. (Also
      // the profile-switch path: a band loaded last visit must not survive a
      // switch to tracking-only.)
      state.target = null;
    }
    var rt = data && data.targets ? data.targets.resonance : null;
    state.resonanceTarget = rt && rt.low != null && rt.high != null
      ? { low: rt.low, high: rt.high }
      : null;
    // The aside and arcs render through the take-scoped view: mid-take
    // this refresh updates the PROFILE state above but the display keeps
    // narrating the frozen pair the samples are scored against.
    renderTargetAside();
    updateBands();
    renderTargetSketch();
  }).catch(function (err) {
    // Every verdict on this surface — gauge pills, trace colour, the saved
    // record's % in the target band — is computed against these bands, so a failed
    // refresh must keep the last good bands (not silently null resonance)
    // and say so where the user can see it. The flag lets the recap tell
    // "your target couldn't load" apart from "you target no band" — with no
    // band at all there are NO defaults: the take simply runs unscored.
    state.targetLoadFailed = true;
    console.warn("Practice target load failed; keeping the current band.", err);
    renderTargetAside();
    setStatus(state.target
      ? "Couldn't refresh your target band — scoring against the last loaded band."
      : "Couldn't load your target band — this take won't score pitch against a band.");
  });
}

// Numbers each exercise-list request so a reload drops the reply of the one it replaced.
var exercisesRequest = 0;
// The newest request, which a replaced request's promise waits on.
var exercisesLatest: Promise<void> = Promise.resolve();
// The newest request is in flight and rebuilds the plan.
var fullReloadInFlight = false;

// `reload` refetches a list already loaded or in flight: the plan and cues
// follow the goal profile, so a goal chosen in-page or in Settings needs the new list.
// `keepPlan` refreshes the items only (a new pitch anchor) and keeps today's ladder;
// while a reload that rebuilds the plan is in flight, it rebuilds the plan too,
// since it replaces that reload. The promise resolves once the newest list is in place.
function loadExercises(reload?: boolean, keepPlan?: boolean): Promise<void> {
  // A success fills the select until a reload replaces it; a failure clears the in-flight
  // guard so the next visit retries — a single bad response must not lock
  // the surface into free-practice-only for the rest of the page's life.
  if (!reload && (state.exercisesLoaded || state.exercisesLoading)) return exercisesLatest;
  state.exercisesLoading = true;
  var request = ++exercisesRequest;
  if (fullReloadInFlight) keepPlan = false;
  fullReloadInFlight = !keepPlan;
  // With saved recordings on a device without the runtime, the list needs
  // the runtime download, so opening Practice asks first.
  exercisesLatest = application.getExercises(function () { return confirmPracticeDownload("practice"); }).then(function (data): Promise<void> | void {
    if (request !== exercisesRequest) return exercisesLatest;
    fullReloadInFlight = false;
    state.exercisesLoaded = true;
    state.exercisesById = {};
    while (ui.exerciseSelect.options.length > 1) ui.exerciseSelect.remove(1);
    (data && data.items ? data.items : []).forEach(function (ex) {
      state.exercisesById[ex.id] = ex;
      ui.exerciseSelect.appendChild(el("option", { text: ex.title, attrs: { value: ex.id } }));
    });
    registry.forEach(module => module.onLibraryLoaded?.(data, state));
    // A reload keeps the picked exercise when the new list has it, and shows its new cue.
    if (!state.exercisesById[state.exercise]) state.exercise = "";
    ui.exerciseSelect.value = state.exercise;
    updateExerciseInfo();
    if (keepPlan && state.sessionMachine) return;
    // Build the guided ladder from the server plan (tolerant: a missing or
    // empty plan leaves the rail collapsed and free practice as-is). A plan
    // that was PRESENT but normalized away is a server regression — say so,
    // or a garbage payload is indistinguishable from the feature not existing.
    var plan = SP ? SP.normalizePlan(data && data.session_plan) : null;
    if (plan) {
      state.plan = plan;
      state.sessionMachine = SP.createSessionMachine(plan);
      applyActiveStage();
    } else if (data && data.session_plan) {
      console.warn("Practice session_plan payload was malformed; guided ladder hidden.");
    }
  }).catch(function (err): Promise<void> | void {
    if (request !== exercisesRequest) return exercisesLatest;
    fullReloadInFlight = false;
    state.exercisesLoaded = false;
    state.exercisesLoading = false;
    console.warn("Practice exercise list failed; free practice only until it loads.", err);
  });
  return exercisesLatest;
}

// A goal changed in Settings needs the new list, but swapping it under a take
// in progress would move the active stage away from the exercise being
// practiced, so the reload waits for resetTransport.
function reloadExercisesAfterTake(keepPlan?: boolean) {
  if (state.running || state.starting || state.finishing) {
    // A pending full reload (a goal change) outranks an items-only one.
    state.exercisesKeepPlan = (state.exercisesStale ? state.exercisesKeepPlan : true) && !!keepPlan;
    state.exercisesStale = true;
    return;
  }
  return loadExercises(true, keepPlan);
}

// Load recent practice records so the recap can show a "vs your recent
// average" delta. Best-effort — a failure never blocks the surface — but
// tracked: the recap must render "couldn't load", not the factually wrong
// "your first take", to a user with history behind a failed fetch.
function loadPracticeRecords() {
  return application.listPracticeRecords().then(function (data) {
    state.practiceRecords = (data && data.items) || [];
    state.practiceRecordsFailed = false;
    registry.forEach(module => module.onRecordsLoaded?.(state.practiceRecords, state));
  }).catch(function (err) {
    state.practiceRecordsFailed = true;
    console.warn("Practice records load failed; the recap says so instead of a delta.", err);
  });
}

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
  P.load().then(prefs => registry.forEach(module => module.onActivate?.(prefs, state)), error => {
    console.warn("Practice module activation skipped: preferences could not load.", error);
  });
  // The runtime may have been installed in Settings since the last visit; check again.
  targetSketch.waitingKey = null;
  loadSynthesisCapability();
  if (state.ready) {
    // Revisit: targets are cached, so reveal immediately, then refresh each
    // visit in case a band was edited in Settings.
    showLoader(false);
    updateBands();
    loadTarget();
    loadExercises();
    loadProfileName();
    loadPracticeRecords();
    updateProvenance();
    return;
  }
  // First visit: hold the loader until prefs (which gauges to show, applied by
  // the prefs subscriber), the target band, and the profile name resolve, then
  // reveal the fully-populated cockpit once. allSettled (not all) reveals even
  // if a fetch fails; the safety timer guards against a hung request.
  showLoader(true);
  loadExercises(); // non-blocking: fills the (closed) exercise select in place
  loadPracticeRecords(); // non-blocking: seeds the recap's "vs recent" delta
  var revealed = false;
  function reveal() {
    if (revealed) return;
    revealed = true;
    updateBands(); // draw the real band arc on the prefs-resolved gauges
    updateProvenance();
    state.ready = true;
    if (isActive()) showLoader(false);
  }
  var prefs = P.load();
  Promise.allSettled([prefs, loadTarget(), loadProfileName()]).then(reveal);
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
      stop();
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
    updateProvenance(); // override edits change the band's provenance line
    // Follow the saved feedback mode (this surface's control, boot, or another tab).
    state.feedbackMode = savedFeedbackMode(prefs);
    applyFeedbackMode();
    // Follow the resonance display unit (Settings display pref) live: reshape
    // the built gauge/aside readouts without a rebuild when it flips.
    var unit = resonanceUnit();
    if (unit !== state.resonanceUnit) {
      state.resonanceUnit = unit;
      if (ui.gaugesRow) applyResonanceUnit();
    }
    var fields = L.gaugeFields(prefs && prefs.layout ? prefs.layout.practice : null);
    if (fields.join(",") === state.gaugeFields.join(",")) {
      syncGaugePicker();
      return;
    }
    state.gaugeFields = fields;
    rebuildGauges();
  });
}
if (isActive()) activate();

export const practice = { activate: activate };

export const practiceTestHooks = {
  registry,
  reloadExercisesAfterTake,
  loadExercises,
  syncTransport,
  finishSession: finishSession,
  handlePacket: handlePacket,
  renderLive: renderLive,
  applyFeedbackMode: applyFeedbackMode,
  watchSavedAnalysis: watchSavedAnalysis,
  renderTargetAside: renderTargetAside,
  freezeTake: freezeTake,
  state: state,
  ui: ui,
};
