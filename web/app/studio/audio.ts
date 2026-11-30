import { APP_CANCELED } from '../shared/cancellation';
/**
 * Audio playback controller using HTMLAudioElement.
 *
 * Provides play/pause, seeking, speed control, and current-time queries
 * for synchronizing the timeline cursor. Whether it plays is the element's own
 * `paused`, and its `play` and `pause` events drive the frame loop and
 * onPlayingChange, so a pause from the OS media keys or a device change shows.
 */

export class AudioController {
  private _audio: HTMLAudioElement;
  private _speed: number;
  private _duration: number;
  private _onTimeUpdate: ((time: number) => void) | null;
  private _onEnded: (() => void) | null;
  private _onPlayingChange: ((playing: boolean) => void) | null;
  private _rafId: number | null;
  // Each load still waiting for metadata, by the function that ends it.
  private _pending = new Set<() => void>();
  constructor() {
    this._audio = new Audio();
    this._audio.crossOrigin = 'anonymous';
    this._speed = 1.0;
    this._duration = 0;
    this._onTimeUpdate = null;
    this._onEnded = null;
    this._onPlayingChange = null;
    this._rafId = null;

    this._audio.addEventListener('loadedmetadata', () => {
      this._duration = this._audio.duration;
    });

    this._audio.addEventListener('play', () => {
      this._startAnimationLoop();
      this._onPlayingChange?.(true);
    });
    this._audio.addEventListener('pause', () => {
      this._stopAnimationLoop();
      this._onPlayingChange?.(false);
    });
    this._audio.addEventListener('ended', () => {
      this._stopAnimationLoop();
      if (this._onEnded) this._onEnded();
    });
  }

  /** Load audio metadata from a URL (e.g. /api/v1/jobs/{jobId}). */
  load(url: string, timeoutMs = 10000) {
    return new Promise<void>((resolve, reject) => {
      let settled = false;
      let timeoutId: ReturnType<typeof setTimeout> | null = null;

      const cleanup = () => {
        this._audio.removeEventListener('loadedmetadata', onReady);
        this._audio.removeEventListener('error', onError);
        if (timeoutId !== null) clearTimeout(timeoutId);
      };

      const finish = (fn: () => void) => {
        if (settled) return;
        settled = true;
        cleanup();
        this._pending.delete(abort);
        fn();
      };

      const abort = () => {
        finish(() => reject(APP_CANCELED));
      };

      const onReady = () => {
        finish(() => {
          this._duration = this._audio.duration;
          resolve();
        });
      };

      const onError = () => {
        // Snapshot the media error message BEFORE teardown. Calling
        // removeAttribute('src') + load() resets the element's error
        // state to null (per HTML spec), so reading this._audio.error
        // after teardown returns null and _formatMediaError() falls
        // through to its "timed out" fallback string. That would
        // mis-label every real media failure (network, decode, format)
        // as a timeout in the user-facing error — which is exactly
        // what tripped the PR #89 second review.
        const message = this._formatMediaError();
        finish(() => {
          // Detach the in-flight network request from the media element
          // before rejecting. Without this, a stalled load keeps the
          // browser holding the upstream connection (and the partial
          // buffer in memory) until the AudioController is GC'd. The
          // src='' + load() pattern is the spec-blessed way to abort.
          this._audio.removeAttribute('src');
          this._audio.load();
          reject(new Error(message));
        });
      };

      const onTimeout = () => {
        finish(() => {
          // Same teardown as onError but with a timeout-specific
          // message so the user/log can distinguish "load failed
          // immediately" from "metadata load stalled past 10s".
          this._audio.removeAttribute('src');
          this._audio.load();
          reject(new Error('Audio loading timed out.'));
        });
      };

      this.pause();
      this._pending.add(abort);
      this._audio.src = url;
      this._audio.load();
      this._audio.addEventListener('loadedmetadata', onReady, { once: true });
      this._audio.addEventListener('error', onError, { once: true });
      timeoutId = setTimeout(onTimeout, timeoutMs);
    });
  }

  /**
   * Stops playback and lets go of the source: a load still waiting for metadata rejects with an
   * AbortError, its timeout is cleared, and the element holds no request, so the URL can be revoked.
   */
  unload() {
    for (const abort of [...this._pending]) abort();
    this.pause();
    this._audio.removeAttribute('src');
    this._audio.load();
    this._duration = 0;
  }

  get duration() {
    return this._duration;
  }
  get currentTime() {
    return this._audio.currentTime;
  }
  get playing() {
    return !this._audio.paused;
  }
  get speed() {
    return this._speed;
  }

  /** Rejects as the element's play() does: an AbortError when a pause interrupted it. */
  async play() {
    await this._audio.play();
  }

  pause() {
    this._audio.pause();
  }

  async toggle() {
    if (this._audio.paused) await this.play();
    else this.pause();
  }

  seek(time: number) {
    this._audio.currentTime = Math.max(0, Math.min(time, this._duration));
    if (this._onTimeUpdate) this._onTimeUpdate(this._audio.currentTime);
  }

  setSpeed(speed: number) {
    this._speed = speed;
    this._audio.playbackRate = speed;
  }

  cycleSpeed() {
    const speeds = [0.5, 0.75, 1.0, 1.25, 1.5, 2.0];
    const idx = speeds.indexOf(this._speed);
    const next = speeds[(idx + 1) % speeds.length];
    this.setSpeed(next);
    return next;
  }

  onTimeUpdate(fn: (time: number) => void) {
    this._onTimeUpdate = fn;
  }
  onEnded(fn: () => void) {
    this._onEnded = fn;
  }
  /** Called from the element's `play` and `pause` events, whoever started or stopped it. */
  onPlayingChange(fn: (playing: boolean) => void) {
    this._onPlayingChange = fn;
  }

  _startAnimationLoop() {
    this._stopAnimationLoop();
    const loop = () => {
      if (this._audio.paused) return;
      if (this._onTimeUpdate) this._onTimeUpdate(this._audio.currentTime);
      this._rafId = requestAnimationFrame(loop);
    };
    this._rafId = requestAnimationFrame(loop);
  }

  _stopAnimationLoop() {
    if (this._rafId) {
      cancelAnimationFrame(this._rafId);
      this._rafId = null;
    }
  }

  _formatMediaError() {
    const error = this._audio.error;
    if (!error) return 'Audio loading timed out.';

    const messages: Record<number, string> = {
      1: 'Audio loading was aborted.',
      2: 'A network error interrupted audio loading.',
      3: 'Audio decoding failed.',
      4: 'The audio format is not supported.',
    };
    const detail = error.message ? ` ${error.message}` : '';
    return `${messages[error.code] || 'Audio playback failed.'}${detail}`;
  }
}
