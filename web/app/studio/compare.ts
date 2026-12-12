import * as C from './compare-logic';
import { setControlLocked } from '../shared/control-lock';
import { el } from '../shared/dom-helpers';
import { AudioController } from './audio';
import { seekTimeFromKey } from './scrub-logic';
import { niceTicks } from './timeline-math';
import { STROKE, TL, refreshPalette } from './timeline-palette';
import type { Band, CompareModel } from './types';
import { strokeBandLaneEdges } from '../components/band-lane';
import { bandScale } from '../components/band-scale';
import { button } from '../components/button';
import { chartLegend } from '../components/chart-legend';
import { chip } from '../components/chip';
import { delta } from '../components/delta';
import { player } from '../components/player';
import { sectionHeader } from '../components/section-header';
import { segmented } from '../components/segmented';
import { CHANNEL_DISPLAY, channelRead } from '../metric-channels';
import * as HL from '../metric-words';
import { resonanceUnit } from '../prefs';
import { clock, pairLabels } from '../recordings-format';
import * as SL from '../settings-logic';
import { shell } from '../shell';

/*
 * Studio's Compare (COMPARE.md): two takes the person picked, the older first. One
 * transport with "Hear Oct 9 / Hear Oct 15" that keeps the relative position, the overlay of both
 * takes over recording progress (the newer at full strength, the older in the same hue at
 * --chart-older-take-alpha), and "What moved": per headline metric, the Delta since the older
 * take and an inline band-scale with both dots. The view owns `#studio-compare`, inserted at the
 * top of the Studio main column while app.ts hides the reading.
 */

type TakeKey = 'a' | 'b';
type OverlaySeries = ReturnType<typeof C.sampleOverlay>;
const KEYS = ['f0', 'formant_dispersion', 'pitch_expressiveness'];
const FONT = "'Atkinson Hyperlegible Next', system-ui, sans-serif";

let host: HTMLElement | null = null;
let state: {
  model: CompareModel;
  heading: HTMLElement;
  audios: Record<TakeKey, AudioController>;
  ready: Record<TakeKey, boolean>;
  active: TakeKey;
  overlay: CompareOverlay;
  transport: ReturnType<typeof player>;
} | null = null;

function targetFor(model: CompareModel, key: string): Band | null {
  const band = model.targets?.[key];
  return band && band.low != null && band.high != null ? band : null;
}

// The resonance lane in the Settings unit. In cm the values are lengths, so a higher F1–F3 spacing
// draws lower in the lane, as on the timeline.
function inUnit(series: OverlaySeries, unit: string): OverlaySeries {
  if (!series || unit !== 'vtl_cm') return series;
  return {
    ...series,
    dispersion: { ...series.dispersion, values: SL.vtlCmValues(series.dispersion.values) },
  };
}

/** Pitch and resonance of both takes over recording progress, 0–100%. */
class CompareOverlay {
  ctx: CanvasRenderingContext2D | null;
  width = 0;
  height = 252;
  plotX = 48;
  pending = false;
  destroyed = false;
  prepared: Record<TakeKey, ReturnType<typeof C.prepareOverlay>>;
  redraw = () => this.schedule();
  constructor(
    public canvas: HTMLCanvasElement,
    public model: CompareModel
  ) {
    this.ctx = canvas.getContext('2d');
    this.prepared = { a: C.prepareOverlay(model.a), b: C.prepareOverlay(model.b) };
    window.addEventListener('resize', this.redraw);
    window.addEventListener('va-theme-change', this.redraw);
  }

  destroy() {
    this.destroyed = true;
    window.removeEventListener('resize', this.redraw);
    window.removeEventListener('va-theme-change', this.redraw);
  }

  schedule() {
    if (this.destroyed || this.pending) return;
    this.pending = true;
    requestAnimationFrame(() => {
      this.pending = false;
      if (!this.destroyed) this.draw();
    });
  }

