import type { AnalysisReport } from '../application/contracts';
import type { TimelineData, TargetBandView } from '../application/generated';
import { genderPrefs } from '../gender-prefs';
import { resonanceUnit } from '../prefs';
import * as SL from '../settings-logic';
import * as M from './timeline-math';
import type { Series, Grid, Envelope, ReferenceRange } from './timeline-math';
export type TimelineRanges = NonNullable<AnalysisReport["ranges"]>;
type Lane = {y: number; h: number; label: string};
type Sampled = Partial<Record<'phrase' | 'full', {pitch: Grid; disp: Grid; dispCm: Grid; wave: Envelope}>>;
/**
 * Canvas timeline — the legible redesign.
 *
 * Two smoothed, downsampled contour lanes over the recording: PITCH (F0) and
 * RESONANCE (F1-F3 spacing in Hz, or the vocal-tract length it implies in cm
 * when Settings' resonance unit is cm). Each lane has a real axis in the
 * left margin and a shaded band — the user's resolved target band when the
 * payload carries one, else the feminine reference band. A thin waveform sits
 * on top and word labels at the bottom; an amber playhead (triangle marker +
 * line) tracks playback and the canvas is click-to-seek.
 *
 * Default zoom is Phrase — a window that follows the playhead so a 5-minute
 * file stays legible; "Full" is a toggle (setZoomMode). Contours are smoothed
 * in the time domain once at load (moving median + short-gap bridging via
 * timeline-math, so phrases read as single strokes), then resampled once —
 * per zoom mode, ~one point per SMOOTH.pxPerBucket px — onto fixed
 * absolute-time grids (_rebuildSampled). Each frame only slices the visible
 * buckets and translates them, so rendering stays cheap on long recordings
 * and panning never re-buckets (re-bucketing per frame made phrase mode
 * flicker; decision #3: canvas downsample/smooth + axis overlay).
 *
 * The dispersion contour is derived in the client from the per-frame formant
 * tracks ((F3-F1)/2 with all three formants required). This descriptive proxy
 * differs from whole-recording F1-F4 OLS and has no population or target bands.
 */

// Theme palette. The values below are the dark-theme fallbacks (canvas can't
// read `var()` directly); refreshPalette() re-resolves every entry from the
// live design tokens so the canvas follows data-theme like the rest of the
// page instead of staying pinned dark inside the light theme.
export const TL = {
  bg: "#0E1014",
  grid: "rgba(125,134,153,0.18)",
  axisText: "#7D8699", // keep in sync with --fog-2 (dark) in tokens.css
  laneLabel: "#9AA1B1",
  cursor: "#F2B33D", // amber playhead (prototype) — red read as an error state
  pitch: "#F2B33D",
  disp: "#3FD8A4", // mint — the on-target colour, not the waveform's azure
  takeA: "#F2B33D",
  takeB: "#5AA0E6",
  band: "rgba(63,216,164,0.10)",
  bandEdge: "rgba(63,216,164,0.40)",
  bandText: "#4FE0AE", // keep in sync with --mint-ink (dark)
  wave: "rgba(90,160,230,0.30)",
  wordBg: "rgba(242,179,61,0.08)",
  wordBorder: "rgba(242,179,61,0.20)",
  wordText: "#9AA1B1",
};

// "#rgb"/"#rrggbb" -> "rgba(r,g,b,a)"; null for anything else. A fast path for
// resolveTokenRgba (the common case — the committed tokens are plain hex); any
// other format falls through to the getComputedStyle normalization below.
export function hexToRgba(hex: string | null, alpha: number) {
  var m = String(hex || "").trim().match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/i);
  if (!m) return null;
  var h = m[1];
  if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
  var n = parseInt(h, 16);
  return "rgba(" + ((n >> 16) & 255) + "," + ((n >> 8) & 255) + "," + (n & 255) + "," + alpha + ")";
}

