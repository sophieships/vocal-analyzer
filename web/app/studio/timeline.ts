import type { AnalysisReport } from '../application/contracts';
import type { TimelineData, TargetBandView } from '../application/generated';
import { prefs, resonanceUnit } from '../prefs';
import { clock } from '../recordings-format';
import * as SL from '../settings-logic';
import * as D from './timeline-draw';
import * as M from './timeline-math';
import type { Series, Grid, ReferenceRange } from './timeline-math';
import { TL, refreshPalette } from './timeline-palette';
import * as V from './timeline-view';
import type { TranscriptRow } from './transcript-rows-logic';

export type TimelineRanges = NonNullable<AnalysisReport['ranges']>;
type Sampled = { pitch: Grid; disp: Grid; dispCm: Grid } | null;
/** The heights of the two contour lanes in px; the words lane and the axis are fixed. */
export interface LaneHeights { pitch: number; resonance: number }
/** What the header shows for the view: the shortcut pressed and the caption. */
export interface ViewState { zoom: V.Zoom; caption: string; view: V.View }
/** The pointer over the lanes: where, when, and what the readout says there. */
export interface Hover { x: number; time: number; readout: V.Readout }

export const DEFAULT_LANES: LaneHeights = { pitch: 150, resonance: 110 };
const WORDS_H = 28;
const LABEL_H = 20;
const GAP = 36;
const AXIS_H = 22;

/**
 * Canvas timeline (STUDIO.md, Reading item 4; the 29 Oct 2026 frames): the pitch and resonance
 * lanes with the person's band as a strip with its edge values, 2 px contours smoothed once at
 * load (timeline-math), the words lane (words at a readable zoom, one block per phrase at a wide
 * one), the time axis and the playhead line. The view is a span of seconds kept around the
 * playhead (timeline-view.ts); contours are resampled onto a fixed grid per span, so a pan only
 * translates points and never re-buckets. The header and the cursor readout are
 * timeline-section.ts; this class reports to them through onView and onHover.
 */
export class TimelineRenderer {
  canvas: HTMLCanvasElement;
  ctx: CanvasRenderingContext2D;
  data: TimelineData | null = null;
  ranges: TimelineRanges | null = null;
  targets: Record<string, TargetBandView | null> | null = null;
  rows: TranscriptRow[] = [];
  duration = 0;
  pitchSeries: Series = [];
  dispersionSeries: Series = [];
  extents: { pitch: number[]; disp: number[] } = { pitch: [], disp: [] };
  sampled: Sampled = null;
  viewStart = 0;
  viewEnd = 0;
  span = V.PHRASE_SECONDS;
  cursorTime = 0;
  tracks: Record<'pitch' | 'disp' | 'words', D.Lane>;
  totalHeight = 0;
  width = 0;
  hover: Hover | null = null;
  _onSeek: ((time: number) => void) | null = null;
  _onView: ((state: ViewState) => void) | null = null;
  _onHover: ((hover: Hover | null) => void) | null = null;
  _resizePending = false;

  constructor(canvas: HTMLCanvasElement) {
    this.canvas = canvas;
    const context = canvas.getContext('2d');
    if (!context) throw new Error('Timeline requires a 2D canvas context');
    this.ctx = context;
    this.tracks = { pitch: { y: 0, h: 0, label: 'Pitch' }, disp: { y: 0, h: 0, label: 'Resonance' }, words: { y: 0, h: WORDS_H, label: 'Words' } };
    this._layout(DEFAULT_LANES);
    this._setupInteraction();
  }

  /** Loads a recording: its contours, the reference ranges that set the lanes' scale, the person's bands and the transcript rows. */
  setData(data: TimelineData, ranges: TimelineRanges, targets?: Record<string, TargetBandView | null> | null, rows: TranscriptRow[] = []) {
    this.data = data;
    this.ranges = ranges;
    this.targets = targets || null;
    this.rows = rows;
    this.duration = data.duration || 0;
    refreshPalette();
    const contours = M.smoothContours(data);
    this.pitchSeries = contours.pitch;
    this.dispersionSeries = contours.dispersion;
    this.extents = { pitch: M.seriesExtent(contours.pitch), disp: M.seriesExtent(contours.dispersion) };
    this.cursorTime = 0;
    this.span = V.spanFor(V.zoomOf(this.span, this.duration), this.duration);
    this._updateView();
    this._resize();
    this.render();
  }

  /** Sizes the contour lanes, as the desktop unit does when the window is short. */
  setLaneHeights(heights: LaneHeights) {
    this._layout(heights);
    if (this.data) { this._resize(); this.render(); }
  }