  stroke(
    grid: NonNullable<OverlaySeries>['pitch'] | undefined,
    duration: number,
    scaleY: (value: number) => number,
    color: string
  ) {
    const ctx = this.ctx;
    if (!ctx || !grid?.values || !(duration > 0)) return;
    const plotW = this.width - this.plotX;
    ctx.strokeStyle = color;
    ctx.lineWidth = STROKE.line;
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    ctx.beginPath();
    let penDown = false;
    grid.values.forEach((value, i) => {
      if (value == null) {
        penDown = false;
        return;
      }
      const x = this.plotX + Math.min(1, (i * grid.step + grid.step / 2) / duration) * plotW;
      if (penDown) ctx.lineTo(x, scaleY(value));
      else {
        ctx.moveTo(x, scaleY(value));
        penDown = true;
      }
    });
    ctx.stroke();
  }

  lane(
    key: 'pitch' | 'dispersion',
    y: number,
    label: string,
    series: Record<TakeKey, OverlaySeries>,
    target: Band | null
  ) {
    const ctx = this.ctx;
    const h = 78;
    const bounds = C.overlayBounds(this.model, key, series.a?.[key], series.b?.[key], target);
    if (!ctx || !bounds) return;
    const scaleY = (value: number) =>
      y + h - ((value - bounds.low) / (bounds.high - bounds.low)) * h;
    if (target) {
      const top = scaleY(target.high);
      const bottom = scaleY(target.low);
      ctx.fillStyle = TL.band;
      ctx.fillRect(this.plotX, top, this.width - this.plotX, bottom - top);
      strokeBandLaneEdges(ctx, this.plotX, this.width, top, bottom, TL.bandEdge);
    }
    ctx.font = '10px ' + FONT;
    ctx.textAlign = 'right';
    ctx.textBaseline = 'middle';
    for (const tick of niceTicks(bounds.low, bounds.high, 3)) {
      ctx.strokeStyle = TL.grid;
      ctx.lineWidth = 0.5;
      ctx.beginPath();
      ctx.moveTo(this.plotX, scaleY(tick));
      ctx.lineTo(this.width, scaleY(tick));
      ctx.stroke();
      ctx.fillStyle = TL.axisText;
      ctx.fillText(String(tick), this.plotX - 6, scaleY(tick));
    }
    ctx.fillStyle = TL.laneLabel;
    ctx.textAlign = 'left';
    ctx.textBaseline = 'bottom';
    ctx.fillText(label, 4, y - 8);
    // The older take (A) in the lane's hue at --chart-older-take-alpha, the newer at full strength.
    const pitch = key === 'pitch';
    if (series.a)
      this.stroke(series.a[key], series.a.duration, scaleY, pitch ? TL.pitchOlder : TL.dispOlder);
    if (series.b) this.stroke(series.b[key], series.b.duration, scaleY, pitch ? TL.pitch : TL.disp);
  }

  draw() {
    if (!this.ctx) return;
    const width = Math.max(280, Math.round(this.canvas.getBoundingClientRect().width || 720));
    const dpr = window.devicePixelRatio || 1;
    this.width = width;
    this.canvas.width = width * dpr;
    this.canvas.height = this.height * dpr;
    this.canvas.style.height = this.height + 'px';
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    refreshPalette();
    this.ctx.fillStyle = TL.bg;
    this.ctx.fillRect(0, 0, width, this.height);
    const plotWidth = width - this.plotX;
    const unit = resonanceUnit();
    const series = {
      a: inUnit(C.sampleOverlay(this.prepared.a, plotWidth), unit),
      b: inUnit(C.sampleOverlay(this.prepared.b, plotWidth), unit),
    };
    this.lane('pitch', 32, 'Pitch (Hz)', series, targetFor(this.model, 'pitch'));
    this.lane(
      'dispersion',
      148,
      SL.RESONANCE_F1_F3_NAME + ' in ' + SL.resonanceUnitLabel(unit),
      series,
      null
    );
  }
}

function clear() {
  if (state) {
    state.overlay.destroy();
    state.audios.a.pause();
    state.audios.b.pause();
    shell.setBack(null);
  }
  host?.remove();
  host = null;
  state = null;
}

/** Disables "Re-analyze … the same way" while that re-analysis runs. */
function setBusy(busy: boolean) {
  for (const node of host?.querySelectorAll<HTMLButtonElement>('.va-compare__method button') ?? [])
    setControlLocked(node, busy);
}