// Parse a computed CSS colour string ("rgb(r, g, b)" / "rgba(r, g, b, a)", also
// the space/slash form "rgb(r g b / a)") into {r, g, b, a}; null when it isn't
// an rgb()/rgba() string. getComputedStyle normalizes every colour format
// (named, oklch(), color-mix()) to one of these, so this is all the parsing
// resolveTokenRgba needs. Pure: node-tested.
export function parseRgb(str: string | null) {
  var m = String(str || "").trim().match(/^rgba?\(([^)]+)\)$/i);
  if (!m) return null;
  var parts = m[1].replace(/\//g, " ").split(/[\s,]+/).filter(Boolean);
  if (parts.length < 3) return null;
  var r = parseFloat(parts[0]), g = parseFloat(parts[1]), b = parseFloat(parts[2]);
  if (isNaN(r) || isNaN(g) || isNaN(b)) return null;
  var a = parts.length >= 4 ? parseFloat(parts[3]) : 1;
  if (isNaN(a)) a = 1;
  return { r: Math.round(r), g: Math.round(g), b: Math.round(b), a: a };
}

// A colour no real design token ever resolves to. We prime the probe with it
// before assigning the token value: a real browser silently REJECTS an invalid
// `style.color = value` assignment (leaving the probe's inherited/prior colour),
// so getComputedStyle would then hand back a valid rgb() of the WRONG colour and
// we'd paint it. If the sentinel survives the assignment, the browser rejected
// the value — the token is unresolvable, not "inherited-and-fine".
var TOKEN_PROBE_SENTINEL = "rgb(1, 2, 3)";

// Resolve a token value (any CSS colour) to "rgba(r,g,b,a)" at the given alpha,
// composing any alpha the token itself carries. The hex fast path covers the
// committed tokens; anything else (oklch(), color-mix(), a named colour) is
// normalized to rgb()/rgba() by getComputedStyle on a throwaway element. Null
// when the value is empty or unresolvable — the caller warns and keeps the
// fallback instead of silently painting the dark palette into a light theme.
export function resolveTokenRgba(value: string | null, alpha: number) {
  if (value == null || value === "") return null;
  var fast = hexToRgba(value, alpha);
  if (fast) return fast;
  if (typeof document === "undefined" || typeof document.createElement !== "function") return null;
  var host = document.body || document.documentElement;
  if (!host || typeof host.appendChild !== "function") return null;
  var probe = document.createElement("span");
  probe.style.color = TOKEN_PROBE_SENTINEL; // detect a rejected assignment (below)
  probe.style.color = value;
  host.appendChild(probe);
  var computed = (window.getComputedStyle(probe).color || "");
  host.removeChild(probe);
  var c = parseRgb(computed);
  if (!c) return null;
  // The assignment was rejected — the probe still carries the sentinel, so
  // `value` never took. Treat as unresolvable (the caller warns + keeps the
  // fallback) rather than painting the sentinel or an inherited colour.
  if (c.r === 1 && c.g === 2 && c.b === 3) return null;
  // A paint colour that resolves to fully transparent (e.g. the token computes
  // to `transparent` / rgba(0,0,0,0)) is a bug, not a success — an invisible
  // lane band/edge. Treat it as unresolvable too so the visible fallback holds.
  if (c.a === 0) return null;
  return "rgba(" + c.r + "," + c.g + "," + c.b + "," + alpha * c.a + ")";
}

// One warn per broken token name across the process. refreshPalette re-runs on
// every theme toggle AND every prefs-driven repaint (Settings changes), so a
// persistently unresolvable token would otherwise re-warn on each — dedupe it
// to a single breadcrumb.
var warnedTokens = (typeof Set === "function") ? new Set() : null;

