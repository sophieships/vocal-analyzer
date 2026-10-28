/*
 * Practice's live gauges: each gauge definition drawn as the live gauge component, under its title
 * and an info tooltip, with a visually hidden polite live region that tells a screen reader what a
 * sighted person reads. The gauge's domain comes from the take's bands (updateBand), which stay
 * frozen while a take runs, so the scale holds still for the whole take.
 */
import { liveGauge } from '../components/live-gauge';
import * as L from '../practice-logic';
import { clock } from '../recordings-format';
import { el } from '../shared/dom-helpers';
import { infoIcon } from './icons';
import { registry } from './registry';
import { gaugeNumeralText, gaugeUnitLabel } from './resonance-unit';
import type { Gauge, GaugeDefinition, GaugeOptions, PracticeState } from './types';

/** Trace length in packets: 8 s at the 20 ms packet cadence. */
export const TRACE_LEN = 400;
/** The marker's place across the plot, in percent; the trace ends there. */
const NOW_X = 86;

/** A full window of trace slots, oldest first, so the newest sample always lands at the marker. */
function padded(samples: ReadonlyArray<number | null>) {
  const recent = samples.slice(-TRACE_LEN);
  return Array<number | null>(TRACE_LEN - recent.length).fill(null).concat(recent);
}

export function makeGauge(def: GaugeDefinition, state: PracticeState): Gauge {
  const numeral = (value: number | null | undefined) => gaugeNumeralText(def, value, state.resonanceUnit);
  const unit = () => gaugeUnitLabel(def, state.resonanceUnit);
  const view = liveGauge({ metric: def.key === 'f0' ? 'pitch' : 'resonance', numeral, unit });
  const g = { def, view, hz: view.value, pill: view.pill, format: { numeral, unit } } as Gauge;
  const tipId = 'gauge-tip-' + def.key;
  g.tip = el('span', { class: 'gauge-tip', attrs: { role: 'tooltip', id: tipId }, text: def.info });
  g.live = el('p', { class: 'sr-only', attrs: { 'aria-live': 'polite' } });
  g._lastReadout = '';
  g._lastReadoutMs = 0;
  g.root = el('div', { class: 'flex flex-col items-center w-full', children: [
    el('div', { class: 'gauge-info-wrap flex items-center gap-1.5 mb-4', children: [
      el('p', { class: 'kicker', text: def.title }),
      el('button', { class: 'gauge-info', children: [infoIcon()],
        attrs: { type: 'button', 'aria-label': 'About the ' + def.title + ' gauge', 'aria-describedby': tipId } }),
      g.tip,
    ] }),
    view.root,
    g.live,
  ] });

  g.updateBand = () => view.setScale(def.scale());
  g.renderIdle = label => view.idle(label);
  g.render = (o: GaugeOptions) => {
    if (o.phase === 'idle') return g.renderIdle(state.running ? 'Listening' : 'Ready');
    const value = o.numeral ?? null;
    const reading = def.reading(value);
    const contour = !!def.scale().contour;
    view.render({
      value, marker: o.marker ?? null, center: o.ghost ?? null,
      reading: o.label ? { ...reading, text: o.label } : reading,
      spread: o.band ? { low: o.band.lo, high: o.band.hi } : null,
      trace: L.tracePath(padded(def.trace()), view.domain().min, view.domain().max, NOW_X, 100),
      window: contour && state.startMs ? clock((Date.now() - state.startMs) / 1000) + ' captured' : 'last 8 s',
    });
  };
  registry.call('onGaugeBuilt', g, def, state);
  return g;
}

// Adapt a createFeedbackDisplay view (a per-frame "gesture" reducer) to the
// gauge render contract: the indicator tracks the live per-frame position
// (`raw`) while the numeral/state stay paced.
export function liveOpts(view: L.FeedbackView, centerView: L.RollingView): GaugeOptions {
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
export function rollingOpts(view: L.RollingView): GaugeOptions {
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

// Minimum wall-clock gap between spoken ring readouts (the polite live
// region). The visible numeral is paced to ~7 Hz and held across short gaps
// (createFeedbackDisplay, a3cb137); a screen reader wants a far calmer
// cadence, so an announcement fires at most once per hold window (600 ms) and
// only when the reading actually changed.
var READOUT_MIN_GAP_MS = 600;

// Mirror the gauge's held numeral + status phrase into its polite live region, but
// only a genuinely new reading and no more than once per hold window — the
// paced view (`o`) already changes at ~7 Hz, yet a screen reader should hear a
// calm summary, not every refresh. The string shaping is pure
// (practice-logic.ts gaugeReadout); this half owns the DOM write + the cadence throttle.
export function announceReadout(state: PracticeState, g: Gauge, o: GaugeOptions, nowMs: number) {
  if (!g.live) return;
  // Share the visible numeral+unit so the spoken line can't drift from what the
  // gauge shows (dispersion Hz or the derived VTL cm), and its pill's phrase.
  var numeral = o.numeral != null ? gaugeNumeralText(g.def, o.numeral, state.resonanceUnit) : null;
  var verdict = o.label || g.def.reading(o.numeral ?? null).text;
  var text = L.gaugeReadout(g.def.title, numeral, gaugeUnitLabel(g.def, state.resonanceUnit), verdict, state.running);
  // The ≥minGap + changed-text gate is pure (practice-logic.ts nextReadout);
  // this half owns the DOM write. State advances only when it announces.
  var next = L.nextReadout({ text: g._lastReadout, atMs: g._lastReadoutMs }, text, nowMs, READOUT_MIN_GAP_MS);
  if (!next.announce) return;
  g._lastReadout = next.text;
  g._lastReadoutMs = next.atMs;
  g.live.textContent = next.text;
}

export function updateBands(state: PracticeState) {
  state.gauges.forEach(function (g) { g.updateBand(); });
}
