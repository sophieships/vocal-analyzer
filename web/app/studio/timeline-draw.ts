/*
 * What the timeline paints, as functions of a canvas context and the geometry timeline.ts
 * resolves (STUDIO.md, Reading item 5; the 29 Oct 2026 frames): a lane's band strip with its
 * edge numbers, a contour, the words lane as words or as phrase blocks, the time axis and the
 * playhead line. Colors come from timeline-palette.ts; nothing here reads state.
 */
import { strokeBandLaneEdges } from '../components/band-lane';
import type { Overflow } from '../components/band-domain';
import type { Grid } from './timeline-math';
import { STROKE, TL } from './timeline-palette';
import type { TranscriptRow } from './transcript-rows-logic';

/** The canvas text face: the design system's sans (--va-font-sans). */
const FONT = "'Atkinson Hyperlegible Next', system-ui, sans-serif";
const LABEL_FONT = '500 13px ' + FONT;
const AXIS_FONT = '12px ' + FONT;
const WORD_FONT = '14px ' + FONT;
/** The least space between two words in the words lane. */
const WORD_GAP = 8;

export interface Lane {
  y: number;
  h: number;
  label: string;
}
export interface View {
  start: number;
  end: number;
}
export type XOf = (time: number) => number;

/**
 * A name or a number drawn over the lanes. Labels are drawn last (drawLabel), each on a --surface-0
 * patch, so a contour, the pointer line or the playhead that crosses one passes under it.
 */
export interface Label {
  text: string;
  x: number;
  y: number;
  font: string;
  color: string;
  align: 'left' | 'right';
  baseline: 'top' | 'middle' | 'bottom';
}

/** The lane's name at its top-left, in the metric's hue. */
export function laneLabel(lane: Lane, color: string): Label {
  return {
    text: lane.label,
    x: 0,
    y: lane.y,
    font: LABEL_FONT,
    color,
    align: 'left',
    baseline: 'top',
  };
}

/** The words lane's name at its left in axis type, when it ends 12 px before `room` (the first word's x). */
export function wordsLabel(ctx: CanvasRenderingContext2D, lane: Lane, room: number): Label | null {
  ctx.font = AXIS_FONT;
  if (ctx.measureText(lane.label).width + 12 > room) return null;
  return {
    text: lane.label,
    x: 0,
    y: lane.y + lane.h / 2,
    font: AXIS_FONT,
    color: TL.axisText,
    align: 'left',
    baseline: 'middle',
  };
}

/** `y` moved onto the device pixel grid so a 1 px line fills whole device pixels. */
function crisp(y: number, dpr: number) {
  const device = Math.round(y * dpr);
  return (device + (Math.round(dpr) % 2 ? 0.5 : 0)) / dpr;
}

/**
 * The band as a strip across the lane: the --band-lane fill between two hairlines on the pixel
 * grid. Returns its edge values for the right edge, above the high edge and below the low edge.
 */
export function drawBandStrip(
  ctx: CanvasRenderingContext2D,
  w: number,
  yHigh: number,
  yLow: number,
  labels: { high: string; low: string },
  dpr = 1
) {
  const top = crisp(yHigh, dpr),
    bottom = crisp(yLow, dpr);
  ctx.fillStyle = TL.band;
  ctx.fillRect(0, top, w, bottom - top);
  strokeBandLaneEdges(ctx, 0, w, top, bottom, TL.bandEdge);
  return [
    axisLabel(labels.high, w - 4, top - 3, 'bottom'),
    axisLabel(labels.low, w - 4, bottom + 3, 'top'),
  ];
}

/** Without a band the right edge names the highest value at the lane's top and the lowest at its foot. */
export function extentLabels(w: number, lane: Lane, labels: { high: string; low: string }) {
  return [
    axisLabel(labels.high, w - 4, lane.y, 'top'),
    axisLabel(labels.low, w - 4, lane.y + lane.h, 'bottom'),
  ];
}

/**
 * The width of the column at the canvas's right edge that the edge numbers among `labels` stand in:
 * the widest number, its patch (drawLabel) and 3 px clear of it; 0 when there is none.
 */
export function edgeColumn(ctx: CanvasRenderingContext2D, labels: Label[]) {
  ctx.font = AXIS_FONT;
  let widest = 0;
  for (const label of labels)
    if (label.align === 'right') widest = Math.max(widest, ctx.measureText(label.text).width);
  return widest > 0 ? widest + 8 : 0;
}

function axisLabel(text: string, x: number, y: number, baseline: 'top' | 'bottom'): Label {
  return { text, x, y, font: AXIS_FONT, color: TL.axisText, align: 'right', baseline };
}