// Re-resolve the canvas palette from the live tokens (tokens.css). Solid
// entries map 1:1 to a custom property; translucent ones derive from a token
// plus a fixed alpha. Any unreadable token keeps its current value.
export function refreshPalette() {
  if (typeof document === "undefined" || typeof window.getComputedStyle !== "function") return;
  var cs = window.getComputedStyle(document.documentElement);
  function token(name: string) {
    var v = (cs.getPropertyValue(name) || "").trim();
    return v || null;
  }
  var solid: Partial<Record<keyof typeof TL, string>> = {
    bg: "--ink",
    axisText: "--fog-2",
    laneLabel: "--fog",
    cursor: "--amber-fill",
    pitch: "--amber-ink",
    disp: "--mint",
    takeA: "--amber-ink",
    takeB: "--azure",
    bandText: "--mint-ink",
    wordText: "--fog",
  };
  (Object.keys(solid) as Array<keyof typeof TL>).forEach(function (key) {
    var v = token(solid[key]!);
    if (v) TL[key] = v;
  });
  var translucent: Partial<Record<keyof typeof TL, [string, number]>> = {
    grid: ["--fog-2", 0.18],
    band: ["--mint", 0.1],
    bandEdge: ["--mint", 0.4],
    wave: ["--azure", 0.3],
    wordBg: ["--amber-fill", 0.08],
    wordBorder: ["--amber-fill", 0.2],
  };
  (Object.keys(translucent) as Array<keyof typeof TL>).forEach(function (key) {
    var tokenName = translucent[key]![0];
    var raw = token(tokenName);
    var v = resolveTokenRgba(raw, translucent[key]![1]);
    if (v) {
      TL[key] = v;
    } else if (raw && !(warnedTokens && warnedTokens.has(tokenName))) {
      // A token that IS present but doesn't resolve (an unparseable colour, or
      // one that computes to fully transparent) used to silently keep the dark
      // fallback, stranding a mixed-theme canvas with no signal — leave a
      // breadcrumb instead (the fallback still holds, so the canvas draws), once
      // per token so a Settings-driven refresh storm doesn't spam it. An ABSENT
      // token (empty value — e.g. no stylesheet in a test context) stays silent;
      // the drift test guards a genuinely dropped token, so a warn here would
      // just be noise.
      if (warnedTokens) warnedTokens.add(tokenName);
      console.warn(
        "timeline palette: token " + tokenName + ' ("' + raw + '") did not '
        + "resolve to a colour; keeping the fallback " + TL[key]
      );
    }
  });
}

// Pure axis-label layout: place tick labels in priority order (first wins),
// hiding any later label whose y-position lands within `minGap` px of an
// already-placed one. Stops the 9px Hz labels stacking on top of each other
// when band boundaries sit close together (UX review V1).
export function layoutAxisLabels(values: number[], scaleY: (value: number) => number, minGap: number) {
  var placedYs: number[] = [];
  return (values || []).map(function (v) {
    var y = scaleY(v);
    var collides = placedYs.some(function (py) { return Math.abs(py - y) < minGap; });
    if (!collides) placedYs.push(y);
    return { value: v, y: y, show: !collides };
  });
}

// The dispersion reference range as vocal-tract lengths. The range only sets
// the resonance lane's scale, so each band converts through the shared helper.
function rangeInCm(range: ReferenceRange | null): ReferenceRange | null {
  if (!range) return null;
  return Object.assign({}, range, {
    masculine: SL.resonanceBand(range.masculine, "vtl_cm"),
    androgynous: SL.resonanceBand(range.androgynous, "vtl_cm"),
    feminine: SL.resonanceBand(range.feminine, "vtl_cm"),
    unit: "cm",
  }) as ReferenceRange;
}

