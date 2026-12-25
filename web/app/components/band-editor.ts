/*
 * The band editor (SETTINGS.md "Targets"): one metric's band on a fixed hero-size band-scale with
 * two handles, two number fields, the last recording's dot and its sentence, the provenance
 * caption and, while the band is custom, the profile's band as an outline. Values are in the
 * unit shown ("Hz", "cm" or "ST"); the scale runs low to high from left to right.
 */
import { el } from '../shared/dom-helpers';
import { place, type Domain } from './band-domain';
import { button } from './button';
import { explainControl } from './explain-control';
import { numberField } from './field';
import type { BandReading, Range } from './status-pill';

const KEY_SETTLE_MS = 400;
type Edge = 'low' | 'high';

export interface BandEditorProps {
  metric: 'pitch' | 'resonance' | 'expressiveness';
  name: string;
  detail: string;
  unit: string;
  scale: Domain;
  /** Where the handles may go: the scale, narrowed to the values a band may hold. */
  limits: Domain;
  /** One arrow-key step; Shift moves ten. */
  step: number;
  band: Range;
  /** The profile's band, drawn as an outline while the band is custom. */
  reference: Range | null;
  last: { value: number; reading: BandReading; sentence: string } | null;
  caption: string;
  note: string | null;
  /** Why a band typed into the fields cannot be saved, or null. */
  validate(band: Range): string | null;
  /** Saves a band: on drag end, after arrow keys settle, or on a field change. */
  onCommit(band: Range): void;
  onExplain(this: void, opener: HTMLButtonElement): void;
  reset: { label: string; onPress(this: void): void } | null;
  /** The save status shown beside the name. */
  status: HTMLElement;
}

const percent = (fraction: number) => Math.round(fraction * 10000) / 100 + '%';

