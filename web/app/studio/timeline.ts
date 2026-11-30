import type { AnalysisReport } from '../application/contracts';
import { place } from '../components/band-domain';
import type { Overflow } from '../components/band-domain';
import type { TimelineData, TargetBandView } from '../application/generated';
import { prefs, resonanceUnit } from '../prefs';
import { clock } from '../recordings-format';
import * as SL from '../settings-logic';
import * as D from './timeline-draw';
import * as M from './timeline-math';
import type { Series, Grid } from './timeline-math';
import { TL, refreshPalette } from './timeline-palette';
import * as V from './timeline-view';
import { canvasHeight, DESKTOP_LANES, LABEL_H, WORDS_H } from './reading-unit-logic';
import type { LaneLayout } from './reading-unit-logic';
import { mostlyOutside } from './transcript-rows-logic';
import type { TranscriptRow } from './transcript-rows-logic';

export type TimelineRanges = NonNullable<AnalysisReport['ranges']>;
type Sampled = { pitch: Grid; disp: Grid; dispCm: Grid } | null;
/** What the header shows for the view: the shortcut pressed (none after − or + left the Phrase view) and the caption. */
export interface ViewState {
  zoom: V.Zoom | null;
  caption: string;
  view: V.View;
}
/** The pointer over the lanes: where, when, and what the readout says there. */
export interface Hover {
  x: number;
  time: number;
  readout: V.Readout;
}

/**
 * Canvas timeline (STUDIO.md, Reading item 5; the 29 Oct 2026 frames): the pitch lane with the
 * person's band as a strip with its edge values, the resonance lane with none (its contour is the
 * F1–F3 spacing, which the whole-recording resonance band does not describe, #520), 2 px contours
 * smoothed once at load (timeline-math), the words lane for a take with transcript rows (words at a readable zoom, one block per phrase at a wide
 * one), the time axis and the playhead line. At Phrase the view fits the row being played and
 * turns to the next row as playback reaches it; otherwise it is a span of seconds kept around the
 * playhead (timeline-view.ts). Contours are resampled onto a fixed grid per span, so a pan only
 * translates points and never re-buckets. The header and the cursor readout are
 * timeline-section.ts; this class reports to them through onView and onHover.
 */
