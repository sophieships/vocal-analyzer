/*
 * The live gauges' panel: the gauges the ring block shows, rebuilt into their row, and the picker
 * that chooses them.
 */
import { prefs as P, type Preferences } from '../prefs';
import { el, svgEl } from '../shared/dom-helpers';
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
  ui.gaugesRow.className = "w-full grid gap-8 justify-items-center "
    + (state.gauges.length > 1 ? "grid-cols-1 sm:grid-cols-2" : "grid-cols-1");
  state.gauges.forEach(function (g) {
    ui.gaugesRow.appendChild(g.root);
    g.updateBand();
    g.renderIdle(state.running ? "Listening" : "Ready");
  });
  syncGaugePicker(state, ui);
}

export function syncGaugePicker(state: PracticeState, ui: PracticeUI) {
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
export function setGauges(surface: PracticeSurface, fields: string[]) {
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
  ui.gaugeButtons = {};
  ui.gaugePicker = el("div", { class: "seg", attrs: { role: "group", "aria-label": "Live gauges" } });
  GAUGE_CHOICES.forEach(function (choice) {
    var btn = el("button", { text: choice.label, attrs: { type: "button", "aria-pressed": "false" },
      on: { click: function () { setGauges(surface, choice.fields); } } });
    ui.gaugeButtons[choice.key] = btn;
    ui.gaugePicker.appendChild(btn);
  });
  ui.gaugesRow = el("div", { class: "w-full grid grid-cols-1 gap-8 justify-items-center" });
  // Self-controlled feedback fading (prototype's Feedback segmented control):
  // Guide shows the gauges, Glance dims them (hover-to-peek, CSS), Blind hides
  // them for an ear-first take. Persisted as surface_display.practice.
  ui.feedbackControl = surface.fading.feedbackControl();
  // Live exercise-contour strip (prototype's glide-contour + on-contour %):
  // the target contour (neutral fog) with the live observed trace (amber) plotted on
  // the same exercise-time axis, plus the running on-contour percentage. Shown
  // only for a drill/phrase exercise that has a contour; driven by
  // packet.exercise (already streamed, previously ignored here).
  ui.contourLabel = el("span", { class: "text-fog2 text-[.62rem] font-700 uppercase tracking-wider", text: "" });
  ui.contourPct = el("span", { class: "mono text-sm font-700", style: "color:var(--chalk)", text: "—" });
  ui.contourTarget = svgEl("path", { fill: "none", stroke: "var(--fog-2)", "stroke-width": "6", "stroke-linecap": "round", "stroke-linejoin": "round", d: "" });
  ui.contourTrace = svgEl("path", { fill: "none", stroke: "var(--amber-ink)", "stroke-width": "2", "stroke-linecap": "round", "stroke-linejoin": "round", d: "" });
  ui.contourDot = svgEl("circle", { r: "4", fill: "var(--amber-ink)", cx: "0", cy: "0", visibility: "hidden" });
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
}
