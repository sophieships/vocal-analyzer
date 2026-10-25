import * as M from './home-math';
import * as F from './recordings-format';
import { svgEl } from './shared/dom-helpers';
import { CHANNEL_DISPLAY, SIMILARITY_CHANNEL, fmt, type Channel } from './home-channels';

export interface TrendPoint extends M.TrendPoint {method?: string | null}

// The chart overlays two series on one shared TIME axis: the analyzed-session
// line (amber) and, when practice records exist, a practice-session series
// (azure) of per-cluster medians. A shared time axis is what lets the two be
// read against each other honestly — practice sessions land at their real
// dates, not evenly spaced. Either series may be empty (a single-series
// chart renders without a legend); both series come in oldest -> newest.
//
// The chart is drawn at its rendered width in pixels, up to TREND_WIDTH, so
// its TREND_FONT labels never render smaller than TREND_FONT px on a phone. It
// is first drawn TREND_WIDTH wide; a ResizeObserver redraws it at its width
// after layout and whenever that width changes. Without layout (jsdom) it
// stays TREND_WIDTH wide.
var TREND_WIDTH = 760, TREND_FONT = 11;
export function buildTrendChart(points: TrendPoint[], practicePoints: TrendPoint[], band: M.Range | null, channel: Channel) {
  var chart = drawTrendChart(points, practicePoints, band, channel, TREND_WIDTH);
  if (typeof ResizeObserver !== "function") return chart;
  var drawnWidth = TREND_WIDTH;
  var observer = new ResizeObserver(function (entries) {
    if (!chart.isConnected) { observer.disconnect(); return; }
    var width = Math.min(TREND_WIDTH, Math.round(entries[0].contentRect.width));
    if (!width || width === drawnWidth) return;
    drawnWidth = width;
    var next = drawTrendChart(points, practicePoints, band, channel, width);
    observer.unobserve(chart);
    chart.replaceWith(next);
    chart = next;
    observer.observe(chart);
  });
  observer.observe(chart);
  return chart;
}