/** The take's date, or its name when both takes fall on one day. */
function dateOf(model: CompareModel, key: TakeKey) {
  const labels = pairLabels(
    { date: model.a.dateLabel ?? null, name: model.a.title ?? 'the older recording' },
    { date: model.b.dateLabel ?? null, name: model.b.title ?? 'the newer recording' }
  );
  return labels[key === 'a' ? 0 : 1];
}

/** Shows the active take's time, and whether it can play, in the transport. */
function syncTransport() {
  if (!state) return;
  const audio = state.audios[state.active];
  state.transport.setAudio(state.ready[state.active]);
  state.transport.setTime(audio.currentTime, audio.duration);
}

// Hearing the other take keeps the place: the same fraction of its duration, playing if the
// take switched away from was playing.
function hear(key: TakeKey) {
  if (!state || key === state.active) return;
  const from = state.audios[state.active];
  const to = state.audios[key];
  const playing = from.playing;
  const fraction = from.duration > 0 ? from.currentTime / from.duration : 0;
  from.pause();
  state.active = key;
  if (to.duration > 0) to.seek(fraction * to.duration);
  syncTransport();
  if (playing && state.ready[key]) togglePlay();
}

function togglePlay() {
  const current = state;
  if (!current) return;
  current.audios[current.active].toggle().catch(() => {
    if (state === current) current.transport.setPlaying(false);
  });
}

function audioFor(model: CompareModel, key: TakeKey) {
  const audio = new AudioController();
  audio.onTimeUpdate(() => {
    if (state?.active === key) syncTransport();
  });
  audio.onPlayingChange((playing) => {
    if (state?.active === key) state.transport.setPlaying(playing);
  });
  audio.onEnded(() => {
    if (state?.active === key) state.transport.setPlaying(false);
  });
  const url = model[key].hasAudio ? model[key].audioUrl : undefined;
  if (url) {
    audio.load(url).then(
      () => {
        if (state?.audios[key] !== audio) return;
        state.ready[key] = true;
        if (state.active === key) syncTransport();
      },
      (error) => console.warn('Compare audio did not load', error)
    );
  }
  return audio;
}

function transport(model: CompareModel) {
  const strip = player({
    clock: (seconds) => clock(seconds) ?? '0:00',
    keyTime: seekTimeFromKey,
    onToggle: togglePlay,
    onSpeed() {
      if (!state) return;
      const rate = state.audios[state.active].cycleSpeed();
      state.audios[state.active === 'a' ? 'b' : 'a'].setSpeed(rate);
      strip.setSpeed(rate);
    },
    onSeek(seconds) {
      state?.audios[state.active].seek(seconds);
    },
  });
  const choose = segmented<TakeKey>({
    label: 'Recording to hear',
    value: 'b',
    onChange: hear,
    options: [
      { value: 'a', label: 'Hear ' + dateOf(model, 'a') },
      { value: 'b', label: 'Hear ' + dateOf(model, 'b') },
    ],
  });
  return {
    strip,
    node: el('div', { class: 'va-compare__transport', children: [choose, strip.root] }),
  };
}

function overlaySection(model: CompareModel) {
  const canvas = el('canvas', {
    class: 'va-compare__canvas',
    attrs: {
      role: 'img',
      'aria-label':
        'Pitch and resonance of ' +
        dateOf(model, 'a') +
        ' and ' +
        dateOf(model, 'b') +
        ' over recording progress, 0 to 100%',
    },
  });
  const legend = chartLegend('neutral', [
    { sample: 'line', label: dateOf(model, 'b') },
    { sample: 'older', label: dateOf(model, 'a') },
  ]);
  return {
    canvas,
    node: el('section', {
      class: 'va-compare__overlay',
      attrs: { 'aria-label': 'Over the recording' },
      children: [sectionHeader({ title: 'Over the recording', controls: [legend] }), canvas],
    }),
  };
}

