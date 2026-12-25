import { sha256Hex } from './application/sha256';
import { readViewState, writeViewState } from './shared/view-storage';

// Opening the microphone and asking about it: support, permission, the browser's refusals and
// a level meter. The live capture in realtime-client.ts and Practice's microphone panel use it.
/** The browser refused the microphone (`denied`) or has none to give (`missing`). */
export class MicrophoneError extends Error {
  constructor(
    readonly problem: 'denied' | 'missing',
    message: string
  ) {
    super(message);
  }
}
/** True for a host name that reaches this computer: `localhost`, a `.localhost` name, a 127.x.x.x address or `[::1]` (as `location.hostname` gives it). */
export function isLoopbackHost(hostname: string): boolean {
  return (
    hostname === 'localhost' ||
    hostname.endsWith('.localhost') ||
    hostname === '[::1]' ||
    /^127(\.\d{1,3}){3}$/.test(hostname)
  );
}
export function audioConstructor(): typeof AudioContext | undefined {
  return (
    globalThis.AudioContext ??
    (window as Window & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
  );
}
export function detectSupport(): { ok: boolean; reason?: string } {
  if (!window.isSecureContext && !isLoopbackHost(window.location.hostname))
    return { ok: false, reason: 'Microphone capture requires a secure context.' };
  if (!navigator.mediaDevices?.getUserMedia)
    return { ok: false, reason: 'This browser does not expose microphone capture.' };
  if (!audioConstructor())
    return { ok: false, reason: 'This browser does not support AudioContext.' };
  if (!globalThis.AudioWorkletNode)
    return { ok: false, reason: 'This browser does not support AudioWorklet.' };
  return { ok: true };
}
/** getUserMedia's refusals, by the names browsers give them, as the problem Practice shows; null for any other error. */
export function microphoneError(error: unknown): MicrophoneError | null {
  if (!(error instanceof Error)) return null;
  if (error.name === 'NotAllowedError' || error.name === 'PermissionDeniedError')
    return new MicrophoneError('denied', 'Microphone permission was denied.');
  if (error.name === 'NotFoundError' || error.name === 'DevicesNotFoundError')
    return new MicrophoneError('missing', 'No microphone was found.');
  return null;
}
/** Opens the microphone unprocessed (live analysis needs the raw signal), on `deviceId` when the person chose one. */
export function openMicrophone(deviceId?: string): Promise<MediaStream> {
  return navigator.mediaDevices.getUserMedia({
    audio: {
      echoCancellation: false,
      noiseSuppression: false,
      autoGainControl: false,
      ...(deviceId ? { deviceId: { ideal: deviceId } } : {}),
    },
  });
}
const SALT_KEY = 'captureSetupSalt';

/** Only the salted digest leaves this browser. Group IDs can rotate between page loads. */
export async function setupFingerprint(track: MediaStreamTrack): Promise<string | undefined> {
  const { deviceId, groupId } = track.getSettings();
  if (!deviceId || !globalThis.crypto?.subtle) return;
  let id = deviceId;
  if (id === 'default' || id === 'communications') {
    if (!groupId) return;
    const group = (await navigator.mediaDevices.enumerateDevices()).filter(
      (d) =>
        d.kind === 'audioinput' &&
        d.groupId === groupId &&
        d.deviceId !== 'default' &&
        d.deviceId !== 'communications'
    );
    // The inputs of one sound chip can share a group. The default's label is then “Default - ” and the name
    // of its own, and two inputs of that name cannot be told apart.
    const matches =
      group.length > 1
        ? group.filter((d) => d.label === track.label.slice(track.label.indexOf(' - ') + 3))
        : group;
    if (matches.length !== 1 || !matches[0].deviceId) return;
    id = matches[0].deviceId;
  }
  if (!readViewState(SALT_KEY)) writeViewState(SALT_KEY, crypto.randomUUID());
  const salt = readViewState(SALT_KEY);
  if (!salt) return;
  const bytes = new TextEncoder().encode(JSON.stringify([salt, id]));
  return (await sha256Hex(bytes)).slice(0, 32);
}

/** The site's microphone permission, or `prompt` where the browser cannot say without asking. */
export async function microphonePermission(): Promise<PermissionState> {
  const status = await navigator.permissions?.query({ name: 'microphone' }).catch(() => null);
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
    stream.getTracks().forEach((track) => track.stop());
    void context
      .close()
      .catch((error) => console.warn('Failed to close the microphone level:', error));
  };
}
