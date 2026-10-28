/*
 * The live gauges' panel (PRACTICE.md, Idle and Running): the exercise picker and the target line
 * above the gauges the ring block shows, the Glance caption and its peek, the honesty line for the
 * reference ranges, the Blind card, the cue card, and the Feedback, Metric and Mic controls under
 * them.
 */
import { prefs as P, type Preferences } from '../prefs';
import { el, svgEl } from '../shared/dom-helpers';
import { glancePeek } from './glance-peek';
import { pitchRamp } from './goal-bands';
import { choiceChip } from './practice-controls';
import { LISTEN_FOR } from './session-ladder';
import { targetLine } from './target-line';
import { CONTOUR_H, CONTOUR_W } from './exercise-contour';
import { GAUGE_CHOICES, practiceLayoutBlocks } from './layout-choices';
import { makeGauge } from './live-gauges';
import type { PracticeSurface } from './surface';
import type { PracticeState, PracticeUI } from './types';

export function rebuildGauges(surface: PracticeSurface) {
  const { state, ui, gaugeDefs } = surface;
  if (!ui.gaugesRow) return;
  state.gauges = state.gaugeFields
    .filter(function (f) { return gaugeDefs[f]; })
    .map(function (f) { return makeGauge(gaugeDefs[f], state); });
  while (ui.gaugesRow.firstChild) ui.gaugesRow.removeChild(ui.gaugesRow.firstChild);
  ui.gaugesRow.toggleAttribute("data-both", state.gauges.length > 1);
  // The target line states the pitch band; resonance has no band, so it shows with a pitch gauge.
  ui.targetLine.root.hidden = state.gaugeFields.indexOf("f0") < 0;
  state.gauges.forEach(function (g) {
    ui.gaugesRow.appendChild(g.root);
    g.updateBand();
    g.renderIdle(state.running ? "Ready when you are" : "Ready");
  });
  renderReferenceNote(state, ui);
  syncGaugePicker(state, ui);
}

// The honesty line shows wherever the reference ranges draw: under the pitch gauge on Idle while
// Practice's gender coding is on (DESIGN-VOICE.md, PRACTICE.md decision 4).
export function renderReferenceNote(state: PracticeState, ui: PracticeUI) {
  if (ui.referenceNote) ui.referenceNote.hidden = state.gaugeFields.indexOf("f0") < 0 || !pitchRamp(state);
}

// The Metric chip names the saved gauge choice.
export function syncGaugePicker(state: PracticeState, ui: PracticeUI) {
  var choice = GAUGE_CHOICES.find(function (c) { return c.fields.join(",") === state.gaugeFields.join(","); });
  if (choice && ui.metricChip) ui.metricChip.set(choice.key);
}

// Persist the gauge choice as the ring block's fields in the practice
// layout (catalog-validated server side). Optimistic: the prefs store
// notifies subscribers immediately and reverts on failure.
function setGauges(surface: PracticeSurface, fields: string[]) {
  const { state } = surface;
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
      rebuildGauges(surface);
    }
    P.patch({ layout: { practice: blocks } }, optimistic).catch(function (err) {
      console.warn("Practice gauge choice failed to save", err);
      surface.setStatus("Couldn't save the gauge choice.");
    });
    return; // the subscription applies (and on failure reverts) the change
  }
  state.gaugeFields = fields.slice();
  rebuildGauges(surface);
}