function movedRow(model: CompareModel, key: string, durationSeconds: number, mismatch: boolean) {
  const channel = CHANNEL_DISPLAY[key];
  const newer = C.headlineValue(model.b, key);
  const older = C.headlineValue(model.a, key);
  if (newer == null && older == null) return null;
  const { read, band, reading } = channelRead(
    key,
    newer,
    older,
    model.targets || {},
    model.margins || {},
    resonanceUnit()
  );
  const changed = C.methodChanged(model.a, model.b, key);
  const words =
    mismatch || changed || older == null || newer == null
      ? null
      : HL.deltaWords(read, Math.abs(newer - older), durationSeconds, dateOf(model, 'a'));
  return el('div', {
    class: 'va-compare__row',
    attrs: { 'data-metric': read.metric },
    children: [
      bandScale({
        metric: read.metric,
        size: 'inline',
        label: channel.label,
        value: newer,
        band,
        reading,
        unit: channel.unit,
        fallback: { min: channel.min, max: channel.max },
        older: changed && !mismatch ? null : older,
        format:
          read.unit === 'cm' ? (hz: number) => HL.valueText(SL.vtlCm(hz) ?? 0, 'cm') : undefined,
      }),
      mismatch && read.prior != null
        ? el('p', {
            class: 'va-caption',
            text: dateOf(model, 'a') + ', ' + HL.valueText(read.prior, read.unit),
          })
        : null,
      changed
        ? methodNote(
            model,
            olderMethodTake(model, key),
            'The two recordings were measured with different analysis versions or settings.'
          )
        : words
          ? delta(words)
          : null,
    ],
  });
}

function pitchRangeNote(model: CompareModel) {
  const a = Number(model.a.method_versions?.pitch_range);
  const b = Number(model.b.method_versions?.pitch_range);
  if (!(a >= 1 && b >= 1) || a === b) return null;
  return methodNote(
    model,
    a < b ? 'a' : 'b',
    Math.min(a, b) === 1 && Math.max(a, b) >= 2
      ? 'Pitch range now measures the gap between the 5th and 95th percentiles of voiced pitch. The earlier method used the lowest and highest frames.'
      : 'The two recordings were measured with different pitch range methods.'
  );
}

function olderMethodTake(model: CompareModel, key: string): TakeKey {
  const a = Number(model.a.method_versions?.[key] ?? 0);
  const b = Number(model.b.method_versions?.[key] ?? 0);
  return Number.isFinite(a) && Number.isFinite(b) && b < a ? 'b' : 'a';
}

function methodNote(model: CompareModel, take: TakeKey, text: string) {
  return el('div', {
    class: 'va-compare__method',
    children: [
      chip({ text: 'Method changed' }),
      el('p', { class: 'va-caption', text }),
      button({
        label: 'Re-analyze ' + dateOf(model, take) + ' the same way',
        kind: 'secondary',
        dense: true,
        onPress: () => model.onReanalyze?.(model[take].id),
      }),
    ],
  });
}

function resonanceScaleRow(model: CompareModel, mismatch: boolean) {
  const cmp = C.compareResonanceScale(model.a, model.b);
  if (!cmp) return null;
  const labelA = dateOf(model, 'a');
  const labelB = dateOf(model, 'b');
  const fmt = (v: number | null) => (v == null ? '—' : v.toFixed(2) + '×');
  const head = el('div', {
    class: 'bs-head',
    children: [
      el('span', { class: 'bs-label', text: 'Resonance scale' }),
      el('span', { class: 'bs-value', text: fmt(cmp.newer) }),
    ],
  });
  let detail: HTMLElement | null = null;
  if (cmp.changed) {
    detail = methodNote(
      model,
      olderMethodTake(model, 'resonance_scale'),
      'The two recordings were measured with different resonance scale methods.'
    );
  } else if (cmp.deltaPct != null) {
    const rounded = Math.round(cmp.deltaPct * 10) / 10;
    const text = cmp.steady
      ? 'steady since ' + labelA + ' (' + fmt(cmp.older) + ' → ' + fmt(cmp.newer) + ')'
      : (rounded > 0 ? '+' + rounded.toFixed(1) + '% brighter' : rounded.toFixed(1) + '% darker') +
        ' than ' +
        labelA +
        ' (' +
        fmt(cmp.older) +
        ' → ' +
        fmt(cmp.newer) +
        ')';
    detail = delta({ kind: cmp.steady ? 'steady' : 'plain', text });
  } else if (!mismatch || cmp.newer == null || cmp.older == null) {
    const notes: string[] = [];
    if (cmp.older == null) notes.push(labelA + ': ' + (cmp.olderNote ?? 'not measured'));
    if (cmp.newer == null) notes.push(labelB + ': ' + (cmp.newerNote ?? 'not measured'));
    detail = el('p', { class: 'va-caption', text: 'Withheld — ' + notes.join('; ') + '.' });
  }
  return el('div', {
    class: 'va-compare__row',
    attrs: { 'data-metric': 'resonance_scale' },
    children: [
      head,
      mismatch && cmp.older != null
        ? el('p', { class: 'va-caption', text: labelA + ', ' + fmt(cmp.older) })
        : null,
      detail,
    ],
  });
}

