import { el, setText } from '../shared/dom-helpers';
import { icon } from './icons';
import { waveform } from './waveform';

interface PlayerProps {
  /** Formats a time in seconds for the times ("0:08"). */
  clock(seconds: number): string;
  /** The time a key press on the scrub moves to, or null when the key does not seek. */
  keyTime(key: string, shift: boolean, current: number, duration: number): number | null;
  onToggle(): void;
  /** The speed button: the reading's and Compare's transports have it; the saved take's card's has none. */
  onSpeed?(): void;
  onSeek(seconds: number): void;
  /** Loop phrase: with it, the transport has the toggle before the speed (the reading's; Compare's has none). */
  onLoop?(): void;
  /** The page ids of the reading's player (play-btn, scrub, speed-btn); Compare's transport has none. */
  ids?: boolean;
  /** The transport stays in its place at every width and never docks as the play bar (the saved take's card). */
  inline?: boolean;
  seekWithoutAudio?: boolean;
}

/** The transport's waveform bars. */
const WAVE_BARS = 160;

// Player (RECORDINGS-COMPONENTS.md, Play bar): Play, the elapsed time, the scrub, the total, Loop
// phrase where the transport has it, and the speed where it has one. From 640 px it is the reading's transport under the timeline's lanes, the scrub drawn as
// the recording's Waveform once setWaveform has its peaks; below that the stylesheet docks it above
// the tab bar as the 44 px play bar, "3:50 of 5:40" with the scrub as a 2 px progress line on its
// edge, unless it is `inline`.
export function player(props: PlayerProps) {
  let available = false;
  let current = 0;
  let duration = 0;
  const canSeek = () => duration > 0 && (available || props.seekWithoutAudio);
  let wave: ReturnType<typeof waveform> | null = null;
  const id = (name: string) => (props.ids ? { id: name } : {});
  const play = el('button', {
    class: 'va-player__play',
    attrs: { type: 'button', ...id('play-btn') },
    on: {
      click: () => {
        if (available) props.onToggle();
      },
    },
  });
  const fill = el('span', { class: 'va-player__fill' });
  const knob = el('span', { class: 'va-player__knob' });
  const scrub = el('div', {
    class: 'va-player__scrub',
    attrs: {
      ...id('scrub'),
      role: 'slider',
      tabindex: '0',
      'aria-label': 'Seek within recording',
      'aria-valuemin': '0',
    },
    children: [el('span', { class: 'va-player__rail', children: [fill] }), knob],
  });
  const now = el('span', { class: 'va-player__now' });
  const of = el('span', { class: 'va-player__of', text: 'of' });
  const total = el('span', { class: 'va-player__total' });
  let loopable = false;
  const loop = props.onLoop
    ? el('button', {
        class: 'va-player__loop',
        attrs: {
          type: 'button',
          ...id('loop-btn'),
          'aria-label': 'Loop phrase',
          title: 'Loop phrase',
          'aria-pressed': 'false',
        },
        children: [icon('repeat', 20)],
        on: {
          click: () => {
            if (available && loopable) props.onLoop!();
          },
        },
      })
    : null;
  const speed = props.onSpeed
    ? el('button', {
        class: 'va-player__speed',
        text: '1×',
        attrs: { type: 'button', ...id('speed-btn'), 'aria-label': 'Playback speed 1×' },
        on: { click: () => props.onSpeed!() },
      })
    : null;

  function seekFromPointer(clientX: number) {
    const rect = scrub.getBoundingClientRect();
    if (rect.width <= 0 || !canSeek()) return;
    props.onSeek(Math.max(0, Math.min(1, (clientX - rect.left) / rect.width)) * duration);
  }
  let dragging = false;
  scrub.addEventListener('pointerdown', (event) => {
    if (!canSeek()) return;
    dragging = true;
    if (scrub.setPointerCapture && event.pointerId != null)
      scrub.setPointerCapture(event.pointerId);
    seekFromPointer(event.clientX);
  });
  scrub.addEventListener('pointermove', (event) => {
    if (dragging) seekFromPointer(event.clientX);
  });
  scrub.addEventListener('pointerup', () => {
    dragging = false;
  });
  scrub.addEventListener('pointercancel', () => {
    dragging = false;
  });
  scrub.addEventListener('keydown', (event) => {
    if (!canSeek()) return;
    const next = props.keyTime(event.key, event.shiftKey, current, duration);
    if (next === null) return;
    event.preventDefault();
    props.onSeek(next);
  });

  function setPlaying(playing: boolean) {
    play.replaceChildren(icon(playing ? 'pause' : 'play', 20));
    play.setAttribute('aria-label', playing ? 'Pause' : 'Play');
  }
  function setTime(seconds: number, length: number) {
    current = seconds || 0;
    duration = length || 0;
    const pct =
      (duration > 0 ? Math.max(0, Math.min(1, current / duration)) * 100 : 0).toFixed(2) + '%';
    fill.style.width = pct;
    knob.style.left = pct;
    wave?.setProgress(duration > 0 ? current / duration : 0);
    scrub.setAttribute('aria-disabled', String(!canSeek()));
    scrub.setAttribute('aria-valuemax', String(Math.round(duration)));
    scrub.setAttribute('aria-valuenow', String(Math.round(current)));
    scrub.setAttribute('aria-valuetext', props.clock(current) + ' of ' + props.clock(duration));
    if (!available) return;
    setText(now, props.clock(current));
    setText(total, props.clock(duration));
  }
  function setAudio(on: boolean) {
    available = on;
    play.disabled = !on;
    if (speed) speed.disabled = !on;
    if (loop) loop.disabled = !on || !loopable;
    of.hidden = !on;
    setPlaying(false);
    setTime(current, duration);
    if (!on) {
      setText(now, 'No audio');
      setText(total, '');
    }
  }
  setAudio(false);

  const root = el('section', {
    class: props.inline ? 'va-player va-player--inline' : 'va-player',
    attrs: { 'aria-label': 'Player' },
    children: [play, now, of, scrub, total, loop, speed],
  });
  return {
    root,
    /** Space on the page plays or pauses, as Play does. */
    toggle(this: void) {
      if (available) props.onToggle();
    },
    setPlaying,
    setTime,
    setAudio,
    /** Draws the scrub as the recording's peak envelope (the timeline's waveform samples); null keeps the plain rail. */
    setWaveform(peaks: readonly number[] | null) {
      wave?.root.remove();
      wave = null;
      const loudest = peaks?.length ? Math.max(...peaks.map(Math.abs)) : 0;
      if (peaks && loudest > 0) {
        wave = waveform(
          peaks.map((peak) => Math.abs(peak) / loudest),
          WAVE_BARS
        );
        scrub.insertBefore(wave.root, knob);
        wave.setProgress(duration > 0 ? current / duration : 0);
      }
      scrub.toggleAttribute('data-wave', wave !== null);
    },
    /** Loop phrase's state: pressed while the loop is on; usable only with rows to loop. */
    setLoop(on: boolean, rows: boolean) {
      if (!loop) return;
      loopable = rows;
      loop.disabled = !available || !rows;
      loop.setAttribute('aria-pressed', String(on));
    },
    setSpeed(rate: number) {
      if (!speed) return;
      setText(speed, rate + '×');
      speed.setAttribute('aria-label', 'Playback speed ' + rate + '×');
    },
  };
}
