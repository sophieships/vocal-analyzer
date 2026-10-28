/*
 * Transport (PRACTICE.md decisions 7 and 8): while a take runs it takes the tab bar's place. On the
 * left, the time since the voice started and, in Guide, how long the voice has been inside the
 * band; in the action circle's place, a 72 px circle that starts and stops the take; on the right,
 * the input level and "Recording". The time in the band is a growing duration, never a percentage.
 */
import { el, setText } from '../shared/dom-helpers';
import { icon } from './icons';

export interface TransportFrame {
  /** Seconds since the first voiced frame; 0 before it. */
  elapsedS: number;
  /** Seconds inside the band, shown only in Guide; null hides it. */
  inBandS: number | null;
  /** The input level, 0 to 1. */
  level: number;
}

/** `clock` writes seconds as m:ss; `onPress` gets the click, whose detail counts a double click. */
export function transport(props: { clock(seconds: number): string; onPress(event: MouseEvent): void }) {
  const time = el('span', { class: 'va-transport__time' });
  const band = el('span', { class: 'va-transport__band', attrs: { hidden: '' } });
  const disc = el('span', { class: 'va-transport__disc', attrs: { 'aria-hidden': 'true' }, children: [icon('mic', 24)] });
  const label = el('span', { class: 'va-transport__label', text: 'Start' });
  const button = el('button', { class: 'va-transport__circle', attrs: { type: 'button' },
    on: { click: event => props.onPress(event as MouseEvent) }, children: [disc, label] });
  const fill = el('span', { class: 'va-transport__fill' });
  const root = el('div', { class: 'va-transport', children: [
    el('div', { class: 'va-transport__left', children: [time, band] }),
    button,
    el('div', { class: 'va-transport__right', children: [
      el('span', { class: 'va-transport__level', attrs: { 'aria-hidden': 'true' }, children: [fill] }),
      el('span', { text: 'Recording' }),
    ] }),
  ] });
  let running = false;
  let idleLabel = 'Start';
  return {
    root, button,
    /** Running shows Stop, the time and the level; otherwise the circle reads Start. */
    setRunning(next: boolean) {
      if (next === running) return;
      running = next;
      root.toggleAttribute('data-running', next);
      setText(label, next ? 'Stop' : idleLabel);
      disc.replaceChildren(icon(next ? 'square' : 'mic', 24));
      setText(time, next ? props.clock(0) : '');
      if (!next) {
        band.hidden = true;
        fill.style.width = '0%';
      }
    },
    /** What the circle reads while no take runs: Start, or Try again after a refusal or a take with no voice. */
    setIdleLabel(text: string) {
      idleLabel = text;
      if (!running) setText(label, text);
    },
    render(frame: TransportFrame) {
      setText(time, props.clock(frame.elapsedS));
      band.hidden = frame.inBandS === null;
      setText(band, frame.inBandS === null ? '' : props.clock(frame.inBandS) + ' inside your band');
      const width = Math.round(Math.max(0, Math.min(1, frame.level)) * 100) + '%';
      if (fill.style.width !== width) fill.style.width = width;
    },
  };
}