export class TimelineRenderer {
  canvas: HTMLCanvasElement;
  ctx: CanvasRenderingContext2D;
  data: TimelineData | null = null;
  ranges: TimelineRanges | null = null;
  targets: Record<string, TargetBandView | null> | null = null;
  dpr = 1;
  rows: TranscriptRow[] = [];
  /** Set while most of the take's words sat outside the band, when the words lane gives no word the outside ink, as the rows give none bold. */
  plainWords = false;
  duration = 0;
  pitchSeries: Series = [];
  dispersionSeries: Series = [];
  extents: { pitch: number[]; disp: number[] } = { pitch: [], disp: [] };
  sampled: Sampled = null;
  viewStart = 0;
  viewEnd = 0;
  span = V.PHRASE_SECONDS;
  /** Phrase is pressed: the view fits the row being played (the docked phone timeline keeps its 4 s span instead). */
  phrase = true;
  cursorTime = 0;
  tracks: Record<'pitch' | 'disp' | 'words', D.Lane>;
  totalHeight = 0;
  /** The lanes as the reading's unit last sized them. */
  lanes: LaneLayout = DESKTOP_LANES;
  compact = false;
  width = 0;
  /** The width time runs across: the canvas less the column of edge numbers at its right. */
  plotWidth = 0;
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
    this.tracks = {
      pitch: { y: 0, h: 0, label: 'Pitch' },
      disp: { y: 0, h: 0, label: SL.RESONANCE_F1_F3_NAME },
      words: { y: 0, h: WORDS_H, label: 'Words' },
    };
    this._layout(DESKTOP_LANES);
    this._setupInteraction();
  }

  /**
   * Loads a recording: its contours, its F1–F3 series (the report's resonance_f1_f3.series), the
   * reference ranges that set the lanes' scale and the person's bands, of which only the pitch band
   * is drawn. The words come through setRows.
   */
  setData(
    data: TimelineData,
    resonance: Series | null,
    ranges: TimelineRanges,
    targets?: Record<string, TargetBandView | null> | null
  ) {
    this.data = data;
    this.ranges = ranges;
    this.targets = targets || null;
    this.rows = [];
    this.plainWords = false;
    this._layout(this.lanes);
    const full = !this.phrase && this.span >= this.duration;
    this.duration = data.duration || 0;
    refreshPalette();
    const contours = M.smoothContours(data, resonance);
    this.pitchSeries = contours.pitch;
    this.dispersionSeries = contours.dispersion;
    this.extents = {
      pitch: M.seriesExtent(contours.pitch),
      disp: M.seriesExtent(contours.dispersion),
    };
    this.cursorTime = 0;
    this.span = this.phrase
      ? V.spanFor('phrase', this.duration, this.compact)
      : full
        ? this.duration
        : Math.min(this.span, this.duration);
    this._updateView();
    this._resize();
    this.render();
  }

  /**
   * The transcript rows the words lane, the caption and the readout read: the rows the transcript
   * shows, so the person's saved words appear here as soon as they are stored (TRANSCRIPT-EDITING.md).
   */
  setRows(rows: TranscriptRow[]) {
    const hadWords = this.rows.length > 0;
    this.rows = rows;
    this.plainWords = mostlyOutside(rows);
    // The words lane is drawn only for a take with rows; the canvas grows or shrinks with it.
    if (hadWords !== rows.length > 0) {
      this._layout(this.lanes);
      if (this.data) this._resize();
    }
    if (!this.data) return;
    // The Phrase view fits a row, so new rows can move it.
    this._updateView();
    // A pointer resting on the lanes reads the new words without moving.
    if (this.hover) this._setHover(this.hover.x);
    else this.render();
  }

  /** Stacks the lanes as the reading's unit sizes them (reading-unit.ts); repaints when it changed or the canvas is new to the screen. */
  setLayout(layout: LaneLayout) {
    const before = this.totalHeight + ':' + this.tracks.pitch.h + ':' + this.compact;
    const wasCompact = this.compact;
    this._layout(layout);
    if (!this.data) return;
    // The docked timeline's Phrase is a 4 s span; the reading's fits the row.
    if (wasCompact !== this.compact && this.phrase) {
      this.span = V.spanFor('phrase', this.duration, this.compact);
      this._updateView();
    }
    if (
      before !== this.totalHeight + ':' + this.tracks.pitch.h + ':' + this.compact ||
      this.width !== this.canvas.getBoundingClientRect().width
    ) {
      this._resize();
      this._notifyView();
      this.render();
    }
  }

  _layout(layout: LaneLayout) {
    const pitch = this.tracks.pitch,
      disp = this.tracks.disp,
      words = this.tracks.words;
    const hasWords = this.rows.length > 0;
    this.lanes = layout;
    this.compact = layout.compact;
    pitch.y = layout.compact ? 0 : LABEL_H;
    pitch.h = layout.pitch;
    disp.y = pitch.y + pitch.h + layout.gap;
    disp.h = layout.resonance;
    words.y = disp.y + disp.h + (hasWords ? layout.gap : 0);
    words.h = hasWords ? WORDS_H : 0;
    this.totalHeight = canvasHeight(layout, hasWords);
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
      dispCm: { step: disp.step, values: SL.vtlCmValues(disp.values) },
    };
  }

  setCursorTime(t: number) {
    this.cursorTime = t;
    this._updateView();
    this.render();
  }

  /** The Phrase or Full shortcut. */
  setZoomMode(mode: string) {
    this.phrase = mode !== 'full';
    this._setSpan(V.spanFor(this.phrase ? 'phrase' : 'full', this.duration, this.compact));
    return this.zoom();
  }

  /** One − (direction −1) or + (1) press: from the view in sight, so the Phrase view stops fitting rows. */
  zoomBy(direction: -1 | 1) {
    this.phrase = false;
    this._setSpan(V.zoomSpan(this.viewEnd - this.viewStart || this.span, direction, this.duration));
    return this.zoom();
  }

  /** The shortcut pressed: Full when the whole recording is in view, else Phrase while fitting rows, else none. */
  zoom(): V.Zoom | null {
    if (this.duration > 0 && this.viewEnd - this.viewStart >= this.duration) return 'full';
    return this.phrase ? 'phrase' : null;
  }

  _setSpan(span: number) {
    this.span = span;
    this._updateView();
    this._rebuildSampled();
    this.render();
  }

  onSeek(fn: (time: number) => void) {
    this._onSeek = fn;
  }
  onView(fn: (state: ViewState) => void) {
    this._onView = fn;
    this._notifyView();
  }
  onHover(fn: (hover: Hover | null) => void) {
    this._onHover = fn;
  }

  _updateView() {
    const fitted = this.phrase && !this.compact;
    const center =
      this.compact && this.phrase
        ? V.compactCenter(this.rows, this.cursorTime, this.span)
        : this.cursorTime;
    const view = fitted
      ? V.fitView(this.rows, this.cursorTime, this.duration)
      : V.viewFor(center, this.span, this.duration);
    this.viewStart = view.start;
    this.viewEnd = view.end;
    // A fitted view's length changes from row to row; the contour grid follows it.
    if (fitted && Math.abs(view.end - view.start - this.span) > 1e-9) {
      this.span = view.end - view.start;
      this._rebuildSampled();
    }
    this._notifyView();
  }

  _notifyView() {
    if (!this._onView || !this.data) return;
    const view = { start: this.viewStart, end: this.viewEnd };
    this._onView({
      zoom: this.zoom(),
      view,
      caption: V.caption(
        this.rows,
        this.cursorTime,
        view,
        this.duration,
        (s) => clock(s) ?? '0:00',
        this.compact,
        this.phrase && !this.compact
      ),
    });
  }

  _resize() {
    const dpr = (this.dpr = window.devicePixelRatio || 1);
    const rect = this.canvas.getBoundingClientRect();
    this.width = rect.width;
    this.canvas.width = rect.width * dpr;
    this.canvas.height = this.totalHeight * dpr;
    this.canvas.style.height = this.totalHeight + 'px';
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this._rebuildSampled();
  }

  // Time runs across the plot, the canvas less the edge numbers' column (render).
  _timeToX(t: number) {
    const d = this.viewEnd - this.viewStart;
    if (d <= 0 || this.plotWidth <= 0) return 0;
    return ((t - this.viewStart) / d) * this.plotWidth;
  }
  _xToTime(x: number) {
    const d = this.viewEnd - this.viewStart;
    if (d <= 0 || this.plotWidth <= 0) return this.viewStart;
    return this.viewStart + Math.max(0, Math.min(1, x / this.plotWidth)) * d;
  }

  /** The visible slice of a fixed grid, padded one bucket each side so strokes run off the edges. */
  _visibleBuckets(step: number, length: number) {
    return {
      k0: Math.max(0, Math.floor(this.viewStart / step) - 1),
      k1: Math.min(length - 1, Math.floor(this.viewEnd / step) + 1),
    };
  }

  /** The band a lane shades: the person's resolved band, or none. */
  _laneBand(band: TargetBandView | null | undefined) {
    return band && band.low != null && band.high != null
      ? { low: band.low, high: band.high }
      : null;
  }

  /** The resonance value in the unit shown: "1319 Hz", or "13.3 cm" when Settings says cm. */
  resonanceText(hz: number) {
    return resonanceUnit() === 'vtl_cm'
      ? (SL.vtlCm(hz) ?? 0).toFixed(1) + ' cm'
      : Math.round(hz) + ' Hz';
  }

  render() {
    if (!this.data) return;
    const ctx = this.ctx,
      w = this.width;
    if (w <= 0 || this.viewEnd - this.viewStart <= 0) return;
    ctx.fillStyle = TL.bg;
    ctx.fillRect(0, 0, w, this.totalHeight);
    const grids = this.sampled;
    const cm = resonanceUnit() === 'vtl_cm';
    const pitch = this._drawScale(
      this.tracks.pitch,
      TL.pitch,
      this.extents.pitch,
      this._laneBand(this.targets?.pitch),
      (v) => Math.round(v) + ' Hz'
    );
    // The resonance lane draws no band: the whole-recording band does not describe its F1–F3
    // spacing (docs/science/resonance-estimators.md), so the lane scales to the values drawn.
    // In cm the extent inverts (a longer tract is a lower dispersion), so it is re-sorted.
    const disp = this._drawScale(
      this.tracks.disp,
      TL.disp,
      cm ? this.extents.disp.map((v) => SL.vtlCm(v)!).sort((a, b) => a - b) : this.extents.disp,
      null,
      cm ? (v) => v.toFixed(1) + ' cm' : (v) => Math.round(v) + ' Hz'
    );
    const labels = [...pitch.labels, ...disp.labels];
    // The edge numbers stand in a column at the right edge, and what runs in time (the contours,
    // the words, the time axis and the playhead) stops short of it, so no line runs under a number.
    const plot = (this.plotWidth = w - D.edgeColumn(ctx, labels));
    this._drawContour(this.tracks.pitch, grids?.pitch ?? null, pitch.at, TL.pitch);
    this._drawContour(
      this.tracks.disp,
      grids ? (cm ? grids.dispCm : grids.disp) : null,
      disp.at,
      TL.disp
    );
    const view = { start: this.viewStart, end: this.viewEnd };
    // A take with no transcript has no words lane (_layout).
    if (this.rows.length && plot / (view.end - view.start) >= V.WORDS_PX_PER_SECOND) {
      const first = D.drawWords(
        ctx,
        plot,
        this.tracks.words,
        this.rows,
        view,
        this.cursorTime,
        (t) => this._timeToX(t),
        this.plainWords
      );
      const name = D.wordsLabel(ctx, this.tracks.words, first);
      if (name) labels.push(name);
    } else if (this.rows.length)
      D.drawPhraseBlocks(ctx, plot, this.tracks.words, this.rows, view, this.cursorTime, (t) =>
        this._timeToX(t)
      );
    D.drawTimeAxis(
      ctx,
      plot,
      this.totalHeight - 2,
      M.timeTicks(this.viewStart, this.viewEnd, plot),
      (t) => this._timeToX(t)
    );
    const top = this.tracks.pitch.y,
      bottom = this.tracks.words.y + this.tracks.words.h;
    if (this.hover) D.drawPointerLine(ctx, this.hover.x, top, bottom);
    if (this.cursorTime >= this.viewStart && this.cursorTime <= this.viewEnd)
      D.drawCursorLine(ctx, this._timeToX(this.cursorTime), top, bottom);
    for (const label of labels) D.drawLabel(ctx, label);
  }

  // The value axis is the band-scale's scale rule (D10); a value beyond it draws at the lane's edge, dashed.
  // Draws the lane's band strip; returns the lane's name and edge numbers, which render() draws over
  // everything else, and the value-to-y map its contour takes (null with nothing to scale to).
  _drawScale(
    lane: D.Lane,
    color: string,
    extent: number[],
    band: { low: number; high: number } | null,
    label: (value: number) => string
  ) {
    const w = this.width;
    const labels = [D.laneLabel(lane, color)];
    const domain = V.laneDomain(band, extent);
    if (!domain) return { labels, at: null };
    const at = (v: number) => {
      const p = place(v, domain);
      return { y: lane.y + lane.h - p.fraction * lane.h, overflow: p.overflow };
    };
    labels.push(
      ...(band
        ? D.drawBandStrip(
            this.ctx,
            w,
            at(band.high).y,
            at(band.low).y,
            { high: label(band.high), low: label(band.low) },
            this.dpr
          )
        : D.extentLabels(w, lane, { high: label(extent[1]), low: label(extent[0]) }))
    );
    return { labels, at };
  }

  _drawContour(
    lane: D.Lane,
    grid: Grid | null,
    at: ((value: number) => { y: number; overflow: Overflow }) | null,
    color: string
  ) {
    if (!at || !grid || !(grid.step > 0) || !grid.values.length) return;
    const vis = this._visibleBuckets(grid.step, grid.values.length);
    D.drawContour(
      this.ctx,
      this.plotWidth,
      lane,
      grid,
      vis.k0,
      vis.k1,
      (t) => this._timeToX(t),
      at,
      color
    );
  }

  _setHover(x: number | null) {
    if (x == null || !this.data) this.hover = null;
    else {
      const time = this._xToTime(x);
      this.hover = {
        x,
        time,
        readout: V.readoutAt(
          time,
          this.rows,
          this.pitchSeries,
          this.dispersionSeries,
          this.targets?.pitch,
          (hz) => this.resonanceText(hz)
        ),
      };
    }
    this.render();
    this._onHover?.(this.hover);
  }

  _setupInteraction() {
    const xOf = (e: MouseEvent) => e.clientX - this.canvas.getBoundingClientRect().left;
    this.canvas.addEventListener('click', (e) => {
      if (this._onSeek) this._onSeek(this._xToTime(xOf(e)));
    });
    this.canvas.addEventListener('pointermove', (e) => this._setHover(xOf(e)));
    this.canvas.addEventListener('pointerleave', () => this._setHover(null));
    // A drag-resize fires `resize` dozens of times a second; one rebuild and repaint per frame.
    const raf =
      typeof window.requestAnimationFrame === 'function'
        ? window.requestAnimationFrame.bind(window)
        : (cb: () => void) => setTimeout(cb, 16);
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
    window.addEventListener('va-theme-change', () => {
      refreshPalette();
      if (this.data) this.render();
    });
    prefs.subscribe(() => {
      if (this.data) this.render();
    });
  }
}
