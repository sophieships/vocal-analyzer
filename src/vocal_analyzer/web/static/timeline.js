/**
 * Canvas timeline — the legible redesign.
 *
 * Two smoothed, downsampled contour lanes over the recording: PITCH (F0) and
 * RESONANCE (formant dispersion in Hz). Each lane has a real Hz axis in the
 * left margin and a shaded band — the user's resolved target band when the
 * payload carries one, else the feminine reference band. A thin waveform sits
 * on top and word labels at the bottom; an amber playhead (triangle marker +
 * line) tracks playback and the canvas is click-to-seek.
 *
 * Default zoom is Phrase — a window that follows the playhead so a 5-minute
 * file stays legible; "Full" is a toggle (setZoomMode). Contours are smoothed
 * in the time domain once at load (moving median + short-gap bridging via
 * vaTimelineMath, so phrases read as single strokes), then downsampled to
 * ~one point per SMOOTH.pxPerBucket px per frame, so rendering stays cheap
 * on long recordings (decision #3: canvas downsample/smooth + axis overlay).
 *
 * The dispersion contour is derived in the client from the per-frame formant
 * tracks (mean adjacent-formant spacing ≈ (F3−F1)/2), which tracks the rigorous
 * whole-recording dispersion headline; the backend exposes formant tracks, not
 * a per-frame dispersion series.
 */

// Theme palette. The values below are the dark-theme fallbacks (canvas can't
// read `var()` directly); refreshPalette() re-resolves every entry from the
// live design tokens so the canvas follows data-theme like the rest of the
// page instead of staying pinned dark inside the light theme.
var TL = {
  bg: "#0E1014",
  grid: "rgba(125,134,153,0.18)",
  axisText: "#7D8699", // keep in sync with --fog-2 (dark) in tokens.css
  laneLabel: "#9AA1B1",
  cursor: "#F2B33D", // amber playhead (prototype) — red read as an error state
  pitch: "#F2B33D",
  disp: "#3FD8A4", // mint — the on-target colour, not the waveform's azure
  band: "rgba(63,216,164,0.10)",
  bandEdge: "rgba(63,216,164,0.40)",
  bandText: "#4FE0AE", // keep in sync with --mint-ink (dark)
  wave: "rgba(90,160,230,0.30)",
  wordBg: "rgba(242,179,61,0.08)",
  wordBorder: "rgba(242,179,61,0.20)",
  wordText: "#9AA1B1",
};

// "#rgb"/"#rrggbb" -> "rgba(r,g,b,a)"; null for anything else (keeps the
// fallback when a token is missing or not plain hex).
function hexToRgba(hex, alpha) {
  var m = String(hex || "").trim().match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/i);
  if (!m) return null;
  var h = m[1];
  if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
  var n = parseInt(h, 16);
  return "rgba(" + ((n >> 16) & 255) + "," + ((n >> 8) & 255) + "," + (n & 255) + "," + alpha + ")";
}

// Re-resolve the canvas palette from the live tokens (tokens.css). Solid
// entries map 1:1 to a custom property; translucent ones derive from a token
// plus a fixed alpha. Any unreadable token keeps its current value.
function refreshPalette() {
  if (typeof document === "undefined" || typeof window.getComputedStyle !== "function") return;
  var cs = window.getComputedStyle(document.documentElement);
  function token(name) {
    var v = (cs.getPropertyValue(name) || "").trim();
    return v || null;
  }
  var solid = {
    bg: "--ink",
    axisText: "--fog-2",
    laneLabel: "--fog",
    cursor: "--amber-fill",
    pitch: "--amber-ink",
    disp: "--mint",
    bandText: "--mint-ink",
    wordText: "--fog",
  };
  Object.keys(solid).forEach(function (key) {
    var v = token(solid[key]);
    if (v) TL[key] = v;
  });
  var translucent = {
    grid: ["--fog-2", 0.18],
    band: ["--mint", 0.1],
    bandEdge: ["--mint", 0.4],
    wave: ["--azure", 0.3],
    wordBg: ["--amber-fill", 0.08],
    wordBorder: ["--amber-fill", 0.2],
  };
  Object.keys(translucent).forEach(function (key) {
    var v = hexToRgba(token(translucent[key][0]), translucent[key][1]);
    if (v) TL[key] = v;
  });
}