  _layout(heights: LaneHeights) {
    const pitch = this.tracks.pitch, disp = this.tracks.disp, words = this.tracks.words;
    pitch.y = LABEL_H; pitch.h = heights.pitch;
    disp.y = pitch.y + pitch.h + GAP; disp.h = heights.resonance;
    words.y = disp.y + disp.h + GAP;
    this.totalHeight = words.y + words.h + AXIS_H;
  }

  // One grid set for the current span, anchored at t = 0: a pan is a pure x-translation of
  // fixed points (sampling against the sliding window made the contours shimmer).
  _rebuildSampled() {
    this.sampled = null;
    if (!this.data || !(this.width > 0) || !(this.span > 0)) return;
    const step = this.span / M.bucketCount(this.width);
    const disp = M.resampleToGrid(this.dispersionSeries, step);
    this.sampled = {
      pitch: M.resampleToGrid(this.pitchSeries, step),
      disp,
      dispCm: { step: disp.step, values: disp.values.map(v => (v == null ? null : SL.vtlCm(v))) },
    };
  }

  setCursorTime(t: number) {
    this.cursorTime = t;
    this._updateView();
    this.render();
  }

  /** The Phrase or Full shortcut. */
  setZoomMode(mode: string) {
    this._setSpan(V.spanFor(mode === 'full' ? 'full' : 'phrase', this.duration));
    return this.zoom();
  }

  /** One − (direction −1) or + (1) press. */
  zoomBy(direction: -1 | 1) {
    this._setSpan(V.zoomSpan(this.span, direction, this.duration));
    return this.zoom();
  }

  zoom() { return V.zoomOf(this.span, this.duration); }

  _setSpan(span: number) {
    this.span = span;
    this._rebuildSampled();
    this._updateView();
    this.render();
  }

  onSeek(fn: (time: number) => void) { this._onSeek = fn; }
  onView(fn: (state: ViewState) => void) { this._onView = fn; this._notifyView(); }
  onHover(fn: (hover: Hover | null) => void) { this._onHover = fn; }

  _updateView() {
    const view = V.viewFor(this.cursorTime, this.span, this.duration);
    this.viewStart = view.start;
    this.viewEnd = view.end;
    this._notifyView();
  }

  _notifyView() {
    if (!this._onView || !this.data) return;
    const view = { start: this.viewStart, end: this.viewEnd };
    this._onView({ zoom: this.zoom(), view, caption: V.caption(this.rows, this.cursorTime, view, this.duration, s => clock(s) ?? '0:00') });
  }

  _resize() {
    const dpr = window.devicePixelRatio || 1;
    const rect = this.canvas.getBoundingClientRect();
    this.width = rect.width;
    this.canvas.width = rect.width * dpr;
    this.canvas.height = this.totalHeight * dpr;
    this.canvas.style.height = this.totalHeight + 'px';
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this._rebuildSampled();
  }

  _timeToX(t: number) {
    const d = this.viewEnd - this.viewStart;
    if (d <= 0 || this.width <= 0) return 0;
    return ((t - this.viewStart) / d) * this.width;
  }
  _xToTime(x: number) {
    const d = this.viewEnd - this.viewStart;
    if (d <= 0 || this.width <= 0) return this.viewStart;
    return this.viewStart + Math.max(0, Math.min(1, x / this.width)) * d;
  }

  /** The visible slice of a fixed grid, padded one bucket each side so strokes run off the edges. */
  _visibleBuckets(step: number, length: number) {
    return { k0: Math.max(0, Math.floor(this.viewStart / step) - 1), k1: Math.min(length - 1, Math.floor(this.viewEnd / step) + 1) };
  }

  /** The band a lane shades: the person's resolved band, or none. */
  _laneBand(band: TargetBandView | null | undefined) {
    return band && band.low != null && band.high != null ? { low: band.low, high: band.high } : null;
  }

  /** The resonance value in the unit shown: "1319 Hz", or "13.3 cm" when Settings says cm. */
  resonanceText(hz: number) {
    return resonanceUnit() === 'vtl_cm' ? (SL.vtlCm(hz) ?? 0).toFixed(1) + ' cm' : Math.round(hz) + ' Hz';
  }

