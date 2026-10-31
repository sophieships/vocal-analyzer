/*
 * What the timeline paints, as functions of a canvas context and the geometry timeline.ts
 * resolves (STUDIO.md, Reading item 5; the 29 Oct 2026 frames): a lane's band strip with its
 * edge numbers, a contour, the words lane as words or as phrase blocks, the time axis and the
 * playhead line. Colours come from timeline-palette.ts; nothing here reads state.
 */
import { strokeBandLaneEdges } from '../components/band-lane';
import type { Grid } from './timeline-math';
import { STROKE, TL } from './timeline-palette';
import type { RowWord, TranscriptRow } from './transcript-rows-logic';

/** The canvas text face: the design system's sans (--va-font-sans). */
export const FONT = "'Atkinson Hyperlegible Next', system-ui, sans-serif";
export const LABEL_FONT = '500 13px ' + FONT;
export const AXIS_FONT = '12px ' + FONT;
export const WORD_FONT = '14px ' + FONT;

export interface Lane { y: number; h: number; label: string }
export interface View { start: number; end: number }
export type XOf = (time: number) => number;

/** The lane's name at its top-left, in the metric's hue. */
export function drawLaneLabel(ctx: CanvasRenderingContext2D, lane: Lane, color: string) {
  ctx.font = LABEL_FONT;
  ctx.fillStyle = color;
  ctx.textBaseline = 'top';
  ctx.textAlign = 'left';
  ctx.fillText(lane.label, 0, lane.y);
}

/** The words lane's name at its left in axis type; returns the x where the words may start. */
export function drawWordsLabel(ctx: CanvasRenderingContext2D, lane: Lane) {
  ctx.font = AXIS_FONT;
  ctx.fillStyle = TL.axisText;
  ctx.textBaseline = 'middle';
  ctx.textAlign = 'left';
  ctx.fillText(lane.label, 0, lane.y + lane.h / 2);
  return ctx.measureText(lane.label).width + 12;
}

/** `y` moved onto the device pixel grid so a 1 px line fills whole device pixels. */
function crisp(y: number, dpr: number) {
  const device = Math.round(y * dpr);
  return (device + (Math.round(dpr) % 2 ? 0.5 : 0)) / dpr;
}

/**
 * The band as a strip across the lane: the --band-lane fill between two hairlines on the pixel
 * grid, with the edge values at the right edge, above the high edge and below the low edge.
 */
export function drawBandStrip(ctx: CanvasRenderingContext2D, w: number, yHigh: number, yLow: number, labels: { high: string; low: string }, dpr = 1) {
  const top = crisp(yHigh, dpr), bottom = crisp(yLow, dpr);
  ctx.fillStyle = TL.band;
  ctx.fillRect(0, top, w, bottom - top);
  strokeBandLaneEdges(ctx, 0, w, top, bottom, TL.bandEdge);
  drawEdgeValues(ctx, w, top - 3, bottom + 3, labels);
}

/** Without a band the right edge names the highest value at the lane's top and the lowest at its foot. */
export function drawExtentValues(ctx: CanvasRenderingContext2D, w: number, lane: Lane, labels: { high: string; low: string }) {
  ctx.font = AXIS_FONT;
  ctx.fillStyle = TL.axisText;
  ctx.textAlign = 'right';
  ctx.textBaseline = 'top';
  ctx.fillText(labels.high, w - 4, lane.y);
  ctx.textBaseline = 'bottom';
  ctx.fillText(labels.low, w - 4, lane.y + lane.h);
  ctx.textAlign = 'left';
}

function drawEdgeValues(ctx: CanvasRenderingContext2D, w: number, yAbove: number, yBelow: number, labels: { high: string; low: string }) {
  ctx.font = AXIS_FONT;
  ctx.fillStyle = TL.axisText;
  ctx.textAlign = 'right';
  ctx.textBaseline = 'bottom';
  ctx.fillText(labels.high, w - 4, yAbove);
  ctx.textBaseline = 'top';
  ctx.fillText(labels.low, w - 4, yBelow);
  ctx.textAlign = 'left';
}

