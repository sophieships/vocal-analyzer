/*
 * The saved take's card's player (PRACTICE-RESONANCE.md, The saved take's card): Play, the elapsed
 * time, the scrub and the total, inline in the card at every width and without the speed, playing
 * the saved recording. Until a recording is attached it reads "No audio" and is disabled.
 */
import type { AudioArtifact } from '../application/operations';
import { player } from '../components/player';
import { clock } from '../recordings-format';
import { AudioController } from '../studio/audio';
import { seekTimeFromKey } from '../studio/scrub-logic';

export function savedCardPlayer() {
  // Each attach gets its own element, so a load that `signal` ended can never touch a later one.
  let audio: AudioController | null = null;
  const strip = player({
    clock: (seconds) => clock(seconds) ?? '0:00',
    keyTime: seekTimeFromKey,
    inline: true,
    onToggle() {
      const playing = audio;
      playing?.toggle().catch(() => {
        if (audio === playing) strip.setPlaying(false);
      });
    },
    onSeek(seconds) {
      audio?.seek(seconds);
    },
  });
  // The card is a status region, announced whole when it changes; the player's own region is off,
  // so its ticking clock does not announce the card again.
  strip.root.setAttribute('aria-live', 'off');

  /**
   * Plays `artifact` until `signal` aborts, which stops it and lets it go; the player then reads
   * "No audio" again. A load that `signal` ended attaches nothing; a load that fails lets the
   * artifact go and rejects.
   */
  async function attach(artifact: AudioArtifact, signal: AbortSignal) {
    const next = new AudioController();
    audio = next;
    next.onTimeUpdate(() => strip.setTime(next.currentTime, next.duration));
    next.onPlayingChange((playing) => strip.setPlaying(playing));
    next.onEnded(() => strip.setPlaying(false));
    const detach = () => {
      if (audio !== next) return;
      next.unload();
      artifact.release();
      audio = null;
      strip.setAudio(false);
    };
    signal.addEventListener('abort', detach, { once: true });
    try {
      await next.load(artifact.url);
    } catch (error) {
      detach();
      throw error;
    }
    if (audio !== next) return;
    strip.setAudio(true);
    strip.setTime(0, next.duration);
  }

  return { root: strip.root, attach };
}