export class TimelineRenderer {
  static layoutAxisLabels = layoutAxisLabels;
  static refreshPalette = refreshPalette;
  static hexToRgba = hexToRgba;
  static parseRgb = parseRgb;
  static resolveTokenRgba = resolveTokenRgba;
  static TL = TL;
  canvas: HTMLCanvasElement;
  ctx: CanvasRenderingContext2D;
  data: TimelineData | null;
  ranges: TimelineRanges | null;
  targets: Record<string, TargetBandView | null> | null = null;
  duration: number;
  dispersionSeries: Series;
  pitchSeries: Series = [];
  extents: {pitch: number[]; disp: number[]} = {pitch: [], disp: []};
  sampled: Sampled | null;
  viewStart: number;
  viewEnd: number;
  cursorTime: number;
  zoomMode: 'phrase' | 'full';
  PHRASE_SECONDS: number;
  tracks: Record<'waveform' | 'pitch' | 'disp' | 'words', Lane>;
  totalHeight: number;
  plotX0: number;
  width = 0;
  _onSeek: ((time: number) => void) | null;
  _resizePending = false;
  constructor(canvas: HTMLCanvasElement) {
    this.canvas = canvas;
    const context = canvas.getContext("2d");
    if (!context) throw new Error("Timeline requires a 2D canvas context");
    this.ctx = context;
    this.data = null;
    this.ranges = null;
    this.duration = 0;
    this.dispersionSeries = [];
    this.sampled = null; // per-mode fixed-grid samples (see _rebuildSampled)

    this.viewStart = 0;
    this.viewEnd = 0;
    this.cursorTime = 0;

    this.zoomMode = "phrase"; // decision #11: Phrase is the default; Full toggles
    this.PHRASE_SECONDS = 12;

    this.tracks = {
      waveform: { y: 4, h: 40, label: "WAVEFORM" },
      pitch: { y: 56, h: 92, label: "PITCH · Hz" },
      disp: { y: 164, h: 92, label: "RESONANCE · F1–F3 spacing (Hz)" },
      words: { y: 268, h: 28, label: "WORDS" },
    };
    this.totalHeight = 304;
    // Left gutter for Hz tick labels (prototype): the axis reads in the
    // margin instead of floating over the contour at the right edge.
    this.plotX0 = 50;

    this._onSeek = null;
    this._setupInteraction();
  }

  setData(data: TimelineData, ranges: TimelineRanges, targets?: Record<string, TargetBandView | null> | null) {
    this.data = data;
    this.ranges = ranges;
    // The user's resolved target bands (overrides applied) — what the shaded
    // band must show for "shaded bands = your targets" to be true. The
    // reference ranges above only set the axis scale.
    this.targets = targets || null;
    this.duration = data.duration || 0;
    refreshPalette(); // pick up the boot theme before first paint
    // Smooth once at load (time domain), not per frame: render only re-buckets.

    var contours = M.smoothContours(data);
    this.pitchSeries = contours.pitch;
    this.dispersionSeries = contours.dispersion;
    // Every grid value is a median of these points, so the whole-recording
    // extent bounds each lane in both zoom modes and while panning.
    this.extents = { pitch: M.seriesExtent(contours.pitch), disp: M.seriesExtent(contours.dispersion) };
    this.cursorTime = 0;
    this._updateView();
    this._resize(); // also rebuilds the fixed-grid samples (needs width)
    this.render();
  }

  // Precompute everything the per-frame draw needs, per zoom mode, on grids
  // anchored at t=0. Phrase mode re-renders on every cursor tick; sampling
  // against the sliding window moved every bucket/column boundary each frame
  // and the contours + waveform visibly shimmered ("boiled") while panning.
  // With view-independent grids, a pan is a pure x-translation of fixed
  // points. Runs at load and on resize only — never per frame.
  _rebuildSampled() {
    this.sampled = null;
    if (!this.data || !(this.width > this.plotX0)) return;

    var plotW = this.width - this.plotX0;
    var buckets = M.bucketCount(plotW);
    var columns = Math.max(1, Math.floor(plotW));
    var sampled: Sampled = {};
    var modes = { phrase: Math.min(this.PHRASE_SECONDS, this.duration), full: this.duration };
    for (var mode of Object.keys(modes) as Array<keyof typeof modes>) {
      var span = modes[mode];
      if (!(span > 0)) continue;
      var disp = M.resampleToGrid(this.dispersionSeries || [], span / buckets);
      sampled[mode] = {
        pitch: M.resampleToGrid(this.pitchSeries || [], span / buckets),
        disp: disp,
        dispCm: { step: disp.step, values: disp.values.map(function (v) { return v == null ? null : SL.vtlCm(v); }) },
        wave: M.peakEnvelope(
          this.data.waveform_samples || [],
          this.data.waveform_sample_rate || 0,
          span / columns
        ),
      };
    }
    this.sampled = sampled;
  }

