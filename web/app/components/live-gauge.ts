/*
 * The live gauge (DESIGN-COMPONENTS.md §4, live variant): the band-scale stood upright, higher
 * values higher. The band is a zone across the full width that fills while the value is inside;
 * outside it, the edge to reach shows as a line in the near or out colour. The marker is a dot at
 * the right-hand end of the trace with a guide line across the width. The domain follows D10 and
 * is set once per take (setScale), so it never moves while the person speaks; a value beyond it
 * pins the marker to the edge and keeps its own number with an over- or under-range cue.
 */
import { el, setAttr, setText, svgEl } from '../shared/dom-helpers';
import { domainFor, overflowText, place, type Domain } from './band-domain';
import { drawReference, referenceNodes, type ReferenceMark } from './personal-reference';
import { setStatusPill, statusPill, type BandReading, type Range } from './status-pill';

export interface LiveScale {
  band: Range | null;
  /** The band's effective near boundary (bandReading). */
  near: Range | null;
  /** A moving contour's prescribed points plus tolerance; the gauge then draws no zone. */
  contour: Range | null;
  fallback: Domain;
}
export interface LiveFrame {
  /** The paced number; null while nothing has been heard. */
  value: number | null;
  /** The marker's per-frame position; null keeps it where it was. */
  marker: number | null;
  /** A secondary hollow mark at the marker's column, such as the recent median; null hides it. */
  center?: number | null;
  reading: BandReading;
  /** A posture gauge's recent spread, drawn as a ribbon. */
  spread?: Range | null;
  /** The trace as an SVG path in the plot's 0–100 box, from the host's trace samples. */
  trace: string;
  /** What the trace covers: "last 8 s", or the elapsed time captured for a contour. */
  window: string;
}
export interface LiveGauge {
  root: HTMLElement; value: HTMLElement; pill: HTMLElement; plot: HTMLElement;
  domain(): Domain;
  setScale(scale: LiveScale): void;
  render(frame: LiveFrame): void;
  idle(label: string): void;
  setReference(mark: ReferenceMark): void;
}

const percent = (fraction: number) => Math.round(fraction * 10000) / 100 + '%';

function setTop(node: HTMLElement, top: string, height?: string) {
  if (node.style.top !== top) node.style.top = top;
  if (height !== undefined && node.style.height !== height) node.style.height = height;
}

function show(node: HTMLElement | SVGElement, on: boolean) {
  if (on === node.hasAttribute('hidden')) {
    if (on) node.removeAttribute('hidden');
    else node.setAttribute('hidden', '');
  }
}

