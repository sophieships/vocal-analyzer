import type { TakeWriter } from './application/take-log';
import { pcm16 } from './application/wav';
import { maxRecordingSamples, resolveLiveSettings } from './worker/live-capture';
import { application } from './application/bootstrap';
import type { Contracts } from './application/contracts';
import type { LiveCapture, LiveEvent } from './application/operations';
import microphoneWorkletUrl from './mic-capture-worklet.ts?worker&url';

export type RealtimeState = 'idle' | 'starting' | 'running' | 'stopping' | 'discarding';
/**
 * Why capture ended before Stop while the audio recorded so far was kept. `tab-hidden` is the
 * person leaving the tab; `failure` is something that broke: the microphone disconnecting or
 * its permission ending, capture falling behind, the live analysis stopping.
 */
export interface Interruption { message: string; cause: 'tab-hidden' | 'failure' }
/** The browser refused the microphone (`denied`) or has none to give (`missing`). */
export class MicrophoneError extends Error {
  constructor(readonly problem: 'denied' | 'missing', message: string) { super(message); }
}
export interface RealtimeCallbacks {
  onPacket?(packet: Contracts['RealtimePacket']): void;
  onStarted?(config: Contracts['RealtimeConfig']): void;
  // `interruption` says why capture ended early when the take was saved after an
  // interruption rather than a Stop.
  onStopped?(jobId: string | null, interruption?: Interruption): void;
  onDiscarded?(): void;
  // `recording` is the unsaved take when saving it failed.
  onError?(message: string, recording?: File): void;
  onStatus?(message: string): void;
  // The take is being saved; discard is ignored from here until it ends.
  onSaving?(): void;
}
export interface RealtimeStartOptions {
  packetDurationMs?: number;
  config?: Contracts['RealtimeStart'];
  take?: TakeWriter;
  finalize?: { mode: 'hold'; label?: string };
  /** The microphone the person chose; the browser's default when left out or gone. */
  deviceId?: string;
}
export interface RealtimeController {
  readonly captureClock: { now(): number };
  start(options?: RealtimeStartOptions): Promise<void>;
  stop(): void;
  discard(): void;
  /** Ends the take like a microphone interruption because its take log could not be written. */
  interrupt(error: unknown): void;
  getState(): RealtimeState;
}
const DEFAULT_METRICS: NonNullable<Contracts['RealtimeConfig']['enabled_metrics']> = ['levels', 'pitch', 'rolling_pitch', 'sibilants', 'quality'];
const LOCAL_HOSTS = new Set(['localhost', '127.0.0.1', '::1']);
function audioConstructor(): typeof AudioContext | undefined {
  return globalThis.AudioContext ?? (window as Window & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
}
export function detectSupport(): { ok: boolean; reason?: string } {
  if (!window.isSecureContext && !LOCAL_HOSTS.has(window.location.hostname)) return { ok: false, reason: 'Microphone capture requires a secure context.' };
  if (!navigator.mediaDevices?.getUserMedia) return { ok: false, reason: 'This browser does not expose microphone capture.' };
  if (!audioConstructor()) return { ok: false, reason: 'This browser does not support AudioContext.' };
  if (!globalThis.AudioWorkletNode) return { ok: false, reason: 'This browser does not support AudioWorklet.' };
  return { ok: true };
}
/** getUserMedia's refusals, by the names browsers give them, as the problem Practice shows; null for any other error. */
export function microphoneError(error: unknown): MicrophoneError | null {
  if (!(error instanceof Error)) return null;
  if (error.name === 'NotAllowedError' || error.name === 'PermissionDeniedError') return new MicrophoneError('denied', 'Microphone permission was denied.');
  if (error.name === 'NotFoundError' || error.name === 'DevicesNotFoundError') return new MicrophoneError('missing', 'No microphone was found.');
  return null;
}
function errorMessage(error: unknown): string {
  return microphoneError(error)?.message ?? (error instanceof Error ? error.message : 'Failed to start microphone capture.');
}
/** Opens the microphone unprocessed (live analysis needs the raw signal), on `deviceId` when the person chose one. */
export function openMicrophone(deviceId?: string): Promise<MediaStream> {
  return navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false,
    ...(deviceId ? { deviceId: { ideal: deviceId } } : {}) } });
}
/** The site's microphone permission, or `prompt` where the browser cannot say without asking. */
export async function microphonePermission(): Promise<PermissionState> {
  const status = await navigator.permissions?.query({ name: 'microphone' as PermissionName }).catch(() => null);
  return status?.state ?? 'prompt';
}
/**
 * Follows the level of an open microphone, 0 to 1 on the same scale as the take's level meter
 * (-40 to 0 dBFS), once per frame. The returned function stops it and releases the microphone.
 */