  setCursorTime(t: number) {
    this.cursorTime = t;
    this._updateView(); // Phrase view follows the playhead
    this.render();
  }

  setZoomMode(mode: string) {
    this.zoomMode = mode === "full" ? "full" : "phrase";
    this._updateView();
    this.render();
    return this.zoomMode;
  }

  onSeek(fn: (time: number) => void) { this._onSeek = fn; }

  // Effective gender coding for the Studio axis: the shared resolver
  // (per-surface override → global config). Unknown (resolver absent or
  // /config unanswered) stays ON so the reference-edge ticks — the legacy
  // behavior — hold until we know otherwise. Drives whether the Hz axis shows
  // the gender band edges or neutral round numbers (#351).
  _codingOn() {
    var G = genderPrefs;
    try {
      var resolved = G && typeof G.effective === "function" ? G.effective("studio") : null;
      return resolved !== false;
    } catch (_e) {
      // A throwing resolver must not kill the whole canvas paint — degrade to
      // legacy-ON (reference-edge ticks), exactly as the "unknown" case does.
      return true;
    }
  }

  _updateView() {
    if (this.zoomMode === "full" || this.duration <= this.PHRASE_SECONDS) {
      this.viewStart = 0;
      this.viewEnd = this.duration;
      return;
    }
    var s = this.cursorTime - this.PHRASE_SECONDS / 2;
    s = Math.max(0, Math.min(this.duration - this.PHRASE_SECONDS, s));
    this.viewStart = s;
    this.viewEnd = s + this.PHRASE_SECONDS;
  }

  _resize() {
    var dpr = window.devicePixelRatio || 1;
    var rect = this.canvas.getBoundingClientRect();
    this.width = rect.width;
    this.canvas.width = rect.width * dpr;
    this.canvas.height = this.totalHeight * dpr;
    this.canvas.style.height = this.totalHeight + "px";
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this._rebuildSampled(); // grid step is sized to the plot width
  }

  _timeToX(t: number) {
    var d = this.viewEnd - this.viewStart;
    var span = this.width - this.plotX0;
    if (d <= 0 || span <= 0) return this.plotX0;
    return this.plotX0 + ((t - this.viewStart) / d) * span;
  }
  _xToTime(x: number) {
    var d = this.viewEnd - this.viewStart;
    var span = this.width - this.plotX0;
    if (d <= 0 || span <= 0) return this.viewStart;
    var frac = Math.max(0, Math.min(1, (x - this.plotX0) / span));
    return this.viewStart + frac * d;
  }

  render() {
    if (!this.data) return;
    var ctx = this.ctx, w = this.width;
    if (w <= 0 || this.viewEnd - this.viewStart <= 0) return;

    ctx.fillStyle = TL.bg;
    ctx.fillRect(0, 0, w, this.totalHeight);

    var grids = (this.sampled && this.sampled[this.zoomMode]) || null;
    this._drawWaveform(ctx, w, grids && grids.wave);
    this._drawLane(
      ctx, w, this.tracks.pitch, grids && grids.pitch,
      this.ranges && this.ranges.pitch,
      TL.pitch,
      this.extents.pitch,
      this._laneBand(this.ranges && this.ranges.pitch, this.targets && this.targets.pitch),
      false,
      true
    );
    var dispRange = (this.ranges && this.ranges.formant_dispersion) || null;
    var cm = resonanceUnit() === "vtl_cm";
    this._drawLane(
      ctx, w, this.tracks.disp, grids && (cm ? grids.dispCm : grids.disp),
      cm ? rangeInCm(dispRange) : dispRange,
      TL.disp,
      cm ? this.extents.disp.map(function (v) { return SL.vtlCm(v)!; }) : this.extents.disp,
      null,
      true,
      false
    );
    this._drawWords(ctx, w);
    this._drawLaneLabels(ctx);
    this._drawTimeAxis(ctx, w);
    this._drawCursor(ctx);
  }

