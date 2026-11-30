/*
 * Practice's live gauges: each gauge definition drawn as the live gauge component, with a visually
 * hidden polite live region that tells a screen reader what a sighted person reads. The gauge's
 * domain comes from the take's bands (updateBand), which stay frozen while a take runs, so the
 * scale holds still for the whole take. Each gauge names its metric with the Explain control; the
 * pitch gauge carries the band line, resonance says why it has no band and carries its evidence tier.
 */
import { docs_links as docsLinks, evidence, tooltips } from '../application/catalog.json';
import { explainControl } from '../components/explain-control';
import { openExplainSheet } from '../components/explain-sheet';
import { liveGauge } from '../components/live-gauge';
import * as L from '../practice-logic';
import { landscapePhone } from '../phone-layout';
import { el } from '../shared/dom-helpers';
import { RESONANCE_F1_F3_NAME } from '../settings-logic';
import { METRICS } from '../settings-metrics';
import { bandLine } from './band-line';
import { CONTOUR_PAST_S } from './contour-ribbon';
import { LIVE_RESONANCE_KEY, liveResonanceTierChip, RESONANCE_NO_BAND } from './gauge-defs';
import { registry } from './registry';
import { gaugeNumeralText, gaugeUnitLabel } from './resonance-unit';
import type { Gauge, GaugeDefinition, GaugeOptions, PracticeState } from './types';
import { takeLive } from './take-machine';

const PACKETS_PER_S = 50;
/** The trace's window in seconds: 8, or 12 on a phone held sideways (PRACTICE.md decision 9). */
const windowS = () => (landscapePhone?.matches ? 12 : 8);
/** Trace length in packets: the longest window at the 20 ms packet cadence. */
export const TRACE_LEN = 12 * PACKETS_PER_S;

/** The last `slots` trace samples, oldest first, padded so the newest always lands at the marker. */
function padded(samples: ReadonlyArray<number | null>, slots: number) {
  const recent = samples.slice(-slots);
  return Array<number | null>(slots - recent.length)
    .fill(null)
    .concat(recent);
}

/**
 * The "?" beside the gauge's name. Pitch opens the f0 sheet Settings shows; resonance opens the
 * live F1–F3 estimate's own entry, whose tier is the chip beside the name.
 */
function explain(metric: 'pitch' | 'resonance') {
  const pitch = METRICS.find((m) => m.key === 'pitch')!;
  const content =
    metric === 'pitch'
      ? { key: pitch.catalogKey, name: pitch.name, explanation: pitch.explanation }
      : {
          key: LIVE_RESONANCE_KEY,
          name: RESONANCE_F1_F3_NAME,
          explanation: tooltips[LIVE_RESONANCE_KEY],
        };
  return explainControl({
    metric,
    onPress: (opener) =>
      openExplainSheet(
        {
          ...content,
          hue: metric,
          evidence,
          readMore: (docsLinks as Record<string, string>)[content.key] ?? null,
        },
        opener
      ),
  });
}

const note = (text: string, when: string, form?: 'wide' | 'narrow') =>
  el('p', {
    class: 'lg-note' + (form ? ' lg-note--' + form : ''),
    text,
    attrs: { 'data-when': when },
  });