/**
 * A smoothed contour from a fixed grid: the visible buckets (padded one each side by the caller)
 * are translated and joined with quadratic curves, clipped to the lane. Where two or more buckets
 * in a row lie beyond the lane's axis on the same side, `at` holds them at its edge and that
 * stretch is a straight dashed line, 4 px dashes 4 px apart, from the first to the last of them.
 */
export function drawContour(
  ctx: CanvasRenderingContext2D,
  w: number,
  lane: Lane,
  grid: Grid,
  k0: number,
  k1: number,
  xOf: XOf,
  at: (value: number) => { y: number; overflow: Overflow },
  color: string
) {
  ctx.save();
  ctx.beginPath();
  ctx.rect(0, lane.y, w, lane.h);
  ctx.clip();
  ctx.strokeStyle = color;
  ctx.lineWidth = STROKE.line;
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';
  ctx.beginPath();
  const dashed: Array<{ x0: number; x1: number; y: number }> = [];
  let prev: { x: number; y: number; overflow: Overflow } | null = null;
  for (let k = k0; k <= k1; k++) {
    const v = grid.values[k];
    if (v == null) {
      prev = null;
      continue;
    }
    const x = xOf((k + 0.5) * grid.step),
      { y, overflow } = at(v);
    const run = dashed[dashed.length - 1];
    if (prev && overflow && prev.overflow === overflow) {
      // Beyond the axis on the side the last bucket was: the dashed stretch reaches here.
      if (run && run.x1 === prev.x) run.x1 = x;
      else {
        ctx.lineTo(prev.x, prev.y);
        dashed.push({ x0: prev.x, x1: x, y });
      }
      ctx.moveTo(x, y);
    } else if (!prev) ctx.moveTo(x, y);
    else ctx.quadraticCurveTo(prev.x, prev.y, (prev.x + x) / 2, (prev.y + y) / 2);
    prev = { x, y, overflow };
  }
  ctx.stroke();
  ctx.lineCap = 'butt';
  ctx.setLineDash([4, 4]);
  ctx.beginPath();
  for (const run of dashed) {
    ctx.moveTo(run.x0, run.y);
    ctx.lineTo(run.x1, run.y);
  }
  ctx.stroke();
  ctx.restore();
}

/**
 * The words lane at a readable zoom: each word at its start time, a word that sat mostly outside
 * the band in the outside ink unless `plain` (most of the take's words did), the word being spoken on a --surface-2 box with --text-1 text. Where
 * two words would overlap the later one is left out, except that the word being spoken is always
 * drawn and its neighbors give way to it. Returns the left edge of the first word drawn
 * (Infinity when none is), so the lane's name is drawn only where no word is.
 */
export function drawWords(
  ctx: CanvasRenderingContext2D,
  w: number,
  lane: Lane,
  rows: TranscriptRow[],
  view: View,
  cursor: number,
  xOf: XOf,
  plain: boolean
) {
  ctx.font = WORD_FONT;
  ctx.textBaseline = 'middle';
  ctx.textAlign = 'left';
  const mid = lane.y + lane.h / 2;
  const placed: Array<{
    text: string;
    x: number;
    width: number;
    current: boolean;
    outside: boolean | null;
  }> = [];
  for (const row of rows) {
    if (row.end < view.start) continue;
    if (row.start > view.end) break;
    for (const word of row.words) {
      if (word.end < view.start || word.start > view.end) continue;
      const x = Math.max(0, xOf(word.start));
      const width = ctx.measureText(word.text).width;
      if (x + width > w) continue;
      placed.push({
        text: word.text,
        x,
        width,
        current: cursor >= word.start && cursor <= word.end,
        outside: word.outside,
      });
    }
  }
  const spoken = placed.find((word) => word.current);
  const clear = (word: { x: number; width: number }) =>
    !spoken ||
    word === spoken ||
    word.x + word.width + WORD_GAP <= spoken.x ||
    word.x >= spoken.x + spoken.width + WORD_GAP;
  let lastEnd = -Infinity;
  let first = Infinity;
  for (const word of placed) {
    if (!word.current && (word.x < lastEnd || !clear(word))) continue;
    if (word.current) {
      ctx.fillStyle = TL.wordBg;
      ctx.fillRect(word.x - 4, lane.y, word.width + 8, lane.h);
    }
    ctx.fillStyle = word.current
      ? TL.wordCurrentText
      : word.outside && !plain
        ? TL.outside
        : TL.wordText;
    ctx.fillText(word.text, word.x, mid);
    lastEnd = word.x + word.width + WORD_GAP;
    first = Math.min(first, word.x);
  }
  return first;
}

