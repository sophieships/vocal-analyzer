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