function movedSection(model: CompareModel) {
  const duration = Math.min(C.recordingDuration(model.a), C.recordingDuration(model.b));
  const setup = C.setupWarning(model.a.audio_info, model.b.audio_info);
  const rows = KEYS.map((key) => movedRow(model, key, duration, !!setup)).filter(
    (row): row is HTMLDivElement => row !== null
  );
  const scaleRow = resonanceScaleRow(model, !!setup);
  if (scaleRow) rows.push(scaleRow);
  const legend = chartLegend('neutral', [
    { sample: 'dot', label: dateOf(model, 'b') },
    { sample: 'older-dot', label: dateOf(model, 'a') },
  ]);
  return el('section', {
    class: 'va-compare__moved',
    attrs: { 'aria-label': 'What moved' },
    children: [
      sectionHeader({ title: 'What moved', controls: [legend] }),
      setup
        ? el('div', {
            class: 'va-compare__method',
            children: [
              chip({ text: 'Recording setup ' + setup.kind }),
              el('p', {
                class: 'va-caption',
                text:
                  setup.kind === 'changed'
                    ? setup.reason + ' We can’t tell whether your voice changed.'
                    : setup.reason,
              }),
            ],
          })
        : null,
      ...(rows.length
        ? rows
        : [
            el('p', {
              class: 'va-caption',
              text: 'These recordings share no measurement to compare.',
            }),
          ]),
      pitchRangeNote(model),
    ],
  });
}

function markReference(id: string | null) {
  if (!state || !host) return;
  const { model } = state;
  const label = (side: TakeKey) =>
    dateOf(model, side) + (id === model[side].id ? ' (reference)' : '');
  const title = 'Compare ' + label('a') + ' and ' + label('b');
  state.heading.textContent = title;
  host.setAttribute('aria-label', title);
}

function render(model: CompareModel) {
  clear();
  const heading = el('h1', { class: 'va-compare__title', attrs: { tabindex: '-1' } });
  const close = button({ label: 'Close', kind: 'quiet', onPress: () => model.onClose?.() });
  close.classList.add('va-compare__close');
  const play = transport(model);
  const overlay = overlaySection(model);
  host = el('section', {
    class: 'va-compare',
    attrs: { id: 'studio-compare', 'data-block': 'compare' },
    children: [
      el('div', { class: 'va-compare__head', children: [heading, close] }),
      play.node,
      overlay.node,
      movedSection(model),
    ],
  });
  state = {
    model,
    heading,
    audios: { a: audioFor(model, 'a'), b: audioFor(model, 'b') },
    ready: { a: false, b: false },
    active: 'b',
    overlay: new CompareOverlay(overlay.canvas, model),
    transport: play.strip,
  };
  markReference(model.reference ?? null);
  document.getElementById('dashboard-main')?.prepend(host);
  syncTransport();
  state.overlay.draw();
  shell.setBack({ label: 'Recordings', title: 'Compare', onBack: () => model.onClose?.() });
  // The library, and the Compare that opened this, is hidden now.
  if (document.activeElement === document.body || !document.activeElement?.isConnected)
    heading.focus();
  return host;
}

export const compare = { render, clear, setBusy, markReference };
