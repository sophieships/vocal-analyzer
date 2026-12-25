/*
 * "Pitch through the take" (PRACTICE-SCREENS.md §Recap): the take's whole pitch trace over its band,
 * drawn as a shaded strip with its edges labeled, a time axis under it, and a sentence on where
 * the take sat against the band. Revealed with the rest of the numbers.
 */
import { bandLaneSvg } from '../components/band-lane';
import type { RangeName } from '../components/status-pill';
import * as L from '../practice-logic';
import { el, svgEl } from '../shared/dom-helpers';
import { resampleToGrid, timeTicks } from '../studio/timeline-math';

/** The plot's height in viewBox units; CSS sets its height on the page and the SVG stretches to it. */
const PLOT_H = 100;
/** At most one point per this many pixels of plot width. */
const PX_PER_POINT = 2;

/** How many of the trace's values sit inside, under and over the band. */
function bandSides(trace: ReadonlyArray<number | null>, band: L.Band) {
  const sides = { inside: 0, under: 0, over: 0 };
  for (const value of trace) {
    if (value == null) continue;
    if (value < band.low) sides.under += 1;
    else if (value > band.high) sides.over += 1;
    else sides.inside += 1;
  }
  return sides;
}

/** Where the take sat against its band, called `range`, in one sentence; null with no band or no pitch. */
export function laneSentence(
  trace: ReadonlyArray<number | null>,
  band: L.Band | null,
  range: RangeName
): string | null {
  if (!band) return null;
  const { inside, under, over } = bandSides(trace, band);
  const total = inside + under + over;
  if (!total) return null;
  const share = Math.round((inside / total) * 100);
  const [side, other] = over > under ? ['over', 'under'] : ['under', 'over'];
  const fewer = Math.min(under, over);
  if (share >= 75) {
    const outside = fewer ? 'under and over' : side;
    return `Inside ${range} for most of the take${under + over ? `, ${outside} it now and then` : ''}.`;
  }
  // One side counts as where the take sat when the other holds under a quarter of the values outside.
  const lopsided = fewer < (under + over) / 4;
  if (share >= 40) {
    const outside = !fewer ? side : lopsided ? 'mostly ' + side : 'under and over';
    const half = share > 60 ? 'more than half' : 'about half';
    return `Inside ${range} ${half} the time, ${outside} it for the rest.`;
  }
  const Side = side === 'over' ? 'Over' : 'Under';
  if (lopsided && Math.max(under, over) > total / 2) {
    if (!inside && !fewer) return `${Side} ${range} throughout.`;
    return `${Side} ${range} for most of the take, ${inside ? 'inside' : other} it at times.`;
  }
  return inside
    ? `Under and over ${range} for most of the take, inside it at times.`
    : `Under and over ${range}, never inside it.`;
}

/**
 * The trace thinned to at most one point per 2 px of `width`, each point the median of its run of
 * samples and null (a gap) where the run has none, with one trailing null so that drawn across the
 * width, sample i sits at i / trace length of it.
 */
export function lanePoints(
  trace: ReadonlyArray<number | null>,
  width: number
): Array<number | null> {
  const count = trace.length;
  if (!count) return [];
  const buckets = Math.max(1, Math.min(count, Math.floor(width / PX_PER_POINT)));
  // Integer positions on a grid of step `count`, so each sample's bucket is floor(i * buckets / count) exactly.
  const values = resampleToGrid(
    trace.map((value, i): [number, number | null] => [i * buckets, value]),
    count
  ).values;
  return Array.from({ length: buckets + 1 }, (_, k) => (k < buckets ? (values[k] ?? null) : null));
}

/** The plot's pitch range: the band and every value of the trace, padded 10 % each side. */
function laneDomain(values: number[], band: L.Band | null) {
  let low = Math.min(...values),
    high = Math.max(...values);
  if (band) {
    low = Math.min(low, band.low);
    high = Math.max(high, band.high);
  }
  // A held tone with no band still gets a plot 10 Hz tall.
  if (high - low < 1) {
    low -= 5;
    high += 5;
  }
  const pad = (high - low) * 0.1;
  return { min: low - pad, max: high + pad };
}