  // The visible bucket range of a fixed grid, padded by one bucket on each
  // side so strokes run smoothly off the plot edges instead of ending on
  // the first in-view point (the draw is clipped to the plot area).
  _visibleBuckets(step: number, length: number) {
    return {
      k0: Math.max(0, Math.floor(this.viewStart / step) - 1),
      k1: Math.min(length - 1, Math.floor(this.viewEnd / step) + 1),
    };
  }

  // Which band a lane shades, and how the band annotation names it. The
  // user's resolved target band wins when present (the legend says "Target",
  // so the shading must follow Settings overrides and non-feminine profiles);
  // no target means no shading. Pure: node-tested.
  _laneBand(_range: ReferenceRange | null | undefined, targetBand: TargetBandView | null | undefined) {
    if (!this._codingOn()) return null;
    if (targetBand && targetBand.low != null && targetBand.high != null) {
      return { low: targetBand.low, high: targetBand.high, name: "target" };
    }

    return null;
  }

  _drawLane(ctx: CanvasRenderingContext2D, w: number, lane: Lane, grid: Grid | null, range: ReferenceRange | null, color: string, extent: number[], band: (TargetBandView & {name: string}) | null, annotate: boolean, referenceAxis: boolean) {
    if (!range) return;
    var x0 = this.plotX0;
    var bounds = M.laneBounds(extent, range, band)!;
    var lo = bounds.low, hi = bounds.high;
    var hspan = hi - lo;
    var scaleY = function (v: number) { return lane.y + lane.h - ((v - lo) / hspan) * lane.h; };

    // Shaded band (the user's target when available) + onset edge.
    var yTop = 0, yBot = 0;
    if (band) {
      yTop = scaleY(band.high);
      yBot = scaleY(band.low);
      ctx.fillStyle = TL.band;
      ctx.fillRect(x0, yTop, w - x0, yBot - yTop);
      ctx.strokeStyle = TL.bandEdge;
      ctx.lineWidth = 1;
      ctx.setLineDash([3, 4]);
      ctx.beginPath();
      ctx.moveTo(x0, yBot);
      ctx.lineTo(w, yBot);
      ctx.stroke();
      ctx.setLineDash([]);
    }

    // Hz axis: gridlines + labels only where they fit — in the left margin
    // (prototype), not floating over the contour. With gender coding ON the
    // ticks are the reference band edges (band edges passed first so they win a
    // collision — "165" beats the crowding "155", UX review V1); with it OFF
    // they're neutral round numbers so the axis stops leaking the
    // masculine/androgynous/feminine bands (#351). A lane whose contour is not
    // judged against those bands (`referenceAxis` false) uses the range for the
    // scale only and always gets the neutral ticks (#520).
    // Pure: timeline-math.axisTicks.
    var plan = M.axisTicks(range, lo, hi, referenceAxis && this._codingOn());
    var ticks = plan.ticks;
    var labels = layoutAxisLabels(plan.labelOrder, scaleY, 11);
    ctx.font = "9px 'Martian Mono', Menlo, monospace";
    ctx.fillStyle = TL.axisText;
    ctx.textBaseline = "middle";
    ctx.textAlign = "right";
    for (var i = 0; i < ticks.length; i++) {
      var y = scaleY(ticks[i]);
      ctx.strokeStyle = TL.grid;
      ctx.lineWidth = 0.5;
      ctx.beginPath();
      ctx.moveTo(x0, y);
      ctx.lineTo(w, y);
      ctx.stroke();
    }
    for (var li = 0; li < labels.length; li++) {
      if (labels[li].show) {
        ctx.fillText(String(Math.round(labels[li].value)), x0 - 4, labels[li].y);
      }
    }
    ctx.textAlign = "left";

    // Band annotation ("target 1175–1600") — names the shaded band right
    // where it sits, so the reader never has to cross-reference a legend.
    if (annotate && band && yBot - yTop > 14) {
      ctx.fillStyle = TL.bandText;
      ctx.fillText(
        band.name + " " + Math.round(band.low) + "–" + Math.round(band.high),
        x0 + 6,
        yBot - 7
      );
    }

    // Smoothed contour from the precomputed fixed grid: slice the visible
    // buckets and translate — never re-bucket per frame (flicker). Clipped
    // to the lane's plot area because padded off-view points map left of the
    // axis gutter.
    if (!grid || !(grid.step > 0) || !grid.values.length) return;
    var vis = this._visibleBuckets(grid.step, grid.values.length);
    ctx.save();
    ctx.beginPath();
    ctx.rect(x0, lane.y, w - x0, lane.h);
    ctx.clip();
    ctx.strokeStyle = color;
    ctx.lineWidth = 2.2;
    ctx.lineJoin = "round";
    ctx.lineCap = "round";
    ctx.beginPath();
    var prev: {x: number; y: number} | null = null;
    for (var k = vis.k0; k <= vis.k1; k++) {
      var v = grid.values[k];
      if (v == null) { prev = null; continue; }
      var x = this._timeToX((k + 0.5) * grid.step), yy = scaleY(v);
      if (!prev) ctx.moveTo(x, yy);
      else ctx.quadraticCurveTo(prev.x, prev.y, (prev.x + x) / 2, (prev.y + yy) / 2);
      prev = { x: x, y: yy };
    }
    ctx.stroke();
    ctx.restore();
  }

