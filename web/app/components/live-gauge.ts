/*
 * The live gauge (DESIGN-COMPONENTS.md §4, live variant): the band-scale stood upright, higher
 * values higher. The band is a zone across the full width that fills while the value is inside;
 * outside it, the edge to reach shows as a line in the near or out color. The marker is a dot at
 * the right-hand end of the trace with a guide line across the width. The domain follows D10 and
 * is set once per take (setScale), so it never moves while the person speaks; a value beyond it
 * pins the marker to the edge and keeps its own number with an over- or under-range cue.
 * "Now" sits at 86 % of the width, or at 62 % for a moving contour so the path ahead shows. The
 * pill, the zone and the edge to reach change only after a state has held for 150 ms, and while
 * the voice is silent the number and the pill stay, dimmed (PRACTICE.md decision 3). The number
 * changes at a readable rate: at most every 200 ms, and only for a move of 2 or more in the
 * canonical unit. The number and the pill always come from the same frame (render).
 * It has three phases (data-phase): idle shows the name row and the placeholder "– – –" with no
 * pill, and from 640 px the empty plot (band-scale.css); armed (a take started, nothing heard yet)
 * shows the empty plot with its edge numbers at every width; live shows the number, the pill and
 * the trace. The host's notes say in data-when which phases show them.
 */
import { el, setAttr, setText, svgEl } from '../shared/dom-helpers';
import { domainFor, overflowText, place, type Domain } from './band-domain';
import { drawReference, referenceNodes, type ReferenceMark } from './personal-reference';
import { setStatusPill, statusPill, type BandReading, type Range } from './status-pill';

/** What a gauge or a figure shows before it has a value. */
export const PLACEHOLDER = '– – –';

export interface LiveScale {
  band: Range | null;
  /** The band's effective near boundary (bandReading). */
  near: Range | null;
  /** A moving contour's prescribed points plus tolerance; the gauge then draws no zone. */
  contour: Range | null;
  fallback: Domain;
}
export interface LiveFrame {
  /** The paced number; null while nothing has been heard. */
  value: number | null;
  /** The marker's per-frame position; null keeps it where it was. */
  marker: number | null;
  /** A secondary hollow mark at the marker's column, such as the recent median; null hides it. */
  center?: number | null;
  reading: BandReading;
  /** A posture gauge's recent spread, drawn as a ribbon. */
  spread?: Range | null;
  /** The trace as an SVG path in the plot's 0–100 box, from the host's trace samples. */
  trace: string;
  /** A moving contour's tolerance ribbon and dashed center line in the plot's 0–100 box; inside while the voice is on it. */
  ribbon?: { area: string; center: string; inside: boolean } | null;
  /** The frame's time in ms, for the 150 ms state hold; Date.now() when left out. */
  atMs?: number;
}
export interface LiveGauge {
  root: HTMLElement;
  value: HTMLElement;
  pill: HTMLElement;
  plot: HTMLElement;
  domain(): Domain;
  setScale(scale: LiveScale): void;
  render(frame: LiveFrame): void;
  /** A silent frame mid-take: the trace moves on, the number and the pill hold, dimmed. */
  unvoiced(frame: Pick<LiveFrame, 'trace'>): void;
  /** No number to show: at rest, or `armed` once a take has started and waits for a voice. */
  idle(state: { armed: boolean }): void;
  /** Where "now" sits across the plot, in percent. */
  nowX(): number;
  setReference(mark: ReferenceMark): void;
}

const percent = (fraction: number) => Math.round(fraction * 10000) / 100 + '%';
/** The number re-renders at most this often, so it changes no faster than it can be read. */
const NUMBER_MIN_MS = 200;
/** ... and only for a move of at least this much, in the canonical unit (Hz). */
const NUMBER_MIN_MOVE = 2;

function setTop(node: HTMLElement, top: string, height?: string) {
  if (node.style.top !== top) node.style.top = top;
  if (height !== undefined && node.style.height !== height) node.style.height = height;
}

function show(node: HTMLElement | SVGElement, on: boolean) {
  if (on === node.hasAttribute('hidden')) {
    if (on) node.removeAttribute('hidden');
    else node.setAttribute('hidden', '');
  }
}

/** The state a gauge shows: a new state shows once it has held for `holdMs`. */
function stateHold(holdMs: number) {
  let shown: BandReading['state'] = 'none';
  let pending: BandReading['state'] = 'none';
  let since = 0;
  return {
    next(state: BandReading['state'], atMs: number) {
      if (state !== pending) {
        pending = state;
        since = atMs;
      }
      if (state !== shown && atMs - since >= holdMs) shown = state;
      return shown;
    },
    reset() {
      shown = pending = 'none';
    },
  };
}

