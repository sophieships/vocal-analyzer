import type {AudioController} from './audio';

// Space plays or pauses and the arrow keys seek 5 s within the recording while Studio shows,
// except in form fields. A seek goes through the reading's seek, so the loop moves and the
// transcript follows.
export function bindTransportKeys(isActive: () => boolean, toggle: () => void,
  audio: Pick<AudioController, 'currentTime' | 'duration'>, seek: (time: number) => void) {
  document.addEventListener('keydown', (e) => {
    if (e.defaultPrevented || !isActive()) return;
    if (e.target instanceof Element && e.target.closest('input, select, textarea, [role="dialog"], dialog')) return;

    if (e.code === 'Space') {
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