/**
 * A smoothed contour from a fixed grid: the visible buckets (padded one each side by the caller)
 * are translated and joined with quadratic curves, clipped to the lane.
 */
export function drawContour(
  ctx: CanvasRenderingContext2D, w: number, lane: Lane, grid: Grid, k0: number, k1: number,
  xOf: XOf, yOf: (value: number) => number, color: string,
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
  let prev: { x: number; y: number } | null = null;
  for (let k = k0; k <= k1; k++) {
    const v = grid.values[k];
    if (v == null) { prev = null; continue; }
    const x = xOf((k + 0.5) * grid.step), y = yOf(v);
    if (!prev) ctx.moveTo(x, y);
    else ctx.quadraticCurveTo(prev.x, prev.y, (prev.x + x) / 2, (prev.y + y) / 2);
    prev = { x, y };
  }
  ctx.stroke();
  ctx.restore();
}

/**
 * The words lane at a readable zoom: each word at its start time, a word that sat mostly outside
 * the band in the outside ink, the word being spoken on a --surface-2 box with --text-1 text.
 */
export function drawWords(ctx: CanvasRenderingContext2D, w: number, lane: Lane, rows: TranscriptRow[], view: View, cursor: number, xOf: XOf, reserved = 0) {
  ctx.font = WORD_FONT;
  ctx.textBaseline = 'middle';
  ctx.textAlign = 'left';
  const mid = lane.y + lane.h / 2;
  let lastEnd = reserved;
  for (const row of rows) {
    if (row.end < view.start) continue;
    if (row.start > view.end) break;
    for (const word of row.words) {
      if (word.end < view.start || word.start > view.end) continue;
      const x = Math.max(0, xOf(word.start));
      if (x < lastEnd) continue;
      const width = ctx.measureText(word.text).width;
      if (x + width > w) continue;
      const current = cursor >= word.start && cursor <= word.end;
      if (current) {
        ctx.fillStyle = TL.wordBg;
        ctx.fillRect(x - 4, lane.y, width + 8, lane.h);
      }
      ctx.fillStyle = current ? TL.wordCurrentText : word.outside ? TL.outside : TL.wordText;
      ctx.fillText(word.text, x, mid);
      lastEnd = x + width + 8;
    }
  }
}

/**
 * The words lane at a wide zoom: one block per phrase, its bottom part in the inside ink for the
 * share of its voiced time inside the band; the phrase being played is lit. A wordless stretch is
 * a short dash at mid-height, the first one in view labelled "No words".
 */
export function drawPhraseBlocks(ctx: CanvasRenderingContext2D, w: number, lane: Lane, rows: TranscriptRow[], view: View, cursor: number, xOf: XOf) {
  let labelled = false;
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
      if (!labelled) { ctx.fillText('No words', x1, lane.y + lane.h / 2 - 5); labelled = true; }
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

/** The time axis under the lanes: labels centred on their ticks, the last kept inside the canvas. */
export function drawTimeAxis(ctx: CanvasRenderingContext2D, w: number, y: number, ticks: Array<{ time: number; label: string }>, xOf: XOf) {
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
 * A lane name, at the canvas's left edge, drawn again on a --surface-0 patch when the playhead at
 * `x` crosses it, so the line does not strike the name through.
 */
export function clearLabel(ctx: CanvasRenderingContext2D, x: number, label: { text: string; y: number; font: string; color: string; baseline: 'top' | 'middle' }) {
  ctx.font = label.font;
  const width = ctx.measureText(label.text).width + 2;
  if (x > width + STROKE.playhead) return;
  const height = 16;
  ctx.fillStyle = TL.bg;
  ctx.fillRect(0, label.baseline === 'middle' ? label.y - height / 2 : label.y - 1, width, height);
  ctx.fillStyle = label.color;
  ctx.textBaseline = label.baseline;
  ctx.textAlign = 'left';
  ctx.fillText(label.text, 0, label.y);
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