  // Filled min/max envelope from the precomputed fixed grid (one column per
  // plot pixel). Decimating raw samples against the sliding view made the
  // waveform boil while panning: the decimation phase shifted every frame,
  // so each pixel column showed a different raw sample. Envelope columns are
  // view-independent; panning only translates them.
  _drawWaveform(ctx: CanvasRenderingContext2D, w: number, env: Envelope | null) {
    if (!env || !(env.step > 0) || !env.mins.length || !env.peak) return;
    var t = this.tracks.waveform;
    var midY = t.y + t.h / 2;
    var half = t.h / 2 - 1;
    var vis = this._visibleBuckets(env.step, env.mins.length);
    if (vis.k1 < vis.k0) return;
    ctx.save();
    ctx.beginPath();
    ctx.rect(this.plotX0, 0, w - this.plotX0, this.totalHeight);
    ctx.clip();
    ctx.fillStyle = TL.wave;
    ctx.beginPath();
    for (var k = vis.k0; k <= vis.k1; k++) {
      var x = this._timeToX((k + 0.5) * env.step);
      var yTop = midY - (env.maxs[k] / env.peak) * half;
      if (k === vis.k0) ctx.moveTo(x, yTop);
      else ctx.lineTo(x, yTop);
    }
    for (var b = vis.k1; b >= vis.k0; b--) {
      ctx.lineTo(this._timeToX((b + 0.5) * env.step), midY - (env.mins[b] / env.peak) * half);
    }
    ctx.closePath();
    ctx.fill();
    ctx.restore();
  }

  _drawWords(ctx: CanvasRenderingContext2D, w: number) {
    var t = this.tracks.words;
    var words = this.data?.word_segments || [];
    if (!words.length) return;
    ctx.font = "10px 'Martian Mono', Menlo, monospace";
    ctx.textBaseline = "middle";
    for (var i = 0; i < words.length; i++) {
      var seg = words[i];
      if (seg.end < this.viewStart || seg.start > this.viewEnd) continue;
      var x1 = Math.max(this.plotX0, this._timeToX(seg.start));
      var x2 = Math.min(w, this._timeToX(seg.end));
      var segW = x2 - x1;
      ctx.fillStyle = TL.wordBg;
      ctx.fillRect(x1, t.y, segW, t.h);
      ctx.strokeStyle = TL.wordBorder;
      ctx.lineWidth = 0.5;
      ctx.strokeRect(x1, t.y, segW, t.h);
      if (segW > 16) {
        ctx.fillStyle = TL.wordText;
        var tw = ctx.measureText(seg.text).width;
        if (tw < segW - 4) ctx.fillText(seg.text, x1 + (segW - tw) / 2, t.y + t.h / 2);
      }
    }
  }