export function buildGaugePanel(surface: PracticeSurface) {
  const { ui } = surface;
  ui.gaugesRow = el("div", { class: "va-practice__gauges" });
  ui.targetLine = targetLine();
  // Feedback fading: Guide shows the gauges, Glance dims them, Blind hides them for an ear-first
  // take. Persisted as surface_display.practice.feedback_mode.
  ui.feedbackControl = surface.fading.feedbackControl();
  // The gauge choice is persisted as the ring block's fields in preferences.layout.practice.
  ui.metricChip = choiceChip({ title: "Live gauges", options: GAUGE_CHOICES.map(choice => ({ value: choice.key, label: choice.label })),
    value: "pitch", kind: key => key === "both" ? "neutral" : key as "pitch" | "resonance",
    onChange: key => setGauges(surface, GAUGE_CHOICES.find(choice => choice.key === key)!.fields) });
  ui.gaugeControls = el("div", { class: "va-practice__controls", children: [
    el("div", { class: "va-practice__feedback", children: [el("span", { class: "va-practice__feedback-label", text: "Feedback" }), ui.feedbackControl] }),
    el("div", { class: "va-practice__inputs", children: [ui.metricChip.root, surface.microphone.picker] }),
  ] });
  // Live exercise-contour strip: the target contour (neutral) with the observed trace on the
  // same exercise-time axis, and the running on-contour percentage. Shown only for an exercise
  // that has a contour; driven by packet.exercise.
  ui.contourLabel = el("span", { class: "text-fog2 text-[.62rem] font-700 uppercase tracking-wider", text: "" });
  ui.contourPct = el("span", { class: "mono text-sm font-700", style: "color:var(--chalk)", text: "—" });
  ui.contourTarget = svgEl("path", { fill: "none", stroke: "var(--fog-2)", "stroke-width": "6", "stroke-linecap": "round", "stroke-linejoin": "round", d: "" });
  ui.contourTrace = svgEl("path", { fill: "none", stroke: "var(--amber-ink)", "stroke-width": "2", "stroke-linecap": "round", "stroke-linejoin": "round", d: "" });
  ui.contourDot = svgEl("circle", { r: "4", fill: "var(--amber-ink)", cx: "0", cy: "0", visibility: "hidden" });
  var contourSvg = svgEl("svg", { viewBox: "0 0 " + CONTOUR_W + " " + CONTOUR_H, class: "w-full", preserveAspectRatio: "none", style: "height:64px" });
  contourSvg.append(ui.contourTarget, ui.contourTrace, ui.contourDot);
  ui.contourStrip = el("div", { class: "contour-strip rule pt-4 mt-4 w-full", attrs: { "data-block": "exercise_contour" }, style: "display:none", children: [
    el("div", { class: "flex items-center justify-between mb-2", children: [ui.contourLabel, ui.contourPct] }),
    contourSvg,
  ] });
  // The gauges live inside a zone CSS can dim (Glance) or hide (Blind); the tallies keep
  // running in every mode.
  ui.glanceCaption = el("p", { class: "va-practice__glance", text: "Trust your ear. The gauge is here when you want it." });
  const peek = glancePeek(ui.main);
  ui.peekButton = peek.button;
  ui.gaugeZone = el("div", { class: "gauge-zone w-full", children: [ui.glanceCaption, ui.gaugesRow, ui.peekButton, ui.contourStrip] });
  peek.hold(ui.gaugeZone);
  ui.referenceNote = el("p", { class: "va-practice__references", text: "Reference ranges — an overlay you turned on, not a verdict.", attrs: { hidden: "" } });
  // Blind gives the ear something to attend to in place of the gauge (PRACTICE.md decision 13).
  ui.listenForLabel = el("p", { class: "va-blind__label", text: "Listen for" });
  ui.listenFor = el("p", { class: "va-blind__focus", text: LISTEN_FOR });
  ui.blindCard = el("div", { class: "va-blind", children: [
    el("p", { class: "va-blind__title", text: "Just you and your ear." }),
    el("p", { class: "va-blind__lead", text: "Listen the way a friend would hear you. Easy and unhurried is enough." }),
    el("div", { class: "va-blind__card", children: [ui.listenForLabel, ui.listenFor] }),
  ] });
  // External-focus cue card: the exercise's coaching cue, in outward-facing language. Hidden for
  // free practice (no cue) and in Blind, where the Blind card carries the cue.
  ui.cueText = el("p", { class: "text-sm leading-relaxed", style: "color:var(--chalk)", text: "" });
  ui.cueCard = el("div", { class: "cue-card rounded-xl px-5 py-4 w-full", attrs: { "data-block": "cue" }, style: "display:none;border:1px solid var(--line);background:color-mix(in srgb, var(--amber-fill) 4%, transparent)", children: [
    el("p", { class: "text-fog2 text-[.62rem] font-700 uppercase tracking-wider mb-1.5", text: "Focus" }),
    ui.cueText,
  ] });
  // The stage's panel holds the live gauges while idle or running; the recap takes its place
  // once a take ends, so the whole decision reads in the space the gauges held.
  ui.gaugePanel = el("div", { class: "va-practice__panel", children: [
    ui.targetLine.root, ui.gaugeZone, ui.referenceNote, ui.blindCard, ui.gaugeControls, ui.cueCard,
  ] });
}
