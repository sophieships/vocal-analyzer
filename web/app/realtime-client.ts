import { APP_CANCELED } from './shared/cancellation';
import type { TakeWriter } from './application/take-log';
import { pcm16 } from './application/wav';
import { resolveLiveSettings } from './worker/live-capture';
import { liveLimitMessage } from './application/audio-length';
import { application } from './application/bootstrap';
import type { Contracts } from './application/contracts';
import type { LiveCapture, LiveEvent } from './application/operations';
import microphoneWorkletUrl from './mic-capture-worklet.ts?worker&url';
import {
  audioConstructor,
  detectSupport,
  microphoneError,
  openMicrophone,
  setupFingerprint,
} from './microphone-access';

type RealtimeState = 'idle' | 'starting' | 'running' | 'stopping';
/**
 * Why capture ended before Stop while the audio recorded so far was kept. `tab-hidden` is the
 * person leaving the tab; `failure` is something that broke: the microphone disconnecting or
 * its permission ending, capture falling behind, the live analysis stopping.
 */
export interface Interruption {
  message: string;
  cause: 'tab-hidden' | 'failure';
}
export interface RealtimeCallbacks {
  onPacket?(packet: Contracts['RealtimePacket']): void;
  onPcm?(samples: Float32Array, sampleRateHz: number): void;
  onStarted?(config: Contracts['RealtimeConfig']): void;
  // `interruption` says why capture ended early when the take was saved after an
  // interruption rather than a Stop.
  // A save that finishes after `close()` or a reported error still reports its job here.
  onStopped?(jobId: string | null, interruption?: Interruption): void;
  // Capture ended before Stop and the take is being saved.
  onInterrupted?(interruption: Interruption): void;
  onDiscarded?(): void;
  // `recording` is the unsaved take when saving it failed.
  onError?(message: string, recording?: File): void;
  onStatus?(message: string): void;
  // The take is being saved.
  onSaving?(): void;
}
interface RealtimeStartOptions {
  packetDurationMs?: number;
  config?: Contracts['RealtimeStart'];
  take?: TakeWriter;
  finalize?: { mode: 'hold'; label?: string };
  /** The microphone the person chose; the browser's default when left out or gone. */
  deviceId?: string;
  /** Hears the setup tag of the microphone the take opened, null when it is not known; recording waits for it. */
  onSetup?(tag: string | null): Promise<void>;
}
export interface RealtimeController {
  readonly captureClock: { now(): number };
  start(options?: RealtimeStartOptions): Promise<void>;
  stop(): void;
  /** Releases the microphone and the capture; a save under way still reports its job. */
  close(): void;
  /** Ends the take like a microphone interruption because its take log could not be written. */
  interrupt(error: unknown): void;
  getState(): RealtimeState;
}
const DEFAULT_METRICS: NonNullable<Contracts['RealtimeConfig']['enabled_metrics']> = [
  'levels',
  'pitch',
  'rolling_pitch',
  'sibilants',
  'quality',
];
function errorMessage(error: unknown): string {
  return (
    microphoneError(error)?.message ??
    (error instanceof Error ? error.message : 'Failed to start microphone capture.')
  );
}