/** `numeral` writes a canonical value (Hz) in the unit on show, and `unit` names that unit. */
export function liveGauge(props: { metric: 'pitch' | 'resonance'; numeral: (value: number) => string; unit: () => string }): LiveGauge {
  const format = (v: number) => props.numeral(v) + ' ' + props.unit();
  let domain: Domain = { min: 0, max: 1 };
  let scale: LiveScale | null = null;
  let mark: ReferenceMark = { variant: 'none' };
  const top = (value: number) => percent(1 - place(value, domain).fraction);
  const span = (range: Range) => percent(place(range.high, domain).fraction - place(range.low, domain).fraction);
  const zone = el('div', { class: 'lg-zone' });
  const edges = [el('span', { class: 'lg-edge' }), el('span', { class: 'lg-edge' })];
  const target = el('div', { class: 'lg-target', attrs: { hidden: '' } });
  const spread = el('div', { class: 'lg-spread', attrs: { hidden: '' } });
  const reference = referenceNodes();
  const trace = svgEl('path', { class: 'lg-trace-line', d: '', 'vector-effect': 'non-scaling-stroke' });
  const traceBox = svgEl('svg', { class: 'lg-trace', viewBox: '0 0 100 100', preserveAspectRatio: 'none' });
  traceBox.append(trace);
  const guide = el('div', { class: 'lg-guide', attrs: { hidden: '' } });
  const marker = el('div', { class: 'lg-marker', attrs: { hidden: '' } });
  const center = el('div', { class: 'lg-center', attrs: { hidden: '' } });
  const plot = el('div', { class: 'lg-plot', attrs: { 'aria-hidden': 'true' }, children: [
    zone, ...edges, target, spread, reference.spread, reference.line,
    traceBox,
    guide, center, marker, reference.label,
  ] });
  const value = el('span', { class: 'lg-value', text: '—' });
  const unitLabel = el('span', { class: 'lg-unit', text: props.unit() });
  const overflow = el('span', { class: 'lg-overflow', attrs: { hidden: '' } });
  const pill = statusPill({ state: 'none', side: null, text: '', near: null });
  const windowLabel = el('span', { class: 'lg-window' });
  const range = el('span', { class: 'lg-range' });
  const root = el('div', { class: 'va-gauge', attrs: { 'data-metric': props.metric, 'data-status': 'none' }, children: [
    el('div', { class: 'va-gauge__readout', children: [value, unitLabel, overflow, pill] }),
    plot,
    el('div', { class: 'va-gauge__foot', children: [windowLabel, range] }),
  ] });

  function drawBand() {
    const band = scale?.contour ? null : scale?.band ?? null;
    show(zone, !!band);
    edges.forEach((edge, i) => {
      const at = band ? (i ? band.low : band.high) : null;
      show(edge, at !== null);
      if (at !== null) { setTop(edge, top(at)); setText(edge, format(at)); }
    });
    if (band) setTop(zone, top(band.high), span(band));
  }

  return {
    root, value, pill, plot,
    domain: () => domain,
    setScale(next) {
      scale = next;
      domain = domainFor(next.band, { near: next.near, contour: next.contour, fallback: next.fallback });
      setText(range, format(domain.min) + ' to ' + format(domain.max));
      setText(unitLabel, props.unit());
      drawBand();
      drawReference(reference, mark, domain, format);
    },
    render(frame) {
      const { reading } = frame;
      const inside = reading.state === 'in' && !!scale?.band && !scale.contour;
      setAttr(root, 'data-status', reading.state);
      if (inside !== zone.hasAttribute('data-inside')) zone.toggleAttribute('data-inside', inside);
      setText(value, frame.value === null ? '—' : props.numeral(frame.value));
      setText(unitLabel, props.unit());
      const over = frame.value === null ? null : place(frame.value, domain).overflow;
      show(overflow, !!over);
      setText(overflow, overflowText(over));
      setStatusPill(pill, reading);
      const edge = scale?.band && !scale.contour && reading.side ? (reading.side === 'under' ? scale.band.low : scale.band.high) : null;
      show(target, edge !== null);
      if (edge !== null) { setTop(target, top(edge)); setAttr(target, 'data-status', reading.state === 'out' ? 'out' : 'near'); }
      const ribbon = frame.spread ?? null;
      show(spread, !!ribbon);
      if (ribbon) setTop(spread, top(ribbon.high), span(ribbon));
      if (frame.marker !== null) {
        const at = place(frame.marker, domain);
        setTop(marker, percent(1 - at.fraction));
        setTop(guide, percent(1 - at.fraction));
        if (at.overflow) setAttr(marker, 'data-overflow', at.overflow);
        else if (marker.hasAttribute('data-overflow')) marker.removeAttribute('data-overflow');
      }
      show(marker, frame.value !== null);
      show(guide, frame.value !== null);
      const median = frame.center ?? null;
      show(center, median !== null);
      if (median !== null) setTop(center, top(median));
      setAttr(trace, 'd', frame.trace);
      setText(windowLabel, frame.window);
    },
    idle(label) {
      setAttr(root, 'data-status', 'none');
      zone.removeAttribute('data-inside');
      setText(value, '—');
      show(overflow, false);
      setStatusPill(pill, { state: 'none', side: null, text: label, near: null });
      for (const node of [target, spread, marker, guide, center]) show(node, false);
      setAttr(trace, 'd', '');
      setText(windowLabel, '');
    },
    setReference(next) {
      mark = next;
      drawReference(reference, mark, domain, format);
    },
  };
}
