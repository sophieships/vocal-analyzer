import type {AudioController} from './audio';

// Space plays or pauses and the arrow keys seek 5 s while Studio shows, except in form
// fields and the sketch panel.
export function bindTransportKeys(isActive: () => boolean, playBtn: HTMLButtonElement,
  audio: Pick<AudioController, 'currentTime' | 'seek'>) {
  document.addEventListener('keydown', (e) => {
    if (e.target instanceof Element && (e.target.tagName === 'INPUT' || e.target.tagName === 'SELECT')) return;
    if (!isActive()) return;
    // The sketch panel's buttons and audio controls take their own keys.
    if (e.target instanceof Element && e.target.closest('#studio-sketch')) return;

    if (e.code === 'Space') {
      e.preventDefault();
      playBtn.click();
    } else if (e.code === 'ArrowLeft') {
      e.preventDefault();
      audio.seek(audio.currentTime - 5);
    } else if (e.code === 'ArrowRight') {
      e.preventDefault();
      audio.seek(audio.currentTime + 5);
    }
  });
}