export function bandEditor(props: BandEditorProps): HTMLElement {
  const { scale, limits, step, unit, last } = props;
  const decimals = step < 1 ? 1 : 0;
  const text = (v: number) => v.toFixed(decimals) + ' ' + unit;
  const at = (v: number) => percent(place(v, scale).fraction);
  const current: Range = { ...props.band };
  let settle: number | undefined;

  const track = el('div', { class: 'bs-track' });
  const band = el('span', { class: 'bs-band' });
  const connector = el('span', { class: 'bs-connector' });
  const handles = { low: handle('low'), high: handle('high') };
  track.append(el('span', { class: 'bs-rail' }));
  if (props.reference) {
    track.append(
      el('span', {
        class: 'va-band-editor__ref',
        style: `left:${at(props.reference.low)};width:calc(${at(props.reference.high)} - ${at(props.reference.low)})`,
      })
    );
  }
  track.append(band, connector);
  if (last) track.append(el('span', { class: 'bs-dot', style: `left:${at(last.value)}` }));
  track.append(handles.low, handles.high);

  const fields = { low: field('low'), high: field('high') };

  function handle(edge: Edge) {
    const node = el('span', {
      class: 'va-band-editor__handle',
      attrs: {
        role: 'slider',
        tabindex: '0',
        'aria-label': `${props.name} band, ${edge} edge`,
        'data-focus': `${props.metric}-${edge}-handle`,
      },
    });
    node.addEventListener('keydown', (event) => {
      const direction = (
        { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 } as Record<string, number>
      )[event.key];
      if (!direction) return;
      event.preventDefault();
      window.clearTimeout(settle);
      move(edge, current[edge] + direction * step * (event.shiftKey ? 10 : 1));
    });
    node.addEventListener('keyup', () => {
      window.clearTimeout(settle);
      settle = window.setTimeout(commit, KEY_SETTLE_MS);
    });
    node.addEventListener('pointerdown', (event) => {
      event.preventDefault();
      node.setPointerCapture(event.pointerId);
      node.focus();
    });
    node.addEventListener('pointermove', (event) => {
      if (!node.hasPointerCapture(event.pointerId)) return;
      const rect = track.getBoundingClientRect();
      move(edge, scale.min + ((event.clientX - rect.left) / rect.width) * (scale.max - scale.min));
    });
    node.addEventListener('pointerup', commit);
    node.addEventListener('pointercancel', commit);
    return node;
  }

  function field(edge: Edge) {
    const node = numberField({
      label: `${props.name} band, ${edge} edge`,
      unit,
      value: current[edge],
      step,
      validate: (value) => props.validate({ ...current, [edge]: value }),
      onSave: (value) => {
        current[edge] = value;
        paint();
        // Tab fires change before focus reaches the next control, and a commit draws the editor
        // again. It waits for that move, so the control Tab was going to is still there.
        window.clearTimeout(settle);
        settle = window.setTimeout(commit);
      },
    });
    node.querySelector('input')!.setAttribute('data-focus', `${props.metric}-${edge}-field`);
    return node;
  }

  function move(edge: Edge, raw: number) {
    const snapped = Number((Math.round(raw / step) * step).toFixed(decimals));
    const low = edge === 'low' ? limits.min : current.low + step;
    const high = edge === 'high' ? limits.max : current.high - step;
    current[edge] = Number(Math.min(high, Math.max(low, snapped)).toFixed(decimals));
    paint();
  }

  function commit() {
    window.clearTimeout(settle);
    if (current.low !== props.band.low || current.high !== props.band.high)
      props.onCommit({ ...current });
  }

  function paint() {
    band.style.left = at(current.low);
    band.style.width = `calc(${at(current.high)} - ${at(current.low)})`;
    const side = !last
      ? null
      : last.value < current.low
        ? 'low'
        : last.value > current.high
          ? 'high'
          : null;
    band.toggleAttribute('data-inside', last !== null && side === null);
    connector.hidden = side === null;
    if (last && side) {
      const [from, to] = side === 'low' ? [last.value, current.low] : [current.high, last.value];
      connector.style.left = at(from);
      connector.style.width = `calc(${at(to)} - ${at(from)})`;
      connector.setAttribute('data-status', last.reading.state === 'out' ? 'out' : 'near');
    }
    for (const edge of ['low', 'high'] as const) {
      const node = handles[edge];
      node.style.left = at(current[edge]);
      node.setAttribute('aria-valuemin', String(edge === 'low' ? limits.min : current.low + step));
      node.setAttribute(
        'aria-valuemax',
        String(edge === 'high' ? limits.max : current.high - step)
      );
      node.setAttribute('aria-valuenow', String(current[edge]));
      node.setAttribute('aria-valuetext', text(current[edge]));
      const input = fields[edge].querySelector('input')!;
      if (Number(input.value) !== current[edge]) input.value = String(current[edge]);
    }
  }
  paint();
  const explain = explainControl({ metric: props.name.toLowerCase(), onPress: props.onExplain });
  explain.setAttribute('data-focus', props.metric + '-explain');

  return el('section', {
    class: 'va-band-editor',
    attrs: { 'data-metric': props.metric, 'aria-label': props.name + ' band' },
    children: [
      el('div', {
        class: 'va-band-editor__head',
        children: [
          el('h3', {
            class: 'va-band-editor__name',
            children: [
              el('span', { text: props.name }),
              el('span', { class: 'va-band-editor__detail', text: props.detail }),
            ],
          }),
          explain,
          props.status,
        ],
      }),
      el('div', {
        class: 'va-band-scale',
        attrs: { 'data-size': 'hero', 'data-metric': props.metric },
        children: [track],
      }),
      el('div', {
        class: 'va-band-fields',
        children: [
          fields.low,
          el('span', { class: 'va-band-fields__to', text: 'to' }),
          fields.high,
        ],
      }),
      el('p', { class: 'va-caption', text: props.caption }),
      last ? el('p', { class: 'va-band-editor__last', text: last.sentence }) : null,
      props.note ? el('p', { class: 'va-band-editor__note', text: props.note }) : null,
      props.reset ? resetButton(props.metric, props.reset) : null,
    ],
  });
}

function resetButton(metric: string, reset: { label: string; onPress(this: void): void }) {
  const node = button({ label: reset.label, kind: 'quiet', dense: true, onPress: reset.onPress });
  node.setAttribute('data-focus', metric + '-reset');
  return node;
}
