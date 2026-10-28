/*
 * The band-scale (DESIGN-COMPONENTS.md §4): a value against a band on a horizontal rail, in the
 * Inline, Standing and Hero sizes. Positions are canonical (Hz or ST); `format` only changes the
 * numbers shown, so a VTL cm display keeps the Hz axis (17500 / Hz makes cm run the other way).
 * The status comes in as a reading from bandReading (web/app/band-status.ts).
 */
import { el } from '../shared/dom-helpers';
import { chip } from './chip';
import { domainFor, overflowText, place, type Domain } from './band-domain';
import { statusPill, type BandReading, type Range } from './status-pill';

export type BandScaleSize = 'inline' | 'standing' | 'hero';
export interface BandScaleProps {
  /** Sets the hue of the value and the dot. */
  metric: 'pitch' | 'resonance' | 'expressiveness';
  size: BandScaleSize;
  label: string;
  value: number | null;
  /** The person's band, or null for the tracking-only profile. */
  band: Range | null;
  /** `value` read against `band`. */
  reading: BandReading;
  /** The canonical unit of `value` and `band`, "Hz" or "ST", for the default number format. */
  unit: string;
  /** The domain without a band. */
  fallback: Domain;
  /** The text for a canonical value; by default whole Hz or tenths of a semitone, with the unit. */
  format?: (value: number) => string;
  /** Reference ranges under the rail, at Standing and Hero sizes; never for expressiveness. Words show at Hero. */
  underlay?: Array<Range & { label: string }>;
  /** The Explain control, beside the label. */
  explain?: HTMLElement;
  /** Low confidence: a hollow dot and the "Lower confidence" chip. */
  lowConfidence?: boolean;
  /** An older take's value, drawn as a second dot at --chart-older-take-alpha (Compare). */
  older?: number | null;
}

const percent = (fraction: number) => Math.round(fraction * 10000) / 100 + '%';

function span(className: string, from: number, to: number) {
  return el('span', { class: className, style: `left:${percent(Math.min(from, to))};width:${percent(Math.abs(to - from))}` });
}

export function bandScale(props: BandScaleProps): HTMLElement {
  const { metric, size, band, value, unit, reading } = props;
  const domain = domainFor(band, { near: reading.near, fallback: props.fallback });
  const at = (v: number) => place(v, domain).fraction;
  const format = props.format ?? ((v: number) => (unit === 'Hz' ? Math.round(v) : v.toFixed(1)) + ' ' + unit);
  const overflow = value === null ? null : place(value, domain).overflow;
  const track = el('div', { class: 'bs-track', attrs: { 'aria-hidden': 'true' } });
  if (props.underlay && size !== 'inline' && metric !== 'expressiveness') {
    track.append(el('div', { class: 'bs-underlay', children: props.underlay.map(range => {
      const step = span('bs-ref', at(range.low), at(range.high));
      if (size === 'hero') step.textContent = range.label;
      return step;
    }) }));
  }
  track.append(el('span', { class: 'bs-rail' }));
  if (band) {
    const lozenge = span('bs-band', at(band.low), at(band.high));
    if (value !== null && reading.side === null) lozenge.setAttribute('data-inside', '');
    track.append(lozenge);
    if (size !== 'inline') {
      track.append(el('span', { class: 'bs-edge bs-edge--low', style: `left:${percent(at(band.low))}`, text: format(band.low) }),
        el('span', { class: 'bs-edge', style: `left:${percent(at(band.high))}`, text: format(band.high) }));
    }
  }
  if (props.older != null) track.append(el('span', { class: 'bs-dot bs-dot--older', style: `left:${percent(at(props.older))}` }));
  if (value !== null) {
    if (band && reading.side) {
      const connector = span('bs-connector', at(value), at(reading.side === 'under' ? band.low : band.high));
      connector.setAttribute('data-status', reading.state === 'out' ? 'out' : 'near');
      track.append(connector);
    }
    const dot = el('span', { class: 'bs-dot', style: `left:${percent(at(value))}` });
    if (overflow) dot.setAttribute('data-overflow', overflow);
    if (props.lowConfidence) dot.setAttribute('data-confidence', 'low');
    track.append(dot);
  }
  return el('div', {
    class: 'va-band-scale', attrs: { 'data-size': size, 'data-metric': metric },
    children: [
      el('div', { class: 'bs-head', children: [
        props.explain ? el('span', { class: 'bs-title', children: [el('span', { class: 'bs-label', text: props.label }), props.explain] })
          : el('span', { class: 'bs-label', text: props.label }),
        el('span', { class: 'bs-value', text: value === null ? '—' : format(value) }),
        overflow ? el('span', { class: 'bs-overflow', text: overflowText(overflow) }) : null,
        value === null ? null : statusPill(reading),
        value !== null && props.lowConfidence ? chip({ text: 'Lower confidence' }) : null,
      ] }),
      track,
    ],
  });
}