export function makeGauge(def: GaugeDefinition, state: PracticeState): Gauge {
  const numeral = (value: number | null | undefined) =>
    gaugeNumeralText(def, value, state.resonanceUnit);
  const unit = () => gaugeUnitLabel(def, state.resonanceUnit);
  const metric = def.key === 'f0' ? 'pitch' : 'resonance';
  const band = metric === 'pitch' ? bandLine() : null;
  const notes = band
    ? [band.root, note('Your pitch shows here as you speak.', 'idle')]
    : // On a phone the idle resonance gauge is one row that wraps: "Resonance (F1–F3) Experimental – – – Hz live estimate, no band".
      [
        note('Live estimate, so it has no band.', 'idle', 'wide'),
        note('live estimate, no band', 'idle', 'narrow'),
        note(RESONANCE_NO_BAND, 'armed live'),
      ];
  const tag = band ? null : liveResonanceTierChip();
  const view = liveGauge({
    metric,
    name: metric === 'pitch' ? 'Pitch' : RESONANCE_F1_F3_NAME,
    numeral,
    unit,
    tag,
    explain: explain(metric),
    notes,
  });
  const g = {
    def,
    view,
    hz: view.value,
    pill: view.pill,
    format: { numeral, unit },
    bandLine: band,
  } as Gauge;
  g.live = el('p', { class: 'va-visually-hidden', attrs: { 'aria-live': 'polite' } });
  g._lastReadout = '';
  g._lastReadoutMs = 0;
  g.root = el('div', {
    class: 'va-practice__gauge',
    attrs: { 'data-metric': metric },
    children: [view.root, g.live],
  });
  // Whether this take has shown a number yet: until then a silent frame keeps the gauge armed.
  let heard = false;

  g.updateBand = () => view.setScale(def.scale());
  g.renderIdle = (armed) => {
    heard = false;
    view.idle({ armed });
  };
  g.render = (o: GaugeOptions) => {
    const contour = !!def.scale().contour;
    const domain = view.domain();
    const slots = (contour ? CONTOUR_PAST_S : windowS()) * PACKETS_PER_S;
    const trace = L.tracePath(padded(def.trace(), slots), domain.min, domain.max, view.nowX(), 100);
    if (o.phase === 'idle') {
      if (takeLive(state) && heard) return view.unvoiced({ trace });
      return g.renderIdle(takeLive(state));
    }
    const value = o.numeral ?? null;
    heard = heard || value !== null;
    const reading = def.reading(value);
    // Without a band the pill would repeat the resonance note, so it shows only "Stabilizing…".
    const text = o.label ?? (band ? reading.text : '');
    view.render({
      value,
      marker: o.marker ?? null,
      center: o.ghost ?? null,
      reading: { ...reading, text },
      spread: o.band ? { low: o.band.lo, high: o.band.hi } : null,
      trace,
      ribbon: def.ribbon?.(domain, view.nowX()) ?? null,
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
  if (view.phase === 'idle') return { phase: 'idle' };
  return {
    phase: view.phase,
    marker: view.value,
    numeral: view.value,
    state: null,
    band: view.lo != null && view.hi != null ? { lo: view.lo, hi: view.hi } : null,
    label: view.stable ? null : 'Stabilizing…',
  };
}

// Minimum wall-clock gap between spoken ring readouts (the polite live
// region). The visible numeral changes at most every 200 ms (live-gauge.ts
// NUMBER_MIN_MS); a screen reader wants a far calmer
// cadence, so an announcement fires at most once per hold window (600 ms) and
// only when the reading actually changed.
const READOUT_MIN_GAP_MS = 600;

// Mirror the gauge's held numeral + status phrase into its polite live region, but
// only a genuinely new reading and no more than once per hold window — the
// visible number may change five times a second, yet a screen reader should hear a
// calm summary, not every refresh. The string shaping is pure
// (practice-logic.ts gaugeReadout); this half owns the DOM write + the cadence throttle.
export function announceReadout(state: PracticeState, g: Gauge, o: GaugeOptions, nowMs: number) {
  if (!g.live) return;
  // Share the visible numeral+unit so the spoken line can't drift from what the
  // gauge shows (dispersion Hz or the derived VTL cm), and its pill's phrase.
  const numeral =
    o.numeral != null ? gaugeNumeralText(g.def, o.numeral, state.resonanceUnit) : null;
  const verdict = o.label || g.def.reading(o.numeral ?? null).text;
  const text = L.gaugeReadout(
    g.def.title,
    numeral,
    gaugeUnitLabel(g.def, state.resonanceUnit),
    verdict,
    takeLive(state)
  );
  // The ≥minGap + changed-text gate is pure (practice-logic.ts nextReadout);
  // this half owns the DOM write. State advances only when it announces.
  const next = L.nextReadout(
    { text: g._lastReadout, atMs: g._lastReadoutMs },
    text,
    nowMs,
    READOUT_MIN_GAP_MS
  );
  if (!next.announce) return;
  g._lastReadout = next.text;
  g._lastReadoutMs = next.atMs;
  g.live.textContent = next.text;
}

export function updateBands(state: PracticeState) {
  state.gauges.forEach(function (g) {
    g.updateBand();
  });
}