export function followLevel(stream: MediaStream, onLevel: (level: number) => void): () => void {
  const context = new (audioConstructor()!)();
  const analyser = context.createAnalyser();
  analyser.fftSize = 1024;
  context.createMediaStreamSource(stream).connect(analyser);
  const samples = new Float32Array(analyser.fftSize);
  let frame = requestAnimationFrame(function read() {
    analyser.getFloatTimeDomainData(samples);
    const rms = Math.sqrt(samples.reduce((sum, value) => sum + value * value, 0) / samples.length);
    onLevel(rms > 0 ? Math.max(0, Math.min(1, (20 * Math.log10(rms) + 40) / 40)) : 0);
    frame = requestAnimationFrame(read);
  });
  return () => {
    cancelAnimationFrame(frame);
    stream.getTracks().forEach(track => track.stop());
    void context.close().catch(error => console.warn('Failed to close the microphone level:', error));
  };
}
class CaptureCancelledError extends Error {
  readonly realtimeCancelled = true;
  constructor() { super('Realtime capture was cancelled.'); }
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
  let sampleRate = 1;
  let packetSeconds = 0.02;
  let clockWarning = false;
  const captureClock = { now: () => receivedFrames / sampleRate };
  let expectedSequence = 0;
  let stopRequested = false;
  let rejectStart: ((error: Error) => void) | undefined;
  let audioReady: (() => void) | undefined;
  let timeout: ReturnType<typeof setTimeout> | undefined;
  let hint: ReturnType<typeof setTimeout> | undefined;
  let interruption: Interruption | undefined;
  let saving = false;
  const visibility = () => { if (document.visibilityState === 'hidden' && state === 'running') interrupted('Recording stopped when the tab became inactive.', 'tab-hidden'); };
  const deviceChange = () => {
    const deviceId = stream?.getAudioTracks()[0]?.getSettings().deviceId;
    if (!deviceId || state !== 'running') return;
    void navigator.mediaDevices.enumerateDevices().then(devices => {
      if (state === 'running' && !devices.some(device => device.kind === 'audioinput' && device.deviceId === deviceId)) interrupted('The selected microphone disconnected.');
    }).catch(error => interrupted(errorMessage(error)));
  };
  function clearTimers() { if (timeout !== undefined) clearTimeout(timeout); if (hint !== undefined) clearTimeout(hint); timeout = undefined; hint = undefined; }
  function stopTracks() { stream?.getTracks().forEach(track => { track.onended = null; track.stop(); }); }
  function releaseMicrophone() {
    document.removeEventListener('visibilitychange', visibility);
    navigator.mediaDevices?.removeEventListener('devicechange', deviceChange);
    if (worklet) { worklet.port.onmessage = null; worklet.disconnect(); worklet = undefined; }
    source?.disconnect(); source = undefined; mute?.disconnect(); mute = undefined;
    stopTracks(); stream = undefined;
    if (context) { context.onstatechange = null; void context.close().catch(error => console.warn('Failed to close microphone:', error)); context = undefined; }
  }
  function cleanup() {
    generation++; clearTimers(); audioReady = undefined;
    const reject = rejectStart; rejectStart = undefined; reject?.(new CaptureCancelledError());
    releaseMicrophone();
    const active = capture; capture = undefined;
    if (state === 'starting' && active?.isOpen()) active.discard();
    active?.close();
    if (take) void take.flush().catch(error => callbacks.onStatus?.(errorMessage(error)));
    state = 'idle'; stopRequested = false; interruption = undefined; saving = false;
  }
  function awaitFinalization() {
    stopRequested = true; state = 'stopping'; clearTimers(); callbacks.onSaving?.();
    timeout = setTimeout(() => { if (state === 'stopping') { cleanup(); callbacks.onError?.('Final analysis did not finish. Check History before recording again.'); } }, 120000);
    hint = setTimeout(() => { if (state === 'stopping') callbacks.onStatus?.('Final analysis is still running. Keep this tab open or check History.'); }, 30000);
  }
  // A microphone-side failure after capture started finalizes the take like
  // Stop does. The PCM that revealed a gap is never sent, so the saved audio
  // is contiguous.
  function interrupted(message: string, cause: Interruption['cause'] = 'failure') {
    if (state === 'idle' || saving) return;
    if ((state === 'running' || state === 'stopping') && capture?.isOpen()) {
      interruption = { message, cause };
      releaseMicrophone(); awaitFinalization();
      callbacks.onStatus?.(message + ' Saving the recorded take...');
      saving = true; capture.stop();
      return;
    }
    cleanup(); callbacks.onError?.(message + ' The interrupted recording was not saved.');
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
    }
    else if (event.type === 'started') started(event.config);
    else if (event.type === 'interrupted') {
      interruption = { message: event.error.message, cause: 'failure' }; saving = true;
      releaseMicrophone(); awaitFinalization();
      callbacks.onStatus?.(interruption.message + ' Saving the recorded take...');
    }
    else if (event.type === 'stopped') {
      const notice = interruption;
      const writer = take;
      if (!writer) { cleanup(); callbacks.onStopped?.(event.jobId, notice); return; }
      void (async () => {
        if (writer) {
          if (event.jobId) await writer.update({ jobId: event.jobId });
          await writer.flush();
        }
      })().catch(error => callbacks.onStatus?.(errorMessage(error))).finally(() => {
        cleanup(); callbacks.onStopped?.(event.jobId, notice);
      });
    }
    else if (event.type === 'discarded') { cleanup(); callbacks.onDiscarded?.(); }
    else if (event.type === 'error') {
      const reject = rejectStart; rejectStart = undefined;
      if (reject) { reject(new Error(event.error.message)); cleanup(); }
      else {
        const message = interruption ? interruption.message + ' ' + event.error.message : event.error.message;
        cleanup(); callbacks.onError?.(message, event.recording);
      }
    } else if (event.type === 'closed' && state !== 'idle') {
      const message = event.code === 1008 ? 'The server refused this connection. Check the access key in Settings.' : 'Realtime connection closed.';
      const reject = rejectStart; rejectStart = undefined; cleanup();
      if (reject) reject(new Error(message)); else callbacks.onError?.(message);
    }
  }
  function finishStop() {
    if (state !== 'stopping') return;
    stopTracks();
    if (!capture?.isOpen()) { cleanup(); callbacks.onError?.('Realtime connection was not ready to finalize.'); return; }
    callbacks.onStatus?.('Final analysis running...');
    saving = true; capture.stop();
  }
  function receivePcm(data: unknown) {
    if (!data || typeof data !== 'object' || !('type' in data)) return;
    if (data.type === 'capture-error') { interrupted('Microphone capture fell behind.'); return; }
    if (data.type === 'flushed') {
      if (!('totalFrames' in data) || data.totalFrames !== receivedFrames) { interrupted('Microphone recording lost samples.'); return; }
      finishStop(); return;
    }
    if (data.type !== 'pcm' || (state !== 'starting' && state !== 'running' && state !== 'stopping')) return;
    if (!('buffer' in data) || !(data.buffer instanceof ArrayBuffer) || !('sequence' in data) ||
        data.sequence !== expectedSequence || !('startFrame' in data) || data.startFrame !== receivedFrames ||
        !('frameCount' in data) || data.frameCount !== data.buffer.byteLength / 4 ||
        !('sampleRate' in data) || data.sampleRate !== context?.sampleRate) { interrupted('Microphone recording lost samples.'); return; }
    try {
      if (!capture?.isOpen()) throw new Error('Realtime connection was lost while streaming audio.');
      take?.append(pcm16(new Float32Array(data.buffer)).buffer);
      capture.sendAudio(data.buffer);
      receivedFrames += data.buffer.byteLength / 4; expectedSequence++;
      worklet?.port.postMessage({ type: 'ack', sequence: data.sequence });
      if (receivedFrames > 0 && context?.state === 'running') audioReady?.();
    } catch (error) { interrupted(errorMessage(error)); }
  }
  return {
    captureClock,
    async start(options = {}) {
      if (state !== 'idle') throw new Error('Realtime capture is already running.');
      const support = detectSupport(); if (!support.ok) throw new Error(support.reason);
      take = options.take;
      const token = ++generation; state = 'starting'; receivedFrames = 0; expectedSequence = 0; clockWarning = false;
      const cancelled = new Promise<never>((_, reject) => { rejectStart = reject; });
      const wait = <T>(pending: Promise<T>): Promise<T> => Promise.race([pending, cancelled]);
      callbacks.onStatus?.('Requesting microphone...');
      try {
        const acquired = await wait(openMicrophone(options.deviceId).then(acquired => {
          if (token !== generation) { acquired.getTracks().forEach(track => track.stop()); throw new CaptureCancelledError(); }
          return acquired;
        }));
        if (token !== generation) { acquired.getTracks().forEach(track => track.stop()); throw new CaptureCancelledError(); }
        stream = acquired;
        timeout = setTimeout(() => rejectStart?.(new Error('Live analysis did not start. Try again.')), 120000);
        stream.getTracks().forEach(track => { track.onended = () => interrupted('Microphone access ended.'); });
        const AudioCtor = audioConstructor()!; context = new AudioCtor(); sampleRate = context.sampleRate;
        if (!context.audioWorklet) throw new Error('This browser does not support AudioWorklet.');
        await wait(context.audioWorklet.addModule(microphoneWorkletUrl));
        if (token !== generation) throw new CaptureCancelledError();
        const packetDurationMs = options.packetDurationMs ?? 20;
        packetSeconds = packetDurationMs / 1000;
        const config: Contracts['RealtimeStart'] = { schema_version: 'realtime-config-v1', pitch_floor_hz: 75,
          pitch_ceiling_hz: 600, enabled_metrics: DEFAULT_METRICS, rolling_window_s: 2,
          packet_duration_s: packetDurationMs / 1000, ...options.config,
          sample_rate_hz: Math.round(context.sampleRate), channel_count: 1 };
        if (take) {
          const capabilities = await wait(application.getCapabilities());
          await wait(take.update({
            sampleRate, maxSamples: capabilities.analysisMaxSeconds === null ? Number.MAX_SAFE_INTEGER : maxRecordingSamples(sampleRate),
            settings: { ...resolveLiveSettings(config), exercise: config.exercise },
          }));
        }
        const startedConfig = await wait(new Promise<Contracts['RealtimeConfig']>(resolve => {
          capture = application.startLive(config, event => {
            if (token === generation) handleEvent(event, resolve);
          }, options.finalize && { ...options.finalize, ...(take ? { record_id: take.id } : {}) });
        }));
        if (token !== generation) throw new CaptureCancelledError();
        if (stopRequested) return;
        clearTimers();
        timeout = setTimeout(() => rejectStart?.(new Error('The microphone did not deliver audio. Check your audio device and try again.')), 10000);
        const firstAudio = new Promise<void>(resolve => { audioReady = resolve; });
        source = context.createMediaStreamSource(stream);
        worklet = new AudioWorkletNode(context, 'mic-capture-processor', { processorOptions: { packetDurationMs } });
        mute = context.createGain(); mute.gain.value = 0;
        worklet.port.onmessage = ({ data }) => receivePcm(data);
        context.onstatechange = () => {
          if (state === 'starting' && context?.state === 'running' && receivedFrames > 0) audioReady?.();
          else if (state === 'running' && context?.state !== 'running') interrupted('Audio capture was interrupted.');
        };
        source.connect(worklet); worklet.connect(mute).connect(context.destination);
        await wait(Promise.all([context.state === 'suspended' ? context.resume() : Promise.resolve(), firstAudio]));
        if (token !== generation) throw new CaptureCancelledError();
        if (context.state !== 'running') throw new Error('Audio capture was interrupted before it started.');
        clearTimers(); rejectStart = undefined; audioReady = undefined;
        state = 'running';
        document.addEventListener('visibilitychange', visibility);
        navigator.mediaDevices.addEventListener('devicechange', deviceChange);
        callbacks.onStarted?.(startedConfig);
        callbacks.onStatus?.('Live preview running.');
      } catch (error) {
        if (token === generation) cleanup();
        if (error instanceof CaptureCancelledError) throw error;
        throw microphoneError(error) ?? new Error(errorMessage(error));
      }
    },
    stop() {
      if (state === 'idle' || state === 'stopping') return;
      if (state === 'starting') { cleanup(); callbacks.onDiscarded?.(); return; }
      awaitFinalization();
      if (worklet) worklet.port.postMessage({ type: 'flush' }); else finishStop();
    },
    discard() { if (state === 'idle' || state === 'discarding' || saving) return;
      if (state === 'starting') { cleanup(); callbacks.onDiscarded?.(); return; }
      state = 'discarding'; stopRequested = true;
      clearTimers(); timeout = setTimeout(() => { if (state === 'discarding') { cleanup(); callbacks.onDiscarded?.(); } }, 5000);
      stopTracks(); if (capture?.isOpen()) capture.discard(); else { cleanup(); callbacks.onDiscarded?.(); }
    },
    interrupt(error) {
      if (state === 'starting' || state === 'running') interrupted(`The recording could not be written to browser storage. ${errorMessage(error)}`);
      else callbacks.onStatus?.(errorMessage(error));
    },
    getState: () => state,
  };
}
export const realtimeClient = { isSupported: detectSupport, create };
