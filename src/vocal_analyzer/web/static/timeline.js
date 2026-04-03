/**
 * Canvas-based multi-track timeline renderer.
 *
 * Renders stacked tracks: waveform, pitch contour (with gender zone bands),
 * formant dots (F1/F2/F3), and word labels. Supports playback cursor,
 * click-to-seek, and scroll-to-zoom.
 */

class TimelineRenderer {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.data = null;      // TimelineData from API
    this.ranges = null;    // MetricRanges from API
    this.duration = 0;

    // View state
    this.viewStart = 0;    // seconds
    this.viewEnd = 0;      // seconds
    this.cursorTime = 0;   // playback cursor position

    // Track layout
    this.tracks = {
      waveform:  { y: 0, h: 70,  label: 'Waveform' },
      pitch:     { y: 72, h: 80, label: 'Pitch (F0)' },
      formants:  { y: 154, h: 80, label: 'Formants' },
      words:     { y: 236, h: 34, label: 'Words' },
    };
    this.totalHeight = 272;

    this._onSeek = null;

    this._setupInteraction();
  }

  /** Set the data to render. */
  setData(data, ranges) {
    this.data = data;
    this.ranges = ranges;
    this.duration = data.duration;
    this.viewStart = 0;
    this.viewEnd = this.duration;
    this._resize();
    this.render();
  }

  setCursorTime(t) {
    this.cursorTime = t;
    this.render();
  }

  onSeek(fn) { this._onSeek = fn; }

  _resize() {
    const dpr = window.devicePixelRatio || 1;
    const rect = this.canvas.getBoundingClientRect();
    this.canvas.width = rect.width * dpr;
    this.canvas.height = this.totalHeight * dpr;
    this.canvas.style.height = this.totalHeight + 'px';
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.width = rect.width;
  }

  /** Convert time to x pixel coordinate. */
  _timeToX(t) {
    const viewDuration = this.viewEnd - this.viewStart;
    if (viewDuration <= 0 || this.width <= 0) return 0;
    return ((t - this.viewStart) / viewDuration) * this.width;
  }

  /** Convert x pixel to time. */
  _xToTime(x) {
    const viewDuration = this.viewEnd - this.viewStart;
    if (viewDuration <= 0 || this.width <= 0) return this.viewStart;
    return this.viewStart + (x / this.width) * viewDuration;
  }

  render() {
    if (!this.data) return;
    const ctx = this.ctx;
    const w = this.width;
    const viewDuration = this.viewEnd - this.viewStart;
    if (w <= 0 || viewDuration <= 0) return;

    // Clear
    ctx.fillStyle = '#0F1117';
    ctx.fillRect(0, 0, w, this.totalHeight);

    this._drawWaveform(ctx, w);
    this._drawPitch(ctx, w);
    this._drawFormants(ctx, w);
    this._drawWords(ctx, w);
    this._drawTrackLabels(ctx);
    this._drawCursor(ctx);
    this._drawTimeAxis(ctx, w);
  }

  _drawWaveform(ctx, w) {
    const t = this.tracks.waveform;
    const samples = this.data.waveform_samples;
    const sr = this.data.waveform_sample_rate;
    if (!samples.length) return;

    const midY = t.y + t.h / 2;

    // Find max for normalization
    let maxVal = 0;
    for (const s of samples) if (Math.abs(s) > maxVal) maxVal = Math.abs(s);
    if (maxVal === 0) return;

    ctx.fillStyle = 'rgba(74, 144, 217, 0.4)';
    ctx.beginPath();
    ctx.moveTo(this._timeToX(0), midY);

    for (let i = 0; i < samples.length; i++) {
      const time = i / sr;
      if (time < this.viewStart || time > this.viewEnd) continue;
      const x = this._timeToX(time);
      const amp = (samples[i] / maxVal) * (t.h / 2 - 2);
      ctx.lineTo(x, midY - amp);
    }

    // Mirror back
    for (let i = samples.length - 1; i >= 0; i--) {
      const time = i / sr;
      if (time < this.viewStart || time > this.viewEnd) continue;
      const x = this._timeToX(time);
      const amp = (samples[i] / maxVal) * (t.h / 2 - 2);
      ctx.lineTo(x, midY + amp);
    }

    ctx.closePath();
    ctx.fill();
  }

  _drawPitch(ctx, w) {
    const t = this.tracks.pitch;
    const contour = this.data.pitch_contour;
    if (!contour.length) return;

    const ranges = this.ranges;
    const pitchRange = ranges && ranges.pitch;

    // Draw gender zone bands if we have ranges
    if (pitchRange) {
      const pMin = pitchRange.masculine.low;
      const pMax = pitchRange.feminine.high;
      const scale = (hz) => t.y + t.h - ((hz - pMin) / (pMax - pMin)) * t.h;

      // Masculine band
      ctx.fillStyle = 'rgba(74, 144, 217, 0.08)';
      ctx.fillRect(0, scale(pitchRange.masculine.high), w,
        scale(pitchRange.masculine.low) - scale(pitchRange.masculine.high));

      // Androgynous band
      ctx.fillStyle = 'rgba(230, 192, 74, 0.08)';
      ctx.fillRect(0, scale(pitchRange.androgynous.high), w,
        scale(pitchRange.androgynous.low) - scale(pitchRange.androgynous.high));

      // Feminine band
      ctx.fillStyle = 'rgba(217, 74, 140, 0.08)';
      ctx.fillRect(0, scale(pitchRange.feminine.high), w,
        scale(pitchRange.feminine.low) - scale(pitchRange.feminine.high));

      // Draw pitch line
      ctx.strokeStyle = '#E6C04A';
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      let started = false;

      for (const [time, f0] of contour) {
        if (time < this.viewStart || time > this.viewEnd) continue;
        if (f0 === null) { started = false; continue; }
        const x = this._timeToX(time);
        const y = scale(f0);
        if (!started) { ctx.moveTo(x, y); started = true; }
        else ctx.lineTo(x, y);
      }
      ctx.stroke();
    }
  }

  _drawFormants(ctx, w) {
    const t = this.tracks.formants;
    const tracks = this.data.formant_tracks;
    if (!tracks.length) return;

    // F1: green, F2: gold, F3: magenta
    const colors = ['#7ECFB0', '#E6C04A', '#D94A8C'];
    const fMin = 200, fMax = 4000;
    const scale = (hz) => t.y + t.h - ((hz - fMin) / (fMax - fMin)) * t.h;

    for (const [time, f1, f2, f3] of tracks) {
      if (time < this.viewStart || time > this.viewEnd) continue;
      const x = this._timeToX(time);
      const vals = [f1, f2, f3];

      for (let i = 0; i < 3; i++) {
        if (vals[i] === null || vals[i] < fMin || vals[i] > fMax) continue;
        const y = scale(vals[i]);
        ctx.fillStyle = colors[i];
        ctx.globalAlpha = 0.6;
        ctx.beginPath();
        ctx.arc(x, y, 1.5, 0, Math.PI * 2);
        ctx.fill();
      }
    }
    ctx.globalAlpha = 1.0;
  }

  _drawWords(ctx, w) {
    const t = this.tracks.words;
    const words = this.data.word_segments;
    if (!words || !words.length) return;

    ctx.font = '11px Menlo, Consolas, monospace';
    ctx.textBaseline = 'middle';

    for (const seg of words) {
      if (seg.end < this.viewStart || seg.start > this.viewEnd) continue;
      const x1 = Math.max(0, this._timeToX(seg.start));
      const x2 = Math.min(w, this._timeToX(seg.end));
      const segW = x2 - x1;

      // Background
      ctx.fillStyle = 'rgba(230, 192, 74, 0.08)';
      ctx.fillRect(x1, t.y + 2, segW, t.h - 4);

      // Border
      ctx.strokeStyle = 'rgba(230, 192, 74, 0.2)';
      ctx.lineWidth = 0.5;
      ctx.strokeRect(x1, t.y + 2, segW, t.h - 4);

      // Text (only if it fits)
      if (segW > 15) {
        ctx.fillStyle = '#E8E9ED';
        const textW = ctx.measureText(seg.text).width;
        if (textW < segW - 4) {
          ctx.fillText(seg.text, x1 + (segW - textW) / 2, t.y + t.h / 2);
        }
      }
    }
  }

  _drawTrackLabels(ctx) {
    ctx.font = '9px Menlo, Consolas, monospace';
    ctx.fillStyle = '#555B6E';
    ctx.textBaseline = 'top';

    for (const [, track] of Object.entries(this.tracks)) {
      ctx.fillText(track.label, 4, track.y + 3);
    }
  }

  _drawCursor(ctx) {
    if (this.cursorTime < this.viewStart || this.cursorTime > this.viewEnd) return;
    const x = this._timeToX(this.cursorTime);

    ctx.strokeStyle = '#E85C5C';
    ctx.lineWidth = 1;
    ctx.setLineDash([]);
    ctx.beginPath();
    ctx.moveTo(x, 0);
    ctx.lineTo(x, this.totalHeight);
    ctx.stroke();
  }

  _drawTimeAxis(ctx, w) {
    const viewDuration = this.viewEnd - this.viewStart;
    if (viewDuration <= 0) return;
    // Choose nice tick interval
    const intervals = [0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60];
    let tickInterval = intervals[intervals.length - 1];
    for (const iv of intervals) {
      if (w / (viewDuration / iv) > 60) { tickInterval = iv; break; }
    }

    ctx.font = '9px Menlo, Consolas, monospace';
    ctx.fillStyle = '#555B6E';
    ctx.textBaseline = 'bottom';
    ctx.textAlign = 'center';

    const start = Math.ceil(this.viewStart / tickInterval) * tickInterval;
    for (let t = start; t <= this.viewEnd; t += tickInterval) {
      const x = this._timeToX(t);
      ctx.fillText(this._formatTime(t), x, this.totalHeight - 1);
      // Tick line
      ctx.strokeStyle = 'rgba(85, 91, 110, 0.3)';
      ctx.lineWidth = 0.5;
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, this.totalHeight - 12);
      ctx.stroke();
    }
    ctx.textAlign = 'left';
  }

  _formatTime(s) {
    const m = Math.floor(s / 60);
    const sec = (s % 60).toFixed(s < 10 ? 1 : 0);
    return m > 0 ? `${m}:${sec.padStart(s < 10 ? 3 : 2, '0')}` : `${sec}s`;
  }

  _setupInteraction() {
    // Click to seek
    this.canvas.addEventListener('click', (e) => {
      const rect = this.canvas.getBoundingClientRect();
      const x = e.clientX - rect.left;
      const time = this._xToTime(x);
      if (this._onSeek) this._onSeek(time);
    });

    // Scroll to zoom
    this.canvas.addEventListener('wheel', (e) => {
      e.preventDefault();
      const rect = this.canvas.getBoundingClientRect();
      const mouseX = e.clientX - rect.left;
      const mouseTime = this._xToTime(mouseX);

      const zoomFactor = e.deltaY > 0 ? 1.2 : 0.8;
      const newDuration = (this.viewEnd - this.viewStart) * zoomFactor;
      const minDuration = 0.5;  // Don't zoom in more than 0.5s view
      const maxDuration = this.duration;

      if (newDuration < minDuration || newDuration > maxDuration) return;

      const ratio = (mouseTime - this.viewStart) / (this.viewEnd - this.viewStart);
      this.viewStart = mouseTime - ratio * newDuration;
      this.viewEnd = mouseTime + (1 - ratio) * newDuration;

      // Clamp
      if (this.viewStart < 0) {
        this.viewEnd -= this.viewStart;
        this.viewStart = 0;
      }
      if (this.viewEnd > this.duration) {
        this.viewStart -= (this.viewEnd - this.duration);
        this.viewEnd = this.duration;
      }

      this.render();
    }, { passive: false });

    // Handle resize
    window.addEventListener('resize', () => {
      if (this.data) {
        this._resize();
        this.render();
      }
    });
  }
}

window.TimelineRenderer = TimelineRenderer;