/**
 * The words lane at a wide zoom: one block per phrase, its bottom part in the inside ink for the
 * share of its voiced time inside the band; the phrase being played is lit. A wordless stretch is
 * a short dash at mid-height, the first one in view labeled "No words".
 */
export function drawPhraseBlocks(
  ctx: CanvasRenderingContext2D,
  w: number,
  lane: Lane,
  rows: TranscriptRow[],
  view: View,
  cursor: number,
  xOf: XOf
) {
  let labeled = false;
  ctx.font = AXIS_FONT;
  ctx.textBaseline = 'bottom';
  ctx.textAlign = 'left';
  for (const row of rows) {
    if (row.end < view.start) continue;
    if (row.start > view.end) break;
    const x1 = Math.max(0, xOf(row.start));
    const x2 = Math.min(w, xOf(row.end));
    const width = Math.max(2, x2 - x1);
    if (row.kind === 'no-words') {
      ctx.fillStyle = TL.axisText;
      ctx.fillRect(x1, lane.y + lane.h / 2 - 1.5, width, 3);
      if (!labeled) {
        ctx.fillText('No words', x1, lane.y + lane.h / 2 - 5);
        labeled = true;
      }
      continue;
    }
    ctx.fillStyle = TL.wordBg;
    ctx.fillRect(x1, lane.y, width, lane.h);
    if (row.inBand != null) {
      const share = Math.max(0, Math.min(1, row.inBand)) * lane.h;
      ctx.fillStyle = TL.inside;
      ctx.fillRect(x1, lane.y + lane.h - share, width, share);
    }
    if (cursor >= row.start && cursor <= row.end) {
      ctx.fillStyle = TL.wordCurrent;
      ctx.fillRect(x1, lane.y, width, lane.h);
    }
  }
}

/** The time axis under the lanes: labels centered on their ticks, the last kept inside the canvas. */
export function drawTimeAxis(
  ctx: CanvasRenderingContext2D,
  w: number,
  y: number,
  ticks: Array<{ time: number; label: string }>,
  xOf: XOf
) {
  ctx.font = AXIS_FONT;
  ctx.fillStyle = TL.axisText;
  ctx.textBaseline = 'bottom';
  ctx.textAlign = 'left';
  for (const tick of ticks) {
    const half = ctx.measureText(tick.label).width / 2;
    ctx.fillText(tick.label, Math.max(0, Math.min(xOf(tick.time) - half, w - 2 * half)), y);
  }
}

/**
 * A label on a --surface-0 patch 16 px high, from 1 px before its text to 1 px after it; a
 * right-aligned label's patch runs on to the canvas's right edge, 4 px past its text.
 */
export function drawLabel(ctx: CanvasRenderingContext2D, label: Label) {
  ctx.font = label.font;
  const width = ctx.measureText(label.text).width + 2;
  const height = 16;
  const y =
    label.baseline === 'top'
      ? label.y - 1
      : label.baseline === 'middle'
        ? label.y - height / 2
        : label.y - height + 1;
  ctx.fillStyle = TL.bg;
  if (label.align === 'left') ctx.fillRect(label.x, y, width, height);
  else ctx.fillRect(label.x - width + 1, y, width + 3, height);
  ctx.fillStyle = label.color;
  ctx.textBaseline = label.baseline;
  ctx.textAlign = label.align;
  ctx.fillText(label.text, label.x, label.y);
  ctx.textAlign = 'left';
}

/** The pointer's line under the cursor readout: 1 px of --text-2 over the same span as the playhead. */
export function drawPointerLine(ctx: CanvasRenderingContext2D, x: number, y0: number, y1: number) {
  ctx.strokeStyle = TL.laneLabel;
  ctx.lineWidth = 1;
  ctx.setLineDash([]);
  ctx.beginPath();
  ctx.moveTo(Math.round(x) + 0.5, y0);
  ctx.lineTo(Math.round(x) + 0.5, y1);
  ctx.stroke();
}

/** The playhead: a --chart-playhead line in --text-1 from the first lane to the end of the words lane. */
export function drawCursorLine(ctx: CanvasRenderingContext2D, x: number, y0: number, y1: number) {
  ctx.strokeStyle = TL.cursor;
  ctx.lineWidth = STROKE.playhead;
  ctx.setLineDash([]);
  ctx.beginPath();
  ctx.moveTo(x, y0);
  ctx.lineTo(x, y1);
  ctx.stroke();
}