/** Ticks closer than this to an end-aligned label are dropped: 60 px between label centers plus half a label at most 60 px wide. */
const EDGE_CLEAR_PX = 90;

/**
 * The time axis under a `width`-pixel plot of `audioS` seconds: each tick's fraction of the width,
 * its label and whether it is the right-aligned end label. The first label is left-aligned and an end
 * label right-aligned (practice-recap.css), so each sits half its width nearer its neighbor than the
 * step assumes; a neighbor within EDGE_CLEAR_PX of either is dropped.
 */
function axisTicks(audioS: number, width: number) {
  const ticks = timeTicks(0, audioS, width).map((tick) => ({
    at: tick.time / audioS,
    label: tick.label,
    end: tick.time / audioS > 0.95,
  }));
  const last = ticks[ticks.length - 1];
  return ticks.filter((tick, i) => {
    if (i === 0 || tick === last) return true;
    if (tick.at * width < EDGE_CLEAR_PX) return false;
    return !(last?.end && (last.at - tick.at) * width < EDGE_CLEAR_PX);
  });
}

const percent = (fraction: number) => Math.round(fraction * 10000) / 100 + '%';

/**
 * The block for a take's `trace` (one slot per packet, null for a gap) over `audioS` seconds,
 * against `band`, called `range`, for a plot `width` pixels wide; null when the take has no pitch to
 * draw.
 */
export function recapLane(
  trace: ReadonlyArray<number | null>,
  band: L.Band | null,
  range: RangeName,
  audioS: number,
  width: number
): HTMLElement | null {
  const values = trace.filter((value): value is number => value != null);
  if (!values.length) return null;
  const { min, max } = laneDomain(values, band);
  const y = (hz: number) => PLOT_H - L.pitchFraction(hz, min, max) * PLOT_H;
  const svg = svgEl('svg', {
    class: 'va-recap__lane-svg',
    viewBox: `0 0 ${width} ${PLOT_H}`,
    preserveAspectRatio: 'none',
    'aria-hidden': 'true',
  });
  const plot = el('div', {
    class: 'va-recap__lane-plot',
    attrs: { 'aria-hidden': 'true' },
    children: [svg],
  });
  if (band) {
    svg.append(bandLaneSvg(0, width, y(band.high), y(band.low)));
    plot.append(
      el('span', {
        class: 'va-recap__lane-edge',
        style: 'top:' + percent(y(band.high) / PLOT_H),
        text: Math.round(band.high) + ' Hz',
      }),
      el('span', {
        class: 'va-recap__lane-edge va-recap__lane-edge--low',
        style: 'top:' + percent(y(band.low) / PLOT_H),
        text: Math.round(band.low) + ' Hz',
      })
    );
  }
  svg.append(
    svgEl('path', {
      class: 'va-recap__lane-trace',
      d: L.tracePath(lanePoints(trace, width), min, max, width, PLOT_H),
    })
  );
  const axis = el('div', { class: 'va-recap__lane-axis', attrs: { 'aria-hidden': 'true' } });
  for (const tick of axisTicks(audioS, width)) {
    const label = el('span', { style: 'left:' + percent(tick.at), text: tick.label });
    if (tick.end) label.setAttribute('data-end', '');
    axis.append(label);
  }
  const sentence = laneSentence(trace, band, range);
  return el('div', {
    class: 'va-recap__lane',
    children: [
      el('h2', { class: 'va-section', text: 'Pitch through the take' }),
      sentence ? el('p', { class: 'va-caption', text: sentence }) : null,
      el('p', { class: 'va-recap__lane-label', text: 'Pitch' }),
      plot,
      axis,
    ],
  });
}