  _drawLaneLabels(ctx: CanvasRenderingContext2D) {
    ctx.font = "9px 'Martian Mono', Menlo, monospace";
    ctx.fillStyle = TL.laneLabel;
    ctx.textBaseline = "top";
    ctx.textAlign = "left";
    // Waveform/words label inside the lane (nothing draws in their gutter);
    // pitch/disp above their lane so the Hz tick labels keep the margin.
    ctx.fillText(this.tracks.waveform.label, 4, this.tracks.waveform.y + 8);
    ctx.fillText(this.tracks.pitch.label, 4, this.tracks.pitch.y - 12);
    var dispLabel = resonanceUnit() === "vtl_cm" ? "RESONANCE · vocal tract length (cm)" : this.tracks.disp.label;
    ctx.fillText(dispLabel, 4, this.tracks.disp.y - 12);
    ctx.fillText(this.tracks.words.label, 4, this.tracks.words.y + 9);
  }

  _drawCursor(ctx: CanvasRenderingContext2D) {
    if (this.cursorTime < this.viewStart || this.cursorTime > this.viewEnd) return;
    var x = this._timeToX(this.cursorTime);
    ctx.strokeStyle = TL.cursor;
    ctx.lineWidth = 1.5;
    ctx.setLineDash([]);
    ctx.beginPath();
    ctx.moveTo(x, 8);
    ctx.lineTo(x, this.totalHeight);
    ctx.stroke();
    // Top triangle marker (prototype): the playhead reads as a marker, not a
    // stray gridline.
    ctx.fillStyle = TL.cursor;
    ctx.beginPath();
    ctx.moveTo(x - 5, 0);
    ctx.lineTo(x + 5, 0);
    ctx.lineTo(x, 8);
    ctx.closePath();
    ctx.fill();
  }

  _drawTimeAxis(ctx: CanvasRenderingContext2D, w: number) {
    ctx.font = "9px 'Martian Mono', Menlo, monospace";
    ctx.fillStyle = TL.axisText;
    ctx.textBaseline = "bottom";
    ctx.textAlign = "left";
    for (var tick of M.timeTicks(this.viewStart, this.viewEnd, w - this.plotX0)) {
      // Centred on its tick, moved left just enough that the last label is not
      // cut off at the canvas edge.
      var half = ctx.measureText(tick.label).width / 2;
      var x = Math.min(this._timeToX(tick.time) - half, w - 2 * half);
      ctx.fillText(tick.label, x, this.totalHeight - 1);
    }
  }

  _setupInteraction() {
    this.canvas.addEventListener("click", (e) => {
      var rect = this.canvas.getBoundingClientRect();
      var time = this._xToTime(e.clientX - rect.left);
      if (this._onSeek) this._onSeek(time);
    });
    // rAF-gate the resize: a drag-resize fires `resize` dozens of times/sec, and
    // each _rebuildSampled re-runs resampleToGrid + peakEnvelope over the ENTIRE
    // recording. Collapse a burst into a single rebuild + repaint on the next
    // frame (falling back to a timer when requestAnimationFrame is absent).
    var raf = (typeof window.requestAnimationFrame === "function")
      ? window.requestAnimationFrame.bind(window)
      : (cb: () => void) => setTimeout(cb, 16);
    window.addEventListener("resize", () => {
      if (!this.data || this._resizePending) return;
      this._resizePending = true;
      raf(() => {
        this._resizePending = false;
        if (!this.data) return;
        this._resize();
        this.render();
      });
    });
    // Theme toggles repaint the canvas with the new tokens (theme.ts event).
    window.addEventListener("va-theme-change", () => {
      refreshPalette();
      if (this.data) this.render();
    });
    // A gender-coding flip (here, Settings, or another surface) swaps the Hz
    // axis between reference-edge ticks and neutral round numbers — repaint so
    // it applies without re-analyzing (#351). render() is cheap (no re-bucket).
    // The subscription also hears every preferences change, so a resonance-unit
    // flip redraws the resonance lane in Hz or cm the same way.
    if (genderPrefs) {
      genderPrefs.subscribe(() => { if (this.data) this.render(); });
    }
  }
}