function drawTrendChart(points: TrendPoint[], practicePoints: TrendPoint[], band: M.Range | null, channel: Channel, W: number) {
  practicePoints = practicePoints || [];
  var H = Math.max(200, Math.round(250 * W / TREND_WIDTH)), padL = 56, padR = 52, padT = 20, padB = 40;
  var values = points.map(function (p) { return p.v; })
    .concat(practicePoints.map(function (p) { return p.v; }));
  var domain = channel.key === SIMILARITY_CHANNEL.key
    ? M.similarityDomain(values)
    : M.trendDomain(values, band);
  var lo = domain.lo, hi = domain.hi;
  function timeOf(p: TrendPoint) { return Date.parse(p.t); }
  var times = points.map(timeOf).concat(practicePoints.map(timeOf))
    .filter(function (t) { return !isNaN(t); });
  var tMin = Math.min.apply(null, times), tMax = Math.max.apply(null, times);
  function x(t: number) {
    if (tMax === tMin) return padL + (W - padL - padR) / 2;
    return padL + (t - tMin) / (tMax - tMin) * (W - padL - padR);
  }
  function y(v: number) { return padT + (1 - (v - lo) / (hi - lo)) * (H - padT - padB); }

  var svg = svgEl("svg", { viewBox: "0 0 " + W + " " + H, class: "w-full", style: "height:auto", "aria-label": channel.label + " trend" });

  if (band) {
    var yTop = y(band[1]), yBot = y(band[0]);
    svg.appendChild(svgEl("rect", { x: padL, y: yTop, width: W - padL - padR, height: Math.max(0, yBot - yTop), fill: "var(--mint)", opacity: "0.1" }));
    var bandLabelYs: number[] = []; // skip a band label that would overlap the other (V1)
    [band[1], band[0]].forEach(function (b) {
      svg.appendChild(svgEl("line", { x1: padL, y1: y(b), x2: W - padR, y2: y(b), stroke: "var(--mint)", "stroke-opacity": "0.4", "stroke-width": "1", "stroke-dasharray": "3 4" }));
      var ly = y(b) + 3;
      var collides = bandLabelYs.some(function (py) { return Math.abs(py - ly) < 11; });
      if (collides) return;
      bandLabelYs.push(ly);
      var lbl = svgEl("text", { x: W - padR + 4, y: ly, "font-size": TREND_FONT, fill: "var(--mint-ink)", "font-family": "var(--font-mono)" });
      lbl.textContent = fmt(b, channel.digits);
      svg.appendChild(lbl);
    });
  }
  // baseline axis
  svg.appendChild(svgEl("line", { x1: padL, y1: H - padB, x2: W - padR, y2: H - padB, stroke: "var(--line)", "stroke-width": "1" }));

  // Left-margin value ticks (domain bottom / middle / top) keep off-band —
  // and band-less — charts readable; the right edge only labels the band.
  [lo, (lo + hi) / 2, hi].forEach(function (v) {
    var tick = svgEl("text", {
      x: padL - 8, y: y(v) + 3, "font-size": TREND_FONT,
      fill: "var(--fog-2)", "font-family": "var(--font-mono)", "text-anchor": "end",
    });
    tick.textContent = fmt(v, channel.digits);
    svg.appendChild(tick);
  });

  // X-axis date labels: first take, the middle one (5+ points), and the
  // latest in amber (the prototype's "now" anchor, but honest about when
  // the take actually happened). Labels come from the series that is
  // actually drawn as a line: a lone analyzed point must not own the axis
  // when the plotted practice series spans it (and a practice-only chart
  // labels from the practice series). Drawn in priority order (latest,
  // first, mid) with a horizontal collision guard — the time axis can pile
  // takes onto nearly the same x (several takes one day, then a long gap),
  // where the old evenly-spaced axis could not.
  var labelPts = points.length >= 2 ? points
    : practicePoints.length ? practicePoints : points;
  var latestIdx = labelPts.length - 1;
  var xLabelIdx = [];
  if (labelPts.length > 1) xLabelIdx.push(latestIdx);
  if (labelPts.length) xLabelIdx.push(0);
  var midIdx = Math.floor(latestIdx / 2);
  if (labelPts.length >= 5 && midIdx !== 0 && midIdx !== latestIdx) xLabelIdx.push(midIdx);
  var xLabelXs: number[] = [];
  xLabelIdx.forEach(function (i) {
    var isLatest = i === latestIdx && labelPts.length > 1;
    var when = F.dateLabel(labelPts[i].t);
    var t = timeOf(labelPts[i]);
    if (!when || isNaN(t)) return;
    var lx = x(t);
    if (xLabelXs.some(function (px) { return Math.abs(px - lx) < 64; })) return;
    xLabelXs.push(lx);
    var lbl = svgEl("text", {
      x: lx, y: H - padB + 20, "font-size": TREND_FONT,
      fill: isLatest ? "var(--amber-ink)" : "var(--fog-2)",
      "font-family": "var(--font-mono)",
      "text-anchor": i === 0 ? "start" : isLatest ? "end" : "middle",
    });
    lbl.textContent = when;
    svg.appendChild(lbl);
  });

  // Practice series first, so the analyzed line reads on top of it.
  if (practicePoints.length) {
    var pd = practicePoints
      .filter(function (p) { return !isNaN(timeOf(p)); })
      .map(function (p, i) { return (i === 0 ? "M" : "L") + x(timeOf(p)).toFixed(1) + "," + y(p.v).toFixed(1); })
      .join(" ");
    svg.appendChild(svgEl("path", { d: pd, fill: "none", stroke: "var(--azure)", "stroke-width": "1.6", "stroke-linecap": "round", "stroke-linejoin": "round", "stroke-dasharray": "2 4", opacity: "0.9" }));
    practicePoints.forEach(function (p) {
      var t = timeOf(p);
      if (isNaN(t)) return;
      svg.appendChild(svgEl("circle", { cx: x(t), cy: y(p.v), r: "3", fill: "var(--azure)", stroke: "var(--ink)", "stroke-width": "1.5" }));
    });
  }

  // A method version change on this metric breaks the line: takes on either
  // side of it were measured differently, so joining them would read as change.
  var drawn = points.filter(function (p) { return !isNaN(timeOf(p)); });
  if (drawn.some(function (p, i) { return i > 0 && p.method !== drawn[i - 1].method; })) {
    var corrected = CHANNEL_DISPLAY[channel.key].label + " measurement corrected";
    var methodNotice = svgEl("text", { x: "20", y: "14", fill: "var(--fog)", "font-size": TREND_FONT });
    methodNotice.textContent = corrected;
    svg.appendChild(methodNotice);
    svg.setAttribute("aria-label", channel.label + " trend. " + corrected
      + ": takes before and after the correction were measured differently, so the line is not joined across it.");
  }
  if (drawn.length) {
    var d = drawn.map(function (p, i) { return (i === 0 || p.method !== drawn[i - 1].method ? "M" : "L") + x(timeOf(p)).toFixed(1) + "," + y(p.v).toFixed(1); }).join(" ");
    svg.appendChild(svgEl("path", { d: d, fill: "none", stroke: "var(--amber-ink)", "stroke-width": "2.4", "stroke-linecap": "round", "stroke-linejoin": "round" }));
    drawn.forEach(function (p, i) {
      var last = i === drawn.length - 1;
      svg.appendChild(svgEl("circle", { cx: x(timeOf(p)), cy: y(p.v), r: last ? "5" : "3.2", fill: last ? "var(--amber-ink)" : "var(--ink)", stroke: "var(--amber-ink)", "stroke-width": "2" }));
    });
  }

  // Legend only when BOTH series are present — it exists to tell the two
  // apart; a single-series chart (either kind) needs no key. Drawn last so
  // it sits above the plot.
  if (practicePoints.length && points.length) {
    var legend = [
      { color: "var(--amber-ink)", label: "Analyzed" },
      { color: "var(--azure)", label: "Practice" },
    ];
    var lx = padL;
    legend.forEach(function (entry) {
      svg.appendChild(svgEl("rect", { x: lx, y: 4, width: 9, height: 9, rx: 2, fill: entry.color }));
      var text = svgEl("text", { x: lx + 13, y: 12, "font-size": TREND_FONT, fill: "var(--fog-2)", "font-family": "var(--font-mono)" });
      text.textContent = entry.label;
      svg.appendChild(text);
      lx += 18 + entry.label.length * 0.62 * TREND_FONT;
    });
  }
  return svg;
}
