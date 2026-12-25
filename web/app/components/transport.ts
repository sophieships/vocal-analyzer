/*
 * Transport (PRACTICE.md decisions 7 and 8): while a take runs it takes the tab bar's place. On the
 * left, a title and a caption until the voice starts ("Ready" / "Press Start or Space."), then the
 * time since the voice started and, in Guide, how long the voice has been inside the band; in the
 * action circle's place, a 72 px circle that starts and stops the take, its name under it; on the
 * right, the microphone's name or the take's state word, the input level and the Settings button.
 * The time in the band is a growing duration, never a percentage. In a recap (data-recap) the circle
 * and the right end give way to the recap's actions (setActions).
 */
import { el, setText } from '../shared/dom-helpers';
import { icon } from './icons';
import type { RangeName } from './status-pill';

export interface TransportFrame {
  /** Seconds since the first voiced frame; null before it, while the title and caption show. */
  elapsedS: number | null;
  /** Seconds inside the band, shown only in Guide; null hides it. */
  inBandS: number | null;
  /** What that band is called: the learner's own or an exercise's target. */
  range: RangeName;
  /** The input level, 0 to 1. */
  level: number;
}

/**
 * `clock` writes seconds as m:ss; `onPress` gets the click, whose detail counts a double click;
 * `settings` is the control at the right end.
 */
export function transport(props: {
  clock(seconds: number): string;
  onPress(event: MouseEvent): void;
  settings: HTMLElement;
}) {
  const title = el('span', { class: 'va-transport__title', text: 'Ready' });
  // The caption is announced: the state's line, or a message the host writes into it.
  const caption = el('p', { class: 'va-transport__caption', attrs: { role: 'status' } });
  const time = el('span', { class: 'va-transport__time', attrs: { hidden: '' } });
  const band = el('span', { class: 'va-transport__band', attrs: { hidden: '' } });
  const disc = el('span', {
    class: 'va-transport__disc',
    attrs: { 'aria-hidden': 'true' },
    children: [icon('mic', 24)],
  });
  const label = el('span', { class: 'va-transport__label', text: 'Start' });
  const button = el('button', {
    class: 'va-transport__circle',
    attrs: { type: 'button' },
    on: { click: (event) => props.onPress(event as MouseEvent) },
    children: [disc, label],
  });
  const device = el('span', { class: 'va-transport__device', attrs: { hidden: '' } });
  const word = el('span', { class: 'va-transport__word', attrs: { hidden: '' } });
  const fill = el('span', { class: 'va-transport__fill' });
  const meter = el('span', {
    class: 'va-transport__level',
    attrs: { 'aria-hidden': 'true', hidden: '' },
    children: [fill],
  });
  props.settings.classList.add('va-transport__settings');
  const root = el('div', {
    class: 'va-transport',
    children: [
      el('div', { class: 'va-transport__left', children: [title, time, band, caption] }),
      button,
      el('div', { class: 'va-transport__right', children: [device, word, meter, props.settings] }),
    ],
  });
  let running = false;
  let idleLabel = 'Start';
  // Try again's circle turns back; Start's is the microphone.
  const idleIcon = (): 'mic' | 'rotate-ccw' => (idleLabel === 'Try again' ? 'rotate-ccw' : 'mic');
  let lead = '';
  // The caption's text as this component last wrote it; anything else there is the host's message.
  let written = '';
  function write(line: string) {
    written = line;
    caption.textContent = line;
  }
  function setLevel(value: number | null) {
    meter.hidden = value === null;
    const width = Math.round(Math.max(0, Math.min(1, value ?? 0)) * 100) + '%';
    if (fill.style.width !== width) fill.style.width = width;
  }
  return {
    root,
    button,
    caption,
    /** Running shows Stop; otherwise the circle reads its idle label. */
    setRunning(next: boolean) {
      if (next === running) return;
      running = next;
      root.toggleAttribute('data-running', next);
      setText(label, next ? 'Stop' : idleLabel);
      disc.replaceChildren(icon(next ? 'square' : idleIcon(), 24));
    },
    /** What the circle reads while no take runs: Start, or Try again after a refusal or a take with no voice. */
    setIdleLabel(text: string) {
      idleLabel = text;
      if (!running) {
        setText(label, text);
        disc.replaceChildren(icon(idleIcon(), 24));
      }
    },
    /**
     * The title and caption in the time's place. A repeat of the same pair leaves the caption alone,
     * so a message the host wrote there stays until the state changes; `keepMessage` keeps one
     * through the change too, as when the take that wrote it ends.
     */
    setLead(text: string, line: string, keepMessage = false) {
      if (text + '\n' + line === lead) return;
      lead = text + '\n' + line;
      root.removeAttribute('data-clock');
      title.hidden = false;
      time.hidden = band.hidden = true;
      setText(title, text);
      if (!keepMessage || !caption.textContent || caption.textContent === written) write(line);
    },
    /** A new caption under whatever the left shows, written once per change. */
    setCaption(line: string) {
      if ('\n\n' + line === lead) return;
      lead = '\n\n' + line;
      write(line);
    },
    /** The right end: the microphone's name or the take's state word; null hides each. */
    setRight(next: { device: string | null; word: string | null }) {
      device.hidden = next.device === null;
      setText(device, next.device ?? '');
      word.hidden = next.word === null;
      setText(word, next.word ?? '');
    },
    /** The input level, 0 to 1; null hides the meter. */
    setLevel,
    /** The recap's actions, at the end; they show only while the root has data-recap. */
    setActions(bar: HTMLElement) {
      bar.classList.add('va-transport__actions');
      root.append(bar);
    },
    render(frame: TransportFrame) {
      setLevel(frame.level);
      if (frame.elapsedS === null) return;
      // The first voiced frame changes the state: the time replaces the title and the caption clears.
      if (!root.hasAttribute('data-clock')) {
        root.setAttribute('data-clock', '');
        lead = '';
        title.hidden = true;
        time.hidden = false;
        write('');
      }
      setText(time, props.clock(frame.elapsedS));
      band.hidden = frame.inBandS === null;
      setText(
        band,
        frame.inBandS === null ? '' : props.clock(frame.inBandS) + ' inside ' + frame.range
      );
    },
  };
}