// Pure axis-label layout: place tick labels in priority order (first wins),
// hiding any later label whose y-position lands within `minGap` px of an
// already-placed one. Stops the 9px Hz labels stacking on top of each other
// when band boundaries sit close together (UX review V1).
function layoutAxisLabels(values, scaleY, minGap) {
  var placedYs = [];
  return (values || []).map(function (v) {
    var y = scaleY(v);
    var collides = placedYs.some(function (py) { return Math.abs(py - y) < minGap; });
    if (!collides) placedYs.push(y);
    return { value: v, y: y, show: !collides };
  });
}

// Smoothing + render-downsampling parameters. Pitch gets a short window (it carries
// intonation, which the eye should still see); the client-derived dispersion
// series is far noisier per frame, so it gets a much wider one. Gaps shorter
// than the bridge window join into one stroke; longer ones are real pauses.
var SMOOTH = {
  pitchWindowS: 0.18,
  dispWindowS: 0.45,
  bridgeGapS: 0.25,
  pxPerBucket: 3.5,
};

class TimelineRenderer {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.data = null;
    this.ranges = null;
    this.duration = 0;
    this.dispersionSeries = [];

    this.viewStart = 0;
    this.viewEnd = 0;
    this.cursorTime = 0;

    this.zoomMode = "phrase"; // decision #11: Phrase is the default; Full toggles
    this.PHRASE_SECONDS = 12;

    this.tracks = {
      waveform: { y: 4, h: 40, label: "WAVEFORM" },
      pitch: { y: 56, h: 92, label: "PITCH · Hz" },
      disp: { y: 164, h: 92, label: "RESONANCE · formant dispersion (Hz)" },
      words: { y: 268, h: 28, label: "WORDS" },
    };
    this.totalHeight = 304;
    // Left gutter for Hz tick labels (prototype): the axis reads in the
    // margin instead of floating over the contour at the right edge.
    this.plotX0 = 50;

