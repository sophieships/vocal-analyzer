import { el } from '../shared/dom-helpers';
import { icon } from './icons';
import { waveform } from './waveform';

// Take player: the filled Play circle, the take's Waveform and its elapsed and total times, over
// an audio element with no native controls. `load` points it at the take's audio; a source that
// fails to load (an expired take) swaps the player for a note saying the audio is gone. `clock`
// writes a time in seconds as the page writes durations.
export function takePlayer(props: { clock(seconds: number): string }) {
  const { clock } = props;
  const audio = el('audio', { attrs: { preload: 'none' } });
  const play = el('button', { class: 'va-take-player__play', attrs: { type: 'button', 'aria-label': 'Play the take' }, children: [icon('play', 24)] });
  const elapsed = el('span', { class: 'va-take-player__time va-num', text: '0:00' });
  const total = el('span', { class: 'va-take-player__time va-num', text: '0:00' });
  const wave = el('div', { class: 'va-take-player__wave' });
  let bars = waveform([]);
  const gone = el('p', { class: 'va-caption', text: "The take's audio is no longer available to play back.", attrs: { hidden: '' } });
  const body = el('div', { class: 'va-take-player__body', children: [wave, el('div', { class: 'va-take-player__times', children: [elapsed, total] })] });
  const player = el('div', { class: 'va-take-player', children: [play, body, audio] });
  const root = el('div', { class: 'va-take-player-slot', children: [player, gone] });

  const showPlaying = (playing: boolean) => {
    play.replaceChildren(icon(playing ? 'pause' : 'play', 24));
    play.setAttribute('aria-label', playing ? 'Pause' : 'Play the take');
  };
  const setGone = (isGone: boolean) => { player.hidden = isGone; gone.hidden = !isGone; };
  play.addEventListener('click', () => { if (audio.paused) void audio.play().catch(() => showPlaying(false)); else audio.pause(); });
  audio.addEventListener('play', () => showPlaying(true));
  audio.addEventListener('pause', () => showPlaying(false));
  audio.addEventListener('timeupdate', () => {
    elapsed.textContent = clock(audio.currentTime);
    bars.setProgress(audio.duration > 0 ? audio.currentTime / audio.duration : 0);
  });
  // With preload none, a missing source (the held take expired) surfaces only on Play.
  audio.addEventListener('error', () => { if (audio.getAttribute('src')) setGone(true); });

  return {
    root,
    audio,
    /** A new take: its length and the input levels it recorded, with no source yet. */
    setTake(durationS: number, levels: readonly number[]) {
      audio.removeAttribute('src');
      showPlaying(false);
      setGone(false);
      bars = waveform(levels);
      wave.replaceChildren(bars.root);
      elapsed.textContent = '0:00';
      total.textContent = clock(durationS);
    },
    load(url: string) { audio.setAttribute('src', url); },
    clear() { if (!audio.paused) audio.pause(); audio.removeAttribute('src'); },
    setGone,
  };
}
