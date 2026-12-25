import type { AudioController } from './audio';

// The controls the browser presses on Space; canceling the keydown would leave them dead to it.
// A transcript row's time is a button too, but Space there plays or pauses: Escape from correcting
// a row lands on it, and a press would start the phrase again. So are the open recording's row and
// Back, one of which holds the focus just after a recording opens; Enter presses all three.
const PRESSED_BY_SPACE =
  'button:not(.va-trow__time, .va-header__back, .va-row__main[aria-current]:not([role="checkbox"])), summary';

// Space plays or pauses and the arrow keys seek 5 s within the recording while Studio shows,
// except in form fields, and Space on a button presses it. A seek goes through the reading's seek,
// so the loop moves and the transcript follows.
export function bindTransportKeys(
  isActive: () => boolean,
  toggle: () => void,
  audio: Pick<AudioController, 'currentTime' | 'duration'>,
  seek: (time: number) => void
) {
  document.addEventListener('keydown', (e) => {
    if (e.defaultPrevented || !isActive()) return;
    if (e.target instanceof Element && e.target.closest('input, select, textarea, dialog')) return;

    if (e.code === 'Space') {
      if (e.target instanceof Element && e.target.closest(PRESSED_BY_SPACE)) return;
      e.preventDefault();
      toggle();
    } else if (e.code === 'ArrowLeft') {
      e.preventDefault();
      seek(Math.max(0, audio.currentTime - 5));
    } else if (e.code === 'ArrowRight') {
      e.preventDefault();
      seek(Math.min(audio.duration, audio.currentTime + 5));
    }
  });
}
