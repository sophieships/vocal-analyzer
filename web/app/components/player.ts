import { el, setText } from '../shared/dom-helpers';
import { button, iconButton } from './button';
import { icon } from './icons';

export interface PlayerRecording { name: string; caption: string }

interface PlayerProps {
  /** Formats a time in seconds for the times row ("0:08"). */
  clock(seconds: number): string;
  /** The time a key press on the scrub moves to, or null when the key does not seek. */
  keyTime(key: string, shift: boolean, current: number, duration: number): number | null;
  onToggle(): void;
  onSpeed(): void;
  onSeek(seconds: number): void;
  /** The reading's Re-analyze, More and name; a transport without them (Compare's) leaves these out. */
  onReanalyze?(): void;
  onMore?(opener: HTMLElement): void;
  /** The page ids of the reading's player (play-btn, transport-title, scrub, speed-btn, reanalyze-btn). */
  ids?: boolean;
}

// Player (STUDIO.md, Player): Play, the scrub with the times under it, and the speed. On desktop
// it is the reading's Transport card with the recording's name, Re-analyze and More; on phone
// the stylesheet docks it above the tab bar as the 69 px strip and hides those three.
export function player(props: PlayerProps) {
  let available = false;
  let current = 0;
  let duration = 0;
  const id = (name: string) => (props.ids ? { id: name } : {});
  const play = el('button', { class: 'va-player__play', attrs: { type: 'button', ...id('play-btn') },
    on: { click: () => { if (available) props.onToggle(); } } });
  const title = el('p', { class: 'va-player__name', attrs: id('transport-title') });
  const caption = el('p', { class: 'va-player__caption' });
  const fill = el('span', { class: 'va-player__fill' });
  const knob = el('span', { class: 'va-player__knob' });
  const scrub = el('div', { class: 'va-player__scrub', attrs: { ...id('scrub'), role: 'slider', tabindex: '0',
    'aria-label': 'Seek within recording', 'aria-valuemin': '0' },
  children: [el('span', { class: 'va-player__rail', children: [fill, knob] })] });
  const now = el('span', { class: 'va-player__now' });
  const total = el('span', { class: 'va-player__total' });
  const speed = el('button', { class: 'va-player__speed', text: '1×',
    attrs: { type: 'button', ...id('speed-btn'), 'aria-label': 'Playback speed 1×' }, on: { click: () => props.onSpeed() } });
  const reanalyze = button({ label: 'Re-analyze', kind: 'secondary', dense: true, disabled: true, onPress: () => props.onReanalyze?.() });
  if (props.ids) reanalyze.id = 'reanalyze-btn';
  reanalyze.classList.add('va-player__desktop');
  const more = iconButton('ellipsis', 'More for Recording');
  more.classList.add('va-player__desktop');
  more.addEventListener('click', () => props.onMore?.(more));
  const reading = !!props.onReanalyze;

  function seekFromPointer(clientX: number) {
    const rect = scrub.getBoundingClientRect();
    if (rect.width <= 0 || !duration) return;
    props.onSeek(Math.max(0, Math.min(1, (clientX - rect.left) / rect.width)) * duration);
  }
  let dragging = false;
  scrub.addEventListener('pointerdown', event => {
    if (!available) return;
    dragging = true;
    if (scrub.setPointerCapture && event.pointerId != null) scrub.setPointerCapture(event.pointerId);
    seekFromPointer(event.clientX);
  });
  scrub.addEventListener('pointermove', event => { if (dragging) seekFromPointer(event.clientX); });
  scrub.addEventListener('pointerup', () => { dragging = false; });
  scrub.addEventListener('pointercancel', () => { dragging = false; });
  scrub.addEventListener('keydown', event => {
    if (!available || !duration) return;
    const next = props.keyTime(event.key, event.shiftKey, current, duration);
    if (next === null) return;
    event.preventDefault();
    props.onSeek(next);
  });

  function setPlaying(playing: boolean) {
    play.replaceChildren(icon(playing ? 'pause' : 'play', 22));
    play.setAttribute('aria-label', playing ? 'Pause' : 'Play');
  }
  function setTime(seconds: number, length: number) {
    current = seconds || 0;
    duration = length || 0;
    const pct = (duration > 0 ? Math.max(0, Math.min(1, current / duration)) * 100 : 0).toFixed(2) + '%';
    fill.style.width = pct;
    knob.style.left = pct;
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
    speed.disabled = !on;
    scrub.setAttribute('aria-disabled', on ? 'false' : 'true');
    setPlaying(false);
    if (on) setTime(current, duration);
    else {
      setText(now, 'No audio');
      setText(total, '');
    }
  }
  setAudio(false);

  const root = el('section', { class: 'va-player', attrs: { 'aria-label': 'Player' }, children: [
    play,
    reading ? el('div', { class: 'va-player__title va-player__desktop', children: [title, caption] }) : null,
    el('div', { class: 'va-player__actions', children: reading ? [speed, reanalyze, more] : [speed] }),
    el('div', { class: 'va-player__track', children: [scrub, el('div', { class: 'va-player__times', children: [now, total] })] }),
  ] });
  return {
    root,
    /** Space on the page plays or pauses, as Play does. */
    toggle() { if (available) props.onToggle(); },
    setPlaying,
    setTime,
    setAudio,
    setSpeed(rate: number) {
      setText(speed, rate + '×');
      speed.setAttribute('aria-label', 'Playback speed ' + rate + '×');
    },
    setRecording(recording: PlayerRecording | null) {
      const name = recording?.name || 'Recording';
      setText(title, name);
      setText(caption, recording?.caption || '');
      more.setAttribute('aria-label', 'More for ' + name);
    },
    /** Re-analyze needs the recording's audio; without it the button stays, disabled. */
    setReanalyze(enabled: boolean) { reanalyze.disabled = !enabled; },
    canReanalyze() { return !reanalyze.disabled; },
  };
}