/**
 * `numeral` writes a canonical value (Hz) in the unit on show, and `unit` names that unit. The name
 * row carries `name`, `tag` (a chip such as "Experimental") and `explain`; `notes` are
 * the lines under the readout, each with a `data-when` listing the phases it shows in.
 */
export function liveGauge(props: {
  metric: 'pitch' | 'resonance';
  name: string;
  numeral: (value: number) => string;
  unit: () => string;
  tag?: HTMLElement | null;
  explain?: HTMLElement | null;
  notes?: HTMLElement[];
}): LiveGauge {
  const format = (v: number) => props.numeral(v) + ' ' + props.unit();
  let domain: Domain = { min: 0, max: 1 };
  let scale: LiveScale | null = null;
  let mark: ReferenceMark = { variant: 'none' };
  let now = 86;
  const hold = stateHold(150);
  let shown: BandReading = { state: 'none', side: null, text: '', near: null };
  const top = (value: number) => percent(1 - place(value, domain).fraction);
  const span = (range: Range) =>
    percent(place(range.high, domain).fraction - place(range.low, domain).fraction);
  const zone = el('div', { class: 'lg-zone' });
  const edges = [el('span', { class: 'lg-edge' }), el('span', { class: 'lg-edge' })];
  const target = el('div', { class: 'lg-target', attrs: { hidden: '' } });
  const spread = el('div', { class: 'lg-spread', attrs: { hidden: '' } });
  const reference = referenceNodes();
  // The number on show and when it last changed (the readout's rate).
  let number: number | null = null;
  let numberAtMs = 0;
  const trace = svgEl('path', {
    class: 'lg-trace-line',
    d: '',
    'vector-effect': 'non-scaling-stroke',
  });
  const ribbonArea = svgEl('path', { class: 'lg-ribbon', d: '' });
  const ribbonCenter = svgEl('path', {
    class: 'lg-ribbon-center',
    d: '',
    'vector-effect': 'non-scaling-stroke',
  });
  const traceBox = svgEl('svg', {
    class: 'lg-trace',
    viewBox: '0 0 100 100',
    preserveAspectRatio: 'none',
  });
  traceBox.append(ribbonArea, ribbonCenter, trace);
  const guide = el('div', { class: 'lg-guide', attrs: { hidden: '' } });
  const marker = el('div', { class: 'lg-marker', attrs: { hidden: '' } });
  const center = el('div', { class: 'lg-center', attrs: { hidden: '' } });
  const plot = el('div', {
    class: 'lg-plot',
    attrs: { 'aria-hidden': 'true' },
    children: [
      zone,
      ...edges,
      target,
      spread,
      reference.spread,
      reference.line,
      traceBox,
      guide,
      center,
      marker,
      reference.label,
    ],
  });
  const value = el('span', { class: 'lg-value' });
  const unitLabel = el('span', { class: 'lg-unit', text: props.unit() });
  const overflow = el('span', { class: 'lg-overflow', attrs: { hidden: '' } });
  const pill = statusPill({ state: 'none', side: null, text: '', near: null });
  const root = el('div', {
    class: 'va-gauge',
    attrs: { 'data-metric': props.metric, 'data-status': 'none', 'data-phase': 'idle' },
    children: [
      el('p', {
        class: 'lg-name',
        children: [
          el('span', { class: 'lg-name__label', text: props.name }),
          props.tag ?? null,
          props.explain ?? null,
        ],
      }),
      el('div', {
        class: 'va-gauge__readout',
        children: [
          el('span', {
            class: 'lg-number',
            children: [
              el('span', {
                class: 'lg-placeholder',
                text: PLACEHOLDER,
                attrs: { 'aria-hidden': 'true' },
              }),
              value,
              unitLabel,
              overflow,
            ],
          }),
          pill,
        ],
      }),
      ...(props.notes ?? []),
      plot,
    ],
  });

  function drawBand() {
    const band = scale?.contour ? null : (scale?.band ?? null);
    show(zone, !!band);
    edges.forEach((edge, i) => {
      const at = band ? (i ? band.low : band.high) : null;
      show(edge, at !== null);
      if (at !== null) {
        setTop(edge, top(at));
        setText(edge, props.numeral(at));
      }
    });
    if (band) setTop(zone, top(band.high), span(band));
  }

  return {
    root,
    value,
    pill,
    plot,
    domain: () => domain,
    nowX: () => now,
    setScale(next) {
      scale = next;
      now = next.contour ? 62 : 86;
      root.style.setProperty('--lg-now', now + '%');
      domain = domainFor(next.band, {
        near: next.near,
        contour: next.contour,
        fallback: next.fallback,
      });
      setText(unitLabel, props.unit());
      drawBand();
      drawReference(reference, mark, domain, format);
    },
    render(frame) {
      const atMs = frame.atMs ?? Date.now();
      // The number and the pill come from one frame, so the pill's distance is the number's. A
      // state that has held 150 ms shows with the number of a frame in it, once the number may
      // change (200 ms after its last change); within a state the number moves only by 2 or more
      // and the pill moves with it. While a new state waits out its hold both stay, unless the
      // pill names no state yet.
      const settled = hold.next(frame.reading.state, atMs) === frame.reading.state;
      const turned = settled && frame.reading.state !== shown.state;
      const due = number === null || atMs - numberAtMs >= NUMBER_MIN_MS;
      const far =
        number === null ||
        (frame.value !== null && Math.abs(frame.value - number) >= NUMBER_MIN_MOVE);
      const moved =
        frame.value !== null &&
        frame.value !== number &&
        due &&
        (turned || (far && (settled || shown.state === 'none')));
      if (moved) {
        number = frame.value;
        numberAtMs = atMs;
      }
      if (settled && (moved || frame.value === number || frame.value === null))
        shown = frame.reading;
      const reading = shown;
      const inside = reading.state === 'in' && !!scale?.band && !scale.contour;
      setAttr(root, 'data-status', reading.state);
      setAttr(root, 'data-voiced', 'true');
      if (inside !== zone.hasAttribute('data-inside')) zone.toggleAttribute('data-inside', inside);
      // The gauge goes live with its first number; until then it stays idle or armed.
      if (number !== null) setAttr(root, 'data-phase', 'live');
      setText(value, number === null ? '' : props.numeral(number));
      setText(unitLabel, props.unit());
      const over = number === null ? null : place(number, domain).overflow;
      show(overflow, !!over);
      setText(overflow, overflowText(over));
      setStatusPill(pill, reading);
      const edge =
        scale?.band && !scale.contour && reading.side
          ? reading.side === 'under'
            ? scale.band.low
            : scale.band.high
          : null;
      show(target, edge !== null);
      if (edge !== null) {
        setTop(target, top(edge));
        setAttr(target, 'data-status', reading.state === 'out' ? 'out' : 'near');
      }
      const ribbon = frame.ribbon ?? null;
      setAttr(ribbonArea, 'd', ribbon?.area ?? '');
      setAttr(ribbonCenter, 'd', ribbon?.center ?? '');
      if (!!ribbon?.inside !== ribbonArea.hasAttribute('data-inside'))
        ribbonArea.toggleAttribute('data-inside', !!ribbon?.inside);
      const spreadRange = frame.spread ?? null;
      show(spread, !!spreadRange);
      if (spreadRange) setTop(spread, top(spreadRange.high), span(spreadRange));
      if (frame.marker !== null) {
        const at = place(frame.marker, domain);
        setTop(marker, percent(1 - at.fraction));
        setTop(guide, percent(1 - at.fraction));
        if (at.overflow) setAttr(marker, 'data-overflow', at.overflow);
        else if (marker.hasAttribute('data-overflow')) marker.removeAttribute('data-overflow');
      }
      show(marker, frame.value !== null);
      show(guide, frame.value !== null);
      const median = frame.center ?? null;
      show(center, median !== null);
      if (median !== null) setTop(center, top(median));
      setAttr(trace, 'd', frame.trace);
    },
    unvoiced(frame) {
      setAttr(root, 'data-voiced', 'false');
      setAttr(trace, 'd', frame.trace);
    },
    idle({ armed }) {
      hold.reset();
      number = null;
      shown = { state: 'none', side: null, text: '', near: null };
      setAttr(root, 'data-status', 'none');
      setAttr(root, 'data-voiced', 'true');
      setAttr(root, 'data-phase', armed ? 'armed' : 'idle');
      zone.removeAttribute('data-inside');
      setText(value, '');
      show(overflow, false);
      setStatusPill(pill, shown);
      for (const node of [target, spread, marker, guide, center]) show(node, false);
      for (const path of [trace, ribbonArea, ribbonCenter]) setAttr(path, 'd', '');
    },
    setReference(next) {
      mark = next;
      drawReference(reference, mark, domain, format);
    },
  };
}
