/*
 * Chart/Trend (DESIGN-COMPONENTS.md, Charts): values over real time. Recordings are a solid line
 * with dots, the latest larger; practice is the same hue dashed 5/5 with hollow dots. The band is
 * one lane with its numbers at the right; without a band the right edge names the lowest and
 * highest value drawn. A value beyond the domain clamps to its edge and its dot carries
 * `data-overflow`. The chart is drawn at its rendered width so its 11 px labels stay 11 px on a
 * phone: first at WIDTH, then again by a ResizeObserver once layout gives it a width (jsdom has
 * none, so it stays WIDTH wide there). While `fill` returns true it is also drawn at the height its
 * layout gives it (Progress's chart takes the height the window leaves from 640 px); otherwise it
 * is 220 px tall, 208 px under 600 px wide.
 */
import { svgEl } from '../shared/dom-helpers';
import { place, type Domain } from './band-domain';
import { bandLaneSvg } from './band-lane';
import type { Range } from './status-pill';

export interface TrendPoint {
  t: string;
  v: number;
  method?: string | null;
  setup?: 'changed' | 'unknown';
  lowConfidence?: boolean;
}
export interface TrendChartProps {
  /** Sets the line hue. */
  metric: 'pitch' | 'resonance' | 'expressiveness' | 'similarity';
  /** The chart's accessible name. */
  label: string;
  /** Oldest first. */
  recordings: TrendPoint[];
  practice: TrendPoint[];
  domain: Domain;
  /** The time axis in ms since the epoch. */
  time: { from: number; to: number };
  band: Range | null;
  /** An axis number, without its unit. */
  format(value: number): string;
  /** A date on the time axis, from ms since the epoch; null draws no label. */
  dateLabel(ms: number): string | null;
  /** Asked at each resize: true draws the chart at the height the stylesheet gives it rather than 220 px. */
  fill?: () => boolean;
}

const WIDTH = 736,
  PAD_RIGHT = 44,
  PAD_TOP = 8,
  PAD_BOTTOM = 28;

/** True when the measurement method changes between two neighboring points: the line breaks there. */
export function methodBreaks(points: TrendPoint[]) {
  return points.some((p, i) => i > 0 && (p.method ?? null) !== (points[i - 1].method ?? null));
}

export function trendChart(props: TrendChartProps): SVGSVGElement {
  let chart = draw(props, WIDTH, fixedHeight(WIDTH));
  if (typeof ResizeObserver !== 'function') return chart;
  let drawn = WIDTH + 'x' + fixedHeight(WIDTH);
  const observer = new ResizeObserver(([entry]) => {
    // Observing the replacement during resize delivery leaves its first notification undelivered.
    requestAnimationFrame(() => {
      if (!chart.isConnected) {
        observer.disconnect();
        return;
      }
      if (entry.target !== chart) return;
      const width = Math.round(entry.contentRect.width);
      if (!width) return;
      const fills = props.fill?.() === true;
      const height = fills ? Math.round(entry.contentRect.height) : fixedHeight(width);
      if (!height || width + 'x' + height === drawn) return;
      drawn = width + 'x' + height;
      const next = draw(props, width, height);
      observer.unobserve(chart);
      chart.replaceWith(next);
      chart = next;
      observer.observe(chart);
    });
  });
  observer.observe(chart);
  return chart;
}

function fixedHeight(width: number) {
  return width < 600 ? 208 : 220;
}

function draw(props: TrendChartProps, W: number, H: number): SVGSVGElement {
  const plotW = W - PAD_RIGHT,
    plotH = H - PAD_TOP - PAD_BOTTOM;
  const { from, to } = props.time;
  const x = (t: number) => (to === from ? plotW / 2 : ((t - from) / (to - from)) * plotW);
  const y = (v: number) => PAD_TOP + (1 - place(v, props.domain).fraction) * plotH;
  const svg = svgEl('svg', {
    class: 'va-trend-chart',
    viewBox: `0 0 ${W} ${H}`,
    role: 'img',
    'aria-label': props.label,
    'data-metric': props.metric,
  });
  const text = (cls: string, tx: number, ty: number, value: string) =>
    svgEl('text', { class: cls, x: tx, y: ty }, value);
  if (props.band) {
    svg.append(bandLaneSvg(0, plotW, y(props.band.high), y(props.band.low)));
  }
  svg.append(
    svgEl('line', {
      class: 'va-trend-chart__baseline',
      x1: 0,
      y1: H - PAD_BOTTOM,
      x2: W,
      y2: H - PAD_BOTTOM,
    })
  );
  for (const point of props.recordings) {
    if (point.setup !== 'changed') continue;
    const at = x(Date.parse(point.t));
    svg.append(
      svgEl('line', {
        class: 'va-trend-chart__setup',
        x1: at,
        x2: at,
        y1: PAD_TOP,
        y2: H - PAD_BOTTOM,
        stroke: 'var(--text-3)',
        'stroke-dasharray': '3 4',
      })
    );
  }
  const values = props.recordings.concat(props.practice).map((p) => p.v);
  const edges = props.band
    ? [props.band.low, props.band.high]
    : values.length
      ? [Math.min(...values), Math.max(...values)]
      : [];
  edges
    .filter((v, i) => edges.indexOf(v) === i)
    .forEach((v) => {
      svg.append(text('va-trend-chart__value', W - 4, y(v) + 4, props.format(v)));
    });
  const fromText = props.dateLabel(from),
    toText = props.dateLabel(to);
  if (fromText) svg.append(text('va-trend-chart__date', 0, H - 8, fromText));
  if (toText && to !== from)
    svg.append(text('va-trend-chart__date va-trend-chart__date--end', plotW, H - 8, toText));
  plot(svg, props.practice, 'practice', x, y, props.domain);
  plot(svg, props.recordings, 'recordings', x, y, props.domain);
  return svg;
}

function plot(
  svg: SVGSVGElement,
  points: TrendPoint[],
  kind: 'recordings' | 'practice',
  x: (t: number) => number,
  y: (v: number) => number,
  domain: Domain
) {
  const drawn = points.filter((p) => !isNaN(Date.parse(p.t)));
  if (!drawn.length) return;
  const d = drawn
    .map((p, i) => {
      const join =
        i > 0 &&
        !p.setup &&
        !p.lowConfidence &&
        !drawn[i - 1].lowConfidence &&
        (kind === 'practice' || (p.method ?? null) === (drawn[i - 1].method ?? null));
      return (join ? 'L' : 'M') + x(Date.parse(p.t)).toFixed(1) + ',' + y(p.v).toFixed(1);
    })
    .join(' ');
  svg.append(svgEl('path', { class: 'va-trend-chart__line va-trend-chart__line--' + kind, d }));
  drawn.forEach((p, i) => {
    const latest = kind === 'recordings' && i === drawn.length - 1;
    const dot = svgEl('circle', {
      class:
        'va-trend-chart__dot va-trend-chart__dot--' +
        kind +
        (latest ? ' va-trend-chart__dot--latest' : ''),
      cx: x(Date.parse(p.t)).toFixed(1),
      cy: y(p.v).toFixed(1),
      r: latest ? 5 : 3.5,
    });
    const overflow = place(p.v, domain).overflow;
    if (overflow) dot.setAttribute('data-overflow', overflow);
    svg.append(dot);
  });
}