    this._onSeek = null;
    this._setupInteraction();
  }

  setData(data, ranges, targets) {
    this.data = data;
    this.ranges = ranges;
    // The user's resolved target bands (overrides applied) — what the shaded
    // band must show for "shaded bands = your targets" to be true. The
    // reference ranges above only set the axis scale.
    this.targets = targets || null;
    this.duration = data.duration || 0;
    refreshPalette(); // pick up the boot theme before first paint
    // Smooth once at load (time domain), not per frame: render only re-buckets.
    var M = window.vaTimelineMath;
    this.pitchSeries = M.bridgeGaps(
      M.movingMedian(data.pitch_contour || [], SMOOTH.pitchWindowS),
      SMOOTH.bridgeGapS
    );
    this.dispersionSeries = M.bridgeGaps(
      M.movingMedian(this._computeDispersion(data.formant_tracks || []), SMOOTH.dispWindowS),
      SMOOTH.bridgeGapS
    );
    this.cursorTime = 0;
    this._updateView();
    this._resize();
    this.render();
  }

  setCursorTime(t) {
    this.cursorTime = t;
    this._updateView(); // Phrase view follows the playhead
    this.render();
  }

  setZoomMode(mode) {
    this.zoomMode = mode === "full" ? "full" : "phrase";
    this._updateView();
    this.render();
    return this.zoomMode;
  }

  onSeek(fn) { this._onSeek = fn; }

  // Per-frame dispersion ≈ mean adjacent-formant spacing.
  _computeDispersion(tracks) {
    var out = [];
    for (var i = 0; i < tracks.length; i++) {
      var row = tracks[i];
      var time = row[0], f1 = row[1], f2 = row[2], f3 = row[3];
      var v = null;
      if (f1 != null && f3 != null) v = (f3 - f1) / 2;
      else if (f1 != null && f2 != null) v = f2 - f1;
      out.push([time, v]);
    }
    return out;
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
  }

  _timeToX(t) {
    var d = this.viewEnd - this.viewStart;
    var span = this.width - this.plotX0;
    if (d <= 0 || span <= 0) return this.plotX0;
    return this.plotX0 + ((t - this.viewStart) / d) * span;
  }
  _xToTime(x) {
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

    this._drawWaveform(ctx, w);
    this._drawLane(
      ctx, w, this.tracks.pitch, this.pitchSeries || [],
      this.ranges && this.ranges.pitch,
      TL.pitch,
      this._laneBand(this.ranges && this.ranges.pitch, this.targets && this.targets.pitch),
      false
    );
    this._drawLane(
      ctx, w, this.tracks.disp, this.dispersionSeries,
      this.ranges && this.ranges.formant_dispersion,
      TL.disp,
      this._laneBand(
        this.ranges && this.ranges.formant_dispersion,
        this.targets && this.targets.resonance
      ),
      true
    );
    this._drawWords(ctx, w);
    this._drawLaneLabels(ctx);
    this._drawTimeAxis(ctx, w);
    this._drawCursor(ctx);
  }

  // First index i with series[i][0] >= t (series is time-sorted).
  _lowerBound(series, t) {
    var lo = 0, hi = series.length;
    while (lo < hi) {
      var mid = (lo + hi) >> 1;
      if (series[mid][0] < t) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }

  // Bucket in-view points into ~one per SMOOTH.pxPerBucket px; median per
  // bucket; null = gap.
  // Binary-searches the visible window so a long recording only visits the
  // points on screen each frame (Phrase mode re-renders on every cursor tick).
  _downsample(series, buckets) {
    var t0 = this.viewStart, t1 = this.viewEnd, span = t1 - t0;
    var out = new Array(buckets).fill(null);
    if (span <= 0 || !series.length) return out;
    var lists = new Array(buckets).fill(null);
    for (var i = this._lowerBound(series, t0); i < series.length; i++) {
      var t = series[i][0];
      if (t > t1) break;
      var v = series[i][1];
      if (v == null) continue;
      var idx = Math.min(buckets - 1, Math.max(0, Math.floor(((t - t0) / span) * buckets)));
      if (lists[idx] === null) lists[idx] = [];
      lists[idx].push(v);
    }
    for (var k = 0; k < buckets; k++) {
      var vals = lists[k];
      if (!vals) continue;
      vals.sort(function (a, b) { return a - b; });
      out[k] = { t: t0 + ((k + 0.5) / buckets) * span, v: vals[Math.floor(vals.length / 2)] };
    }
    return out;
  }

  // Which band a lane shades, and how the in-band annotation names it. The
  // user's resolved target band wins when present (the legend says "Target",
  // so the shading must follow Settings overrides and non-feminine profiles);
  // the feminine reference band is the legacy fallback for payloads that
  // predate `targets`. Pure: node-tested.
  _laneBand(range, targetBand) {
    if (targetBand && targetBand.low != null && targetBand.high != null) {
      return { low: targetBand.low, high: targetBand.high, name: "target" };
    }
    if (range && range.feminine) {
      return { low: range.feminine.low, high: range.feminine.high, name: "feminine" };
    }
    return null;
  }

  _drawLane(ctx, w, lane, series, range, color, band, annotate) {
    if (!range) return;
    var x0 = this.plotX0;
    var vMin = range.masculine.low, vMax = range.feminine.high;
    var pad = (vMax - vMin) * 0.08;
    var lo = vMin - pad, hi = vMax + pad;
    var hspan = hi - lo || 1; // guard a degenerate (collapsed) range
    var scaleY = function (v) { return lane.y + lane.h - ((v - lo) / hspan) * lane.h; };

    // Shaded band (the user's target when available) + onset edge.
    var yTop = null, yBot = null;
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

    // Hz axis: gridlines at every band boundary, labels only where they fit —
    // in the left margin (prototype), not floating over the contour. Band
    // edges are passed first so they win a collision (e.g. "165" beats the
    // crowding "155" the UX review flagged — V1).
    var ticks = [range.masculine.low, range.androgynous.low, range.feminine.low, range.feminine.high];
    var labels = layoutAxisLabels(
      [range.feminine.low, range.feminine.high, range.masculine.low, range.androgynous.low],
      scaleY,
      11
    );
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

    // In-band annotation ("target 1175–1600") — names the shaded band right
    // where it sits, so the reader never has to cross-reference a legend.
    if (annotate && band && yBot - yTop > 14) {
      ctx.fillStyle = TL.bandText;
      ctx.fillText(
        band.name + " " + Math.round(band.low) + "–" + Math.round(band.high),
        x0 + 6,
        yBot - 7
      );
    }

    // Smoothed downsampled contour.
    var pts = this._downsample(series, Math.max(2, Math.floor((w - x0) / SMOOTH.pxPerBucket)));
    ctx.strokeStyle = color;
    ctx.lineWidth = 2.2;
    ctx.lineJoin = "round";
    ctx.lineCap = "round";
    ctx.beginPath();
    var prev = null;
    for (var p = 0; p < pts.length; p++) {
      var pt = pts[p];
      if (!pt) { prev = null; continue; }
      var x = this._timeToX(pt.t), yy = scaleY(pt.v);
      if (!prev) ctx.moveTo(x, yy);
      else ctx.quadraticCurveTo(prev.x, prev.y, (prev.x + x) / 2, (prev.y + yy) / 2);
      prev = { x: x, y: yy };
    }
    ctx.stroke();
  }

  _drawWaveform(ctx, w) {
    var t = this.tracks.waveform;
    var samples = this.data.waveform_samples || [];
    var sr = this.data.waveform_sample_rate;
    if (!samples.length || !sr) return;
    var midY = t.y + t.h / 2;
    var maxVal = 0;
    for (var i = 0; i < samples.length; i++) if (Math.abs(samples[i]) > maxVal) maxVal = Math.abs(samples[i]);
    if (maxVal === 0) return;

    var i0 = Math.max(0, Math.floor(this.viewStart * sr));
    var i1 = Math.min(samples.length - 1, Math.ceil(this.viewEnd * sr));
    var step = Math.max(1, Math.floor((i1 - i0) / Math.max(1, w - this.plotX0)));
    ctx.fillStyle = TL.wave;
    ctx.beginPath();
    ctx.moveTo(this._timeToX(this.viewStart), midY);
    for (var a = i0; a <= i1; a += step) {
      ctx.lineTo(this._timeToX(a / sr), midY - (samples[a] / maxVal) * (t.h / 2 - 1));
    }
    for (var b = i1; b >= i0; b -= step) {
      ctx.lineTo(this._timeToX(b / sr), midY + (samples[b] / maxVal) * (t.h / 2 - 1));
    }
    ctx.closePath();
    ctx.fill();
  }

  _drawWords(ctx, w) {
    var t = this.tracks.words;
    var words = this.data.word_segments || [];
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

  _drawLaneLabels(ctx) {
    ctx.font = "9px 'Martian Mono', Menlo, monospace";
    ctx.fillStyle = TL.laneLabel;
    ctx.textBaseline = "top";
    ctx.textAlign = "left";
    // Waveform/words label inside the lane (nothing draws in their gutter);
    // pitch/disp above their lane so the Hz tick labels keep the margin.
    ctx.fillText(this.tracks.waveform.label, 4, this.tracks.waveform.y + 8);
    ctx.fillText(this.tracks.pitch.label, 4, this.tracks.pitch.y - 12);
    ctx.fillText(this.tracks.disp.label, 4, this.tracks.disp.y - 12);
    ctx.fillText(this.tracks.words.label, 4, this.tracks.words.y + 9);
  }

  _drawCursor(ctx) {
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

  _drawTimeAxis(ctx, w) {
    var d = this.viewEnd - this.viewStart;
    if (d <= 0) return;
    var intervals = [0.5, 1, 2, 5, 10, 30, 60];
    var iv = intervals[intervals.length - 1];
    for (var n = 0; n < intervals.length; n++) {
      if (w / (d / intervals[n]) > 70) { iv = intervals[n]; break; }
    }
    ctx.font = "9px 'Martian Mono', Menlo, monospace";
    ctx.fillStyle = TL.axisText;
    ctx.textBaseline = "bottom";
    ctx.textAlign = "center";
    var start = Math.ceil(this.viewStart / iv) * iv;
    for (var tt = start; tt <= this.viewEnd; tt += iv) {
      var x = this._timeToX(tt);
      ctx.fillText(this._formatTime(tt), x, this.totalHeight - 1);
    }
    ctx.textAlign = "left";
  }

  _formatTime(s) {
    var m = Math.floor(s / 60);
    var sec = Math.floor(s % 60);
    return m + ":" + String(sec).padStart(2, "0");
  }

  _setupInteraction() {
    this.canvas.addEventListener("click", (e) => {
      var rect = this.canvas.getBoundingClientRect();
      var time = this._xToTime(e.clientX - rect.left);
      if (this._onSeek) this._onSeek(time);
    });
    window.addEventListener("resize", () => {
      if (this.data) { this._resize(); this.render(); }
    });
    // Theme toggles repaint the canvas with the new tokens (theme.js event).
    window.addEventListener("va-theme-change", () => {
      refreshPalette();
      if (this.data) this.render();
    });
  }
}

TimelineRenderer.layoutAxisLabels = layoutAxisLabels;
TimelineRenderer.refreshPalette = refreshPalette;
TimelineRenderer.hexToRgba = hexToRgba;
TimelineRenderer.TL = TL;
window.TimelineRenderer = TimelineRenderer;
