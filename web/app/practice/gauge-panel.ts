/*
 * The live gauges' panel (PRACTICE.md, Idle and Running): the gauges the ring block shows, the
 * Glance caption and its peek, the Blind card and the cue card. The gauge choice is Take settings'
 * Show (take-settings.ts).
 */
import { prefs as P, type Preferences } from '../prefs';
import { el, svgEl } from '../shared/dom-helpers';
import { glancePeek } from './glance-peek';
import { contrastPrompt } from './contrast';
import { CONTOUR_H, CONTOUR_W } from './exercise-contour';
import { GAUGE_CHOICES, practiceLayoutBlocks } from './layout-choices';
import { renderBandLine } from './goal-bands';
import { makeGauge } from './live-gauges';
import type { PracticeSurface } from './surface';
import { buildTakeSettings, syncTakeSettings } from './take-settings';
import type { PracticeState, PracticeUI } from './types';
import { takeLive } from './take-machine';

export const LISTEN_FOR = 'Where the sound sits, and whether it feels easy';

export function rebuildGauges(surface: PracticeSurface) {
  const { state, ui, gaugeDefs } = surface;
  if (!ui.gaugesRow) return;
  // A guarded exercise owns the gauge without changing the saved free-practice layout.
  const fields = state.exercisesById[state.exercise]?.guardrail
    ? ['formant_dispersion']
    : state.gaugeFields;
  if (state.gauges.map((g) => g.def.key).join() === fields.join()) {
    syncGaugePicker(state, ui);
    syncTakeSettings(surface);
    return;
  }
  state.gauges = fields
    .filter(function (f) {
      return gaugeDefs[f];
    })
    .map(function (f) {
      return makeGauge(gaugeDefs[f], state);
    });
  while (ui.gaugesRow.firstChild) ui.gaugesRow.removeChild(ui.gaugesRow.firstChild);
  ui.gaugesRow.toggleAttribute('data-both', state.gauges.length > 1);
  state.gauges.forEach(function (g) {
    ui.gaugesRow.appendChild(g.root);
    g.updateBand();
    g.renderIdle(takeLive(state));
  });
  renderBandLine(state);
  syncGaugePicker(state, ui);
  syncTakeSettings(surface);
}

// Take settings' Show choice presses the saved gauge choice.
export function syncGaugePicker(state: PracticeState, ui: PracticeUI) {
  const choice = GAUGE_CHOICES.find(function (c) {
    return c.fields.join(',') === state.gaugeFields.join(',');
  });
  if (!choice || !ui.gaugeChoice) return;
  GAUGE_CHOICES.forEach(function (c, i) {
    ui.gaugeChoice.children[i].setAttribute('aria-pressed', String(c === choice));
  });
}

// Persist the gauge choice as the ring block's fields in the practice
// layout (catalog-validated server side). Optimistic: the prefs store
// notifies subscribers immediately and reverts on failure.
function setGauges(surface: PracticeSurface, fields: string[]) {
  const { state } = surface;
  if (fields.join(',') === state.gaugeFields.join(',')) return;
  const prefs = P && P.get ? P.get() : null;
  let blocks = practiceLayoutBlocks(prefs);
  const hasRing = blocks.some(function (b) {
    return b.type === 'ring';
  });
  if (!hasRing) blocks.push({ id: 'ring', type: 'ring' });
  blocks = blocks.map(function (b) {
    return b.type === 'ring' ? { id: b.id, type: b.type, fields: fields.slice() } : b;
  });
  if (P && P.patch) {
    let optimistic: Preferences | null = null;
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
      console.warn('Practice gauge choice failed to save', err);
      surface.setStatus("Couldn't save the gauge choice.");
    });
    return; // the subscription applies (and on failure reverts) the change
  }
  state.gaugeFields = fields.slice();
  rebuildGauges(surface);
}