export function create(callbacks: RealtimeCallbacks = {}): RealtimeController {
  let take: TakeWriter | undefined;
  let state: RealtimeState = 'idle';
  let stream: MediaStream | undefined;
  let context: AudioContext | undefined;
  let source: MediaStreamAudioSourceNode | undefined;
  let worklet: AudioWorkletNode | undefined;
  let mute: GainNode | undefined;
  let capture: LiveCapture | undefined;
  let generation = 0;
  let receivedFrames = 0;
  // The runtime's liveMaxSeconds as captured frames; a take stops when it reaches them.
  let maxFrames = Number.MAX_SAFE_INTEGER;
  let liveMaxSeconds: number | null = null;
  let sampleRate = 1;
  let packetSeconds = 0.02;
  let clockWarning = false;
  const captureClock = { now: () => receivedFrames / sampleRate };
  let expectedSequence = 0;
  let rejectStart: ((error: Error) => void) | undefined;
  let audioReady: (() => void) | undefined;
  let timeout: ReturnType<typeof setTimeout> | undefined;
  // Why capture ended before Stop, for the take's `onStopped` and error message.
  let interruption: Interruption | undefined;
  const visibility = () => {
    if (document.visibilityState === 'hidden' && state === 'running')
      interrupted('Recording stopped when the tab became inactive.', 'tab-hidden');
  };
  const deviceChange = () => {
    const deviceId = stream?.getAudioTracks()[0]?.getSettings().deviceId;
    if (!deviceId || state !== 'running') return;
    void navigator.mediaDevices
      .enumerateDevices()
      .then((devices) => {
        if (
          state === 'running' &&
          !devices.some((device) => device.kind === 'audioinput' && device.deviceId === deviceId)
        )
          interrupted('The selected microphone disconnected.');
      })
      .catch((error) => interrupted(errorMessage(error)));
  };
  function clearTimers() {
    if (timeout !== undefined) clearTimeout(timeout);
    timeout = undefined;
  }
  function stopTracks() {
    stream?.getTracks().forEach((track) => {
      track.onended = null;
      track.stop();
    });
  }
  function releaseMicrophone() {
    document.removeEventListener('visibilitychange', visibility);
    navigator.mediaDevices?.removeEventListener('devicechange', deviceChange);
    if (worklet) {
      worklet.port.onmessage = null;
      worklet.disconnect();
      worklet = undefined;
    }
    source?.disconnect();
    source = undefined;
    mute?.disconnect();
    mute = undefined;
    stopTracks();
    stream = undefined;
    if (context) {
      context.onstatechange = null;
      void context.close().catch((error) => console.warn('Failed to close microphone:', error));
      context = undefined;
    }
  }
  function cleanup() {
    generation++;
    clearTimers();
    audioReady = undefined;
    const reject = rejectStart;
    rejectStart = undefined;
    reject?.(APP_CANCELED);
    releaseMicrophone();
    const active = capture;
    capture = undefined;
    if (state === 'starting' && active?.isOpen()) active.discard();
    active?.close();
    if (take) void take.flush().catch((error) => callbacks.onStatus?.(errorMessage(error)));
    state = 'idle';
    interruption = undefined;
  }
  function awaitFinalization() {
    state = 'stopping';
    clearTimers();
    callbacks.onSaving?.();
  }
  function saveInterrupted(message: string, cause: Interruption['cause']) {
    interruption = { message, cause };
    releaseMicrophone();
    awaitFinalization();
    callbacks.onInterrupted?.(interruption);
    callbacks.onStatus?.(message + ' Saving the recorded take…');
  }
  // A microphone-side failure after capture started finalizes the take like
  // Stop does. The PCM that revealed a gap is never sent, so the saved audio
  // is contiguous. Once the microphone is released the take is being saved, and a later failure
  // changes nothing.
  function interrupted(message: string, cause: Interruption['cause'] = 'failure') {
    if (state === 'idle' || (state === 'stopping' && !worklet)) return;
    if ((state === 'running' || state === 'stopping') && capture?.isOpen()) {
      saveInterrupted(message, cause);
      capture.stop();
      return;
    }
    cleanup();
    callbacks.onError?.(message + ' The interrupted recording was not saved.');
  }
  function handleEvent(event: LiveEvent, started: (config: Contracts['RealtimeConfig']) => void) {
    if (event.type === 'packet') {
      const frameEnd = event.packet.frame.timestamp_s + event.packet.frame.duration_s;
      const captureNow = captureClock.now();
      if (!clockWarning && frameEnd > captureNow + packetSeconds + 1e-9) {
        clockWarning = true;
        console.warn('Frame exceeds capture clock', { frameEnd, captureNow });
      }
      callbacks.onPacket?.(event.packet);
    } else if (event.type === 'started') started(event.config);
    else if (event.type === 'interrupted') saveInterrupted(event.error.message, 'failure');
    else if (event.type === 'stopped') {
      const notice = interruption;
      const writer = take;
      if (!writer) {
        cleanup();
        callbacks.onStopped?.(event.jobId, notice);
        return;
      }
      void (async () => {
        if (writer) {
          if (event.jobId) await writer.update({ jobId: event.jobId });
          await writer.flush();
        }
      })()
        .catch((error) => callbacks.onStatus?.(errorMessage(error)))
        .finally(() => {
          cleanup();
          callbacks.onStopped?.(event.jobId, notice);
        });
    } else if (event.type === 'discarded') {
      cleanup();
      callbacks.onDiscarded?.();
    } else if (event.type === 'error') {
      const reject = rejectStart;
      rejectStart = undefined;
      if (reject) {
        reject(new Error(event.error.message));
        cleanup();
      } else {
        const message = interruption
          ? interruption.message + ' ' + event.error.message
          : event.error.message;
        cleanup();
        callbacks.onError?.(message, event.recording);
      }
    } else if (event.type === 'closed' && state !== 'idle') {
      const message =
        event.code === 1008
          ? 'The server refused this connection. Check the access key in Settings.'
          : 'Realtime connection closed.';
      const reject = rejectStart;
      rejectStart = undefined;
      cleanup();
      if (reject) reject(new Error(message));
      else callbacks.onError?.(message);
    }
  }
  function finishStop() {
    if (state !== 'stopping') return;
    releaseMicrophone();
    if (!capture?.isOpen()) {
      cleanup();
      callbacks.onError?.('Realtime connection was not ready to finalize.');
      return;
    }
    callbacks.onStatus?.('Final analysis running…');
    capture.stop();
  }
  function receivePcm(data: unknown) {
    if (!data || typeof data !== 'object' || !('type' in data)) return;
    if (data.type === 'capture-error') {
      interrupted('Microphone capture fell behind.');
      return;
    }
    if (data.type === 'flushed') {
      if (!('totalFrames' in data) || data.totalFrames !== receivedFrames) {
        interrupted('Microphone recording lost samples.');
        return;
      }
      finishStop();
      return;
    }
    if (
      data.type !== 'pcm' ||
      (state !== 'starting' && state !== 'running' && state !== 'stopping')
    )
      return;
    if (
      !('buffer' in data) ||
      !(data.buffer instanceof ArrayBuffer) ||
      !('sequence' in data) ||
      data.sequence !== expectedSequence ||
      !('startFrame' in data) ||
      data.startFrame !== receivedFrames ||
      !('frameCount' in data) ||
      data.frameCount !== data.buffer.byteLength / 4 ||
      !('sampleRate' in data) ||
      data.sampleRate !== context?.sampleRate
    ) {
      interrupted('Microphone recording lost samples.');
      return;
    }
    try {
      if (!capture?.isOpen())
        throw new Error('Realtime connection was lost while streaming audio.');
      // The part of a packet past the live limit is dropped, and the take ends below.
      const frames = Math.min(data.buffer.byteLength / 4, maxFrames - receivedFrames);
      const kept =
        frames * 4 === data.buffer.byteLength ? data.buffer : data.buffer.slice(0, frames * 4);
      const floatSamples = new Float32Array(kept);
      take?.append(pcm16(floatSamples).buffer);
      callbacks.onPcm?.(floatSamples, sampleRate);
      capture.sendAudio(kept);
      receivedFrames += frames;
      expectedSequence++;
      worklet?.port.postMessage({ type: 'ack', sequence: data.sequence });
      if (receivedFrames > 0 && context?.state === 'running') audioReady?.();
      if (receivedFrames >= maxFrames) interrupted(liveLimitMessage(liveMaxSeconds!));
    } catch (error) {
      interrupted(errorMessage(error));
    }
  }
  return {
    captureClock,
    async start(options = {}) {
      if (state !== 'idle') throw new Error('Realtime capture is already running.');
      const support = detectSupport();
      if (!support.ok) throw new Error(support.reason);
      take = options.take;
      const token = ++generation;
      state = 'starting';
      receivedFrames = 0;
      maxFrames = Number.MAX_SAFE_INTEGER;
      expectedSequence = 0;
      clockWarning = false;
      const cancelled = new Promise<never>((_, reject) => {
        rejectStart = reject;
      });
      const wait = <T>(pending: Promise<T>): Promise<T> => Promise.race([pending, cancelled]);
      callbacks.onStatus?.('Requesting microphone…');
      try {
        const acquired = await wait(
          openMicrophone(options.deviceId).then((acquired) => {
            if (token !== generation) {
              acquired.getTracks().forEach((track) => track.stop());
              throw APP_CANCELED;
            }
            return acquired;
          })
        );
        if (token !== generation) {
          acquired.getTracks().forEach((track) => track.stop());
          throw APP_CANCELED;
        }
        stream = acquired;
        timeout = setTimeout(
          () => rejectStart?.(new Error('Live analysis did not start. Try again.')),
          120000
        );
        stream.getTracks().forEach((track) => {
          track.onended = () => interrupted('Microphone access ended.');
        });
        const AudioCtor = audioConstructor()!;
        context = new AudioCtor();
        sampleRate = context.sampleRate;
        if (!context.audioWorklet) throw new Error('This browser does not support AudioWorklet.');
        await wait(context.audioWorklet.addModule(microphoneWorkletUrl));
        if (token !== generation) throw APP_CANCELED;
        const packetDurationMs = options.packetDurationMs ?? 20;
        packetSeconds = packetDurationMs / 1000;
        const config: Contracts['RealtimeStart'] = {
          schema_version: 'realtime-config-v1',
          pitch_floor_hz: 75,
          pitch_ceiling_hz: 600,
          enabled_metrics: DEFAULT_METRICS,
          rolling_window_s: 2,
          packet_duration_s: packetDurationMs / 1000,
          ...options.config,
          sample_rate_hz: Math.round(context.sampleRate),
          channel_count: 1,
        };
        let fingerprintTimer: ReturnType<typeof setTimeout>;
        const deadline = new Promise<undefined>((resolve) => {
          fingerprintTimer = setTimeout(() => resolve(undefined), 750);
        });
        const fingerprint = await wait(
          Promise.race([
            setupFingerprint(acquired.getAudioTracks()[0]).catch(() => undefined),
            deadline,
          ])
        ).finally(() => clearTimeout(fingerprintTimer));
        if (fingerprint) config.setup_fingerprint = fingerprint;
        if (options.onSetup) await wait(options.onSetup(fingerprint ?? null));
        ({ liveMaxSeconds } = await wait(application.getCapabilities()));
        maxFrames =
          liveMaxSeconds === null
            ? Number.MAX_SAFE_INTEGER
            : Math.floor(liveMaxSeconds * sampleRate);
        if (take) {
          await wait(
            take.update({
              sampleRate,
              maxSamples: maxFrames,
              settings: { ...resolveLiveSettings(config), exercise: config.exercise },
            })
          );
        }
        const startedConfig = await wait(
          new Promise<Contracts['RealtimeConfig']>((resolve) => {
            capture = application.startLive(
              config,
              (event) => {
                if (token === generation) handleEvent(event, resolve);
                else if (event.type === 'stopped' && state === 'idle')
                  callbacks.onStopped?.(event.jobId);
              },
              options.finalize && { ...options.finalize, ...(take ? { record_id: take.id } : {}) }
            );
          })
        );
        if (token !== generation) throw APP_CANCELED;
        clearTimers();
        timeout = setTimeout(
          () =>
            rejectStart?.(
              new Error(
                'The microphone did not deliver audio. Check your audio device and try again.'
              )
            ),
          10000
        );
        const firstAudio = new Promise<void>((resolve) => {
          audioReady = resolve;
        });
        source = context.createMediaStreamSource(stream);
        worklet = new AudioWorkletNode(context, 'mic-capture-processor', {
          processorOptions: { packetDurationMs },
        });
        mute = context.createGain();
        mute.gain.value = 0;
        worklet.port.onmessage = ({ data }) => receivePcm(data);
        context.onstatechange = () => {
          if (state === 'starting' && context?.state === 'running' && receivedFrames > 0)
            audioReady?.();
          else if (state === 'running' && context?.state !== 'running')
            interrupted('Audio capture was interrupted.');
        };
        source.connect(worklet);
        worklet.connect(mute).connect(context.destination);
        await wait(
          Promise.all([
            context.state === 'suspended' ? context.resume() : Promise.resolve(),
            firstAudio,
          ])
        );
        if (token !== generation) throw APP_CANCELED;
        if (context.state !== 'running')
          throw new Error('Audio capture was interrupted before it started.');
        clearTimers();
        rejectStart = undefined;
        audioReady = undefined;
        state = 'running';
        document.addEventListener('visibilitychange', visibility);
        navigator.mediaDevices.addEventListener('devicechange', deviceChange);
        callbacks.onStarted?.(startedConfig);
        callbacks.onStatus?.('Live preview running.');
        // A tab hidden while the take was starting ends it now; the listener hears only later changes.
        visibility();
      } catch (error) {
        if (token === generation) cleanup();
        if (error === APP_CANCELED) throw error;
        throw microphoneError(error) ?? new Error(errorMessage(error));
      }
    },
    stop() {
      if (state === 'idle' || state === 'stopping') return;
      if (state === 'starting') {
        cleanup();
        callbacks.onDiscarded?.();
        return;
      }
      awaitFinalization();
      if (worklet) worklet.port.postMessage({ type: 'flush' });
      else finishStop();
    },
    close() {
      if (state !== 'idle') cleanup();
    },
    interrupt(error) {
      if (state === 'starting' || state === 'running')
        interrupted(
          `The recording could not be written to browser storage. ${errorMessage(error)}`
        );
      else callbacks.onStatus?.(errorMessage(error));
    },
    getState: () => state,
  };
}
export const realtimeClient = { isSupported: detectSupport, create };