  render() {
    if (!this.data) return;
    const ctx = this.ctx, w = this.width;
    if (w <= 0 || this.viewEnd - this.viewStart <= 0) return;
    ctx.fillStyle = TL.bg;
    ctx.fillRect(0, 0, w, this.totalHeight);
    const grids = this.sampled;
    const cm = resonanceUnit() === 'vtl_cm';
    const dispRange = this.ranges?.formant_dispersion ?? null;
    const dispBand = this._laneBand(this.targets?.resonance);
    this._drawLane(this.tracks.pitch, grids?.pitch ?? null, this.ranges?.pitch ?? null, TL.pitch, this.extents.pitch,
      this._laneBand(this.targets?.pitch), v => Math.round(v) + ' Hz');
    this._drawLane(this.tracks.disp, grids ? (cm ? grids.dispCm : grids.disp) : null, cm ? rangeInCm(dispRange) : dispRange, TL.disp,
      cm ? this.extents.disp.map(v => SL.vtlCm(v)!) : this.extents.disp,
      cm && dispBand ? { low: SL.vtlCm(dispBand.high)!, high: SL.vtlCm(dispBand.low)! } : dispBand,
      cm ? v => v.toFixed(1) + ' cm' : v => Math.round(v) + ' Hz');
    const view = { start: this.viewStart, end: this.viewEnd };
    if (w / (view.end - view.start) >= V.WORDS_PX_PER_SECOND) D.drawWords(ctx, w, this.tracks.words, this.rows, view, this.cursorTime, t => this._timeToX(t));
    else D.drawPhraseBlocks(ctx, w, this.tracks.words, this.rows, view, this.cursorTime, t => this._timeToX(t));
    D.drawTimeAxis(ctx, w, this.totalHeight - 2, M.timeTicks(this.viewStart, this.viewEnd, w), t => this._timeToX(t));
    if (this.cursorTime >= this.viewStart && this.cursorTime <= this.viewEnd) {
      D.drawCursorLine(ctx, this._timeToX(this.cursorTime), this.tracks.pitch.y, this.tracks.words.y + this.tracks.words.h);
    }
  }

  _drawLane(lane: D.Lane, grid: Grid | null, range: ReferenceRange | null, color: string, extent: number[],
    band: { low: number; high: number } | null, label: (value: number) => string) {
    const ctx = this.ctx, w = this.width;
    D.drawLaneLabel(ctx, lane, color);
    if (!range) return;
    const bounds = M.laneBounds(extent, range, band)!;
    const yOf = (v: number) => lane.y + lane.h - ((v - bounds.low) / (bounds.high - bounds.low)) * lane.h;
    if (band) D.drawBandStrip(ctx, w, yOf(band.high), yOf(band.low), { high: label(band.high), low: label(band.low) });
    if (!grid || !(grid.step > 0) || !grid.values.length) return;
    const vis = this._visibleBuckets(grid.step, grid.values.length);
    D.drawContour(ctx, w, lane, grid, vis.k0, vis.k1, t => this._timeToX(t), yOf, color);
  }

  _setHover(x: number | null) {
    if (x == null || !this.data) this.hover = null;
    else {
      const time = this._xToTime(x);
      this.hover = { x, time, readout: V.readoutAt(time, this.rows, this.pitchSeries, this.dispersionSeries, this.targets?.pitch, hz => this.resonanceText(hz)) };
    }
    this._onHover?.(this.hover);
  }

  _setupInteraction() {
    const xOf = (e: MouseEvent) => e.clientX - this.canvas.getBoundingClientRect().left;
    this.canvas.addEventListener('click', e => { if (this._onSeek) this._onSeek(this._xToTime(xOf(e))); });
    this.canvas.addEventListener('pointermove', e => this._setHover(xOf(e)));
    this.canvas.addEventListener('pointerleave', () => this._setHover(null));
    // A drag-resize fires `resize` dozens of times a second; one rebuild and repaint per frame.
    const raf = typeof window.requestAnimationFrame === 'function' ? window.requestAnimationFrame.bind(window) : (cb: () => void) => setTimeout(cb, 16);
    window.addEventListener('resize', () => {
      if (!this.data || this._resizePending) return;
      this._resizePending = true;
      raf(() => {
        this._resizePending = false;
        if (!this.data) return;
        this._resize();
        this.render();
      });
    });
    // Theme toggles repaint with the new tokens; a resonance-unit flip redraws the lane in Hz or cm.
    window.addEventListener('va-theme-change', () => { refreshPalette(); if (this.data) this.render(); });
    prefs.subscribe(() => { if (this.data) this.render(); });
  }
}

// The dispersion reference range as vocal-tract lengths, so the cm lane keeps the Hz lane's scale rule.
function rangeInCm(range: ReferenceRange | null): ReferenceRange | null {
  if (!range) return null;
  return Object.assign({}, range, {
    masculine: SL.resonanceBand(range.masculine, 'vtl_cm'),
    androgynous: SL.resonanceBand(range.androgynous, 'vtl_cm'),
    feminine: SL.resonanceBand(range.feminine, 'vtl_cm'),
    unit: 'cm',
  }) as ReferenceRange;
}