export function buildGaugePanel(surface: PracticeSurface) {
  const { ui } = surface;
  ui.gaugesRow = el('div', { class: 'va-practice__gauges' });
  // Feedback fading (Guide shows the gauges, Glance dims them, Blind hides them for an ear-first
  // take; persisted as surface_display.practice.feedback_mode) and the gauge choice (persisted as
  // the ring block's fields in preferences.layout.practice) are chosen in Take settings.
  buildTakeSettings(surface, (fields) => setGauges(surface, fields));
  // Live exercise-contour strip: the target contour (neutral) with the observed trace on the
  // same exercise-time axis, and the running on-contour percentage. Shown only for an exercise
  // that has a contour; driven by packet.exercise. The trace takes the exercise metric's hue.
  ui.contourLabel = el('span', { class: 'va-contour-strip__label', text: '' });
  ui.contourPct = el('span', { class: 'va-contour-strip__value', text: '—' });
  ui.contourTarget = svgEl('path', { class: 'va-contour-strip__target', fill: 'none', d: '' });
  ui.contourTrace = svgEl('path', { class: 'va-contour-strip__trace', d: '' });
  ui.contourDot = svgEl('circle', {
    class: 'va-contour-strip__dot',
    r: '4',
    cx: '0',
    cy: '0',
    visibility: 'hidden',
  });
  const contourSvg = svgEl('svg', {
    viewBox: '0 0 ' + CONTOUR_W + ' ' + CONTOUR_H,
    class: 'va-contour-strip__plot',
    preserveAspectRatio: 'none',
    'aria-hidden': 'true',
  });
  contourSvg.append(ui.contourTarget, ui.contourTrace, ui.contourDot);
  ui.contourStrip = el('div', {
    class: 'va-contour-strip',
    attrs: { 'data-block': 'exercise_contour', 'data-metric': 'pitch' },
    style: 'display:none',
    children: [
      el('div', { class: 'va-contour-strip__head', children: [ui.contourLabel, ui.contourPct] }),
      contourSvg,
    ],
  });
  // The gauges live inside a zone CSS can dim (Glance) or hide (Blind); the tallies keep
  // running in every mode.
  const peek = glancePeek(ui.main);
  ui.peekButton = peek.button;
  ui.contrast = contrastPrompt();
  ui.guardrail = el('p', {
    class: 'va-caption va-guardrail',
    attrs: { hidden: '' },
  });
  ui.gaugeZone = el('div', {
    class: 'gauge-zone',
    children: [
      el('div', { class: 'va-guardrail-space', children: [ui.guardrail] }),
      ui.gaugesRow,
      ui.peekButton,
      ui.contourStrip,
    ],
  });
  peek.hold(ui.gaugeZone);
  // Blind gives the ear something to attend to in place of the gauge (PRACTICE.md decision 13).
  ui.listenForLabel = el('p', { class: 'va-blind__label', text: 'Listen for' });
  ui.listenFor = el('p', { class: 'va-blind__focus', text: LISTEN_FOR });
  ui.blindCard = el('div', {
    class: 'va-blind',
    children: [
      el('p', { class: 'va-blind__title', text: 'Just you and your ear.' }),
      el('div', { class: 'va-blind__card', children: [ui.listenForLabel, ui.listenFor] }),
    ],
  });
  // External-focus cue card: the exercise's coaching cue, in outward-facing language. Hidden for
  // free practice (no cue) and in Blind, where the Blind card carries the cue.
  ui.cueText = el('p');
  ui.cueCard = el('div', {
    class: 'cue-card',
    attrs: { 'data-block': 'cue' },
    style: 'display:none',
    children: [el('p', { text: 'Focus' }), ui.cueText],
  });
  // The stage's panel holds the live gauges while idle or running; the recap takes its place
  // once a take ends, so the whole decision reads in the space the gauges held.
  ui.savedAnalysisSlot = el('div', { class: 'va-practice__saved-analysis' });
  // Said before a take, where someone about to push their voice can read it; hidden while a take runs.
  const safety = el('p', {
    class: 'va-caption va-practice__safety',
    text: 'The app cannot hear strain. Stop if your voice hurts.',
  });
  ui.gaugePanel = el('div', {
    class: 'va-practice__panel',
    children: [
      ui.contrast.root,
      ui.gaugeZone,
      ui.savedAnalysisSlot,
      ui.blindCard,
      ui.cueCard,
      safety,
    ],
  });
}
