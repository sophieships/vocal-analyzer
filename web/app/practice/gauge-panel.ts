/*
 * The live gauges' panel: the gauges the ring block shows, rebuilt into their row, and the picker
 * that chooses them.
 */
import { prefs as P, type Preferences } from '../prefs';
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
