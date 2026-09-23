import { ApplicationError, validate, validateSettings } from '../application/contracts';
import type { AnalysisSettings, Contracts, ErrorInfo } from '../application/contracts';
import type { LiveCapture, LiveEvent } from '../application/operations';
import type { BrowserAnalysisRuntime, LiveLease } from './scheduler';
import { ARCHIVE_LIMITS } from '../storage/interchange';
import { LIVE_PROTOCOL, parseLiveResponse } from './live-protocol';
import type { LiveRequest } from './live-protocol';

export const MAX_PREVIEW_CHUNKS = 4;
export const MAX_RECORDING_SECONDS = 600;
const WAV_HEADER_BYTES = 44;
const WORKER_TIMEOUT_MS = 30000;
const CONFIG_KEYS = ['schema_version', 'sample_rate_hz', 'channel_count', 'pitch_floor_hz',
  'pitch_ceiling_hz', 'min_level_dbfs', 'enabled_metrics', 'rolling_window_s',
  'packet_duration_s', 'exercise'] as const;
const SETTINGS_KEYS = ['pitch_floor', 'pitch_ceiling', 'formant_mode', 'adaptive_pitch',
  'optimize_formant_ceiling', 'model', 'backend', 'goal_profile', 'sibilant_method',
  'alignment_backend', 'alignment_language', 'speaker_similarity_method', 'speaker_reference'] as const;
export interface BrowserLiveOptions {
  runtime: Pick<BrowserAnalysisRuntime, 'reserveLive'>;
  manifestUrl: string;
  expectedApplicationSha256?: string;
  finalize(file: File, settings: AnalysisSettings, mode: 'hold' | 'analyze', label?: string): Promise<{ job_id: string }>;
}

// Saved takes use the native recorder's format (realtime/recorder.py): mono
// 16-bit PCM, samples clipped to [-1, 1], scaled by 32767 in float32 and
// rounded half to even, so a take is the same input on both platforms.
const INT16_MAX = 32767;
const BYTES_PER_SAMPLE = 2;

function roundHalfEven(value: number): number {
  const floor = Math.floor(value);
  const fraction = value - floor;
  if (fraction !== 0.5) return Math.round(value);
  return floor % 2 === 0 ? floor : floor + 1;
}

export function pcm16(samples: Float32Array): Int16Array<ArrayBuffer> {
  const out = new Int16Array(samples.length);
  for (let i = 0; i < samples.length; i++)
    out[i] = roundHalfEven(Math.fround(Math.min(1, Math.max(-1, samples[i])) * INT16_MAX));
  return out;
}

export function recordingFile(chunks: ArrayBuffer[], sampleCount: number, sampleRate: number): File {
  const header = new ArrayBuffer(WAV_HEADER_BYTES);
  const view = new DataView(header);
  const word = (offset: number, value: string) => [...value].forEach((c, i) => view.setUint8(offset + i, c.charCodeAt(0)));
  const dataBytes = sampleCount * BYTES_PER_SAMPLE;
  word(0, 'RIFF'); view.setUint32(4, 36 + dataBytes, true); word(8, 'WAVE');
  word(12, 'fmt '); view.setUint32(16, 16, true); view.setUint16(20, 1, true);
  view.setUint16(22, 1, true); view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * BYTES_PER_SAMPLE, true); view.setUint16(32, BYTES_PER_SAMPLE, true);
  view.setUint16(34, 8 * BYTES_PER_SAMPLE, true);
  word(36, 'data'); view.setUint32(40, dataBytes, true);
  return new File([header, ...chunks], 'realtime-session.wav', { type: 'audio/wav' });
}

// A take is limited to MAX_RECORDING_SECONDS, and to what fits in one backup
// archive artifact, which only matters above 96 kHz.
export function maxRecordingSamples(sampleRate: number): number {
  return Math.min(MAX_RECORDING_SECONDS * sampleRate,
    Math.floor((ARCHIVE_LIMITS.artifactBytes - WAV_HEADER_BYTES) / BYTES_PER_SAMPLE));
}

function durationLabel(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  const rest = Math.floor(seconds % 60);
  return rest ? `${minutes} min ${rest} s` : `${minutes}-minute`;
}

function errorInfo(error: unknown): ErrorInfo {
  return {
    code: error instanceof ApplicationError ? error.code : 'LIVE_FAILED',
    message: error instanceof Error ? error.message : String(error),
  };
}

export function createBrowserLiveRuntime(options: BrowserLiveOptions) {
  return {
    startLive(start: Contracts['RealtimeStart'], onEvent: (event: LiveEvent) => void,
      finalize?: { mode: 'hold'; label?: string }, settings: AnalysisSettings = {}): LiveCapture {
      validate('RealtimeStart', start);
      const config = validate('RealtimeConfig', Object.fromEntries(CONFIG_KEYS
        .filter(key => start[key] !== undefined).map(key => [key, start[key]])));
      config.schema_version = 'realtime-config-v1';
      if (config.channel_count !== 1 || !config.sample_rate_hz)
        throw new ApplicationError('CONTRACT_INVALID', 'Browser capture requires mono PCM at its source rate.');
      const sampleRate = config.sample_rate_hz;
      const maxSamples = maxRecordingSamples(sampleRate);
      const resolvedSettings = validateSettings({
        ...(start.profile !== undefined ? { goal_profile: start.profile } : {}),
        ...(start.pitch_floor_hz !== undefined ? { pitch_floor: start.pitch_floor_hz } : {}),
        ...(start.pitch_ceiling_hz !== undefined ? { pitch_ceiling: start.pitch_ceiling_hz } : {}),
        ...Object.fromEntries(SETTINGS_KEYS.filter(key => start[key] !== undefined).map(key => [key, start[key]])),
        ...settings,
      });
      const id = crypto.randomUUID();
      const reservation = new AbortController();
      let lease: LiveLease | undefined;
      let state: 'starting' | 'running' | 'finalizing' | 'closed' = 'starting';
      let chunks: ArrayBuffer[] = [];
      let sampleCount = 0;
      let queue: { samples: ArrayBuffer; timestamp: number; sequence: number }[] = [];
      let inFlight: number | undefined;
      let sequence = 0;
      let droppedPackets = 0;
      let droppedSamples = 0;
      let timer: ReturnType<typeof setTimeout> | undefined;
      function clearTimer() { if (timer !== undefined) clearTimeout(timer); timer = undefined; }
      function release() {
        clearTimer(); reservation.abort();
        if (lease) { lease.worker.onmessage = null; lease.worker.onerror = null;
          lease.worker.onmessageerror = null; lease.release(); lease = undefined; }
        queue = []; inFlight = undefined;
      }
      function close() { state = 'closed'; chunks = []; release(); }
      function fail(error: unknown) {
        if (state === 'closed') return;
        close();
        onEvent({ type: 'error', error: errorInfo(error) });
      }
      // Ends the take and saves the audio captured so far. A failure while
      // saving hands the take back in the error event for download.
      function save(interruption?: ErrorInfo) {
        state = 'finalizing'; release();
        if (sampleCount < sampleRate) {
          fail(interruption
            ? new ApplicationError(interruption.code, interruption.message + ' Less than one second was recorded, so nothing was kept.')
            : new ApplicationError('AUDIO_TOO_SHORT', 'Record at least one second before saving.'));
          return;
        }
        const file = recordingFile(chunks, sampleCount, sampleRate);
        chunks = [];
        void options.finalize(file, resolvedSettings, finalize?.mode ?? 'analyze', finalize?.label)
          .then(result => { if (state !== 'closed') { state = 'closed'; onEvent({ type: 'stopped', jobId: result.job_id }); } })
          .catch(error => {
            if (state === 'closed') return;
            state = 'closed';
            const cause = errorInfo(error);
            onEvent({ type: 'error', recording: file, error: { code: cause.code,
              message: `The recording could not be saved. ${cause.message} Download the take to keep it.` } });
          });
      }
      // A failure after capture started keeps the audio recorded so far;
      // losing the live preview never costs the recording.
      function interrupt(error: unknown) {
        if (state !== 'running') { fail(error); return; }
        const info = errorInfo(error);
        if (sampleCount >= sampleRate) onEvent({ type: 'interrupted', error: info });
        save(info);
      }
      function armTimeout(ms = WORKER_TIMEOUT_MS) {
        clearTimer(); timer = setTimeout(() => interrupt(new ApplicationError('LIVE_INTERRUPTED',
          'Live analysis stopped responding.')), ms);
      }
      function post(request: LiveRequest, transfer?: Transferable[]) {
        if (!lease) throw new ApplicationError('LIVE_INTERRUPTED', 'The live worker is unavailable.');
        lease.worker.postMessage(request, transfer);
      }
      function pump() {
        if (state !== 'running' || inFlight !== undefined || !queue.length) return;
        const next = queue.shift()!;
        inFlight = next.sequence;
        armTimeout();
        post({ kind: 'live', version: LIVE_PROTOCOL, id, type: 'feed', ...next,
          queueDepth: queue.length, droppedPackets, droppedSamples }, [next.samples]);
      }
      void options.runtime.reserveLive(reservation.signal).then(acquired => {
        if (state === 'closed') { acquired.release(); return; }
        lease = acquired;
        acquired.worker.onerror = () => interrupt(new ApplicationError('LIVE_INTERRUPTED', 'The live worker restarted.'));
        acquired.worker.onmessageerror = () => interrupt(new ApplicationError('CONTRACT_INVALID', 'Live worker message could not be read.'));
        acquired.worker.onmessage = ({ data }) => {
          try {
            const response = parseLiveResponse(data);
            if (response.id !== id || state === 'closed') return;
            if (response.type === 'error') { interrupt(new ApplicationError(response.error.code, response.error.message)); return; }
            if (response.type === 'started' && state === 'starting') {
              clearTimer(); state = 'running'; onEvent({ type: 'started', config: response.config });
            } else if (response.type === 'packets' && state === 'running') {
              if (response.sequence !== inFlight) throw new ApplicationError('CONTRACT_INVALID', 'Live packet order changed.');
              clearTimer(); inFlight = undefined;
              response.packets.forEach(packet => onEvent({ type: 'packet', packet }));
              pump();
            }
          } catch (error) { interrupt(error); }
        };
        armTimeout(120000);
        post({ kind: 'live', version: LIVE_PROTOCOL, id, type: 'start', config,
          manifestUrl: options.manifestUrl, expectedApplicationSha256: options.expectedApplicationSha256 });
      }).catch(fail);
      return {
        isOpen: () => state === 'running',
        sendAudio(samples) {
          if (state !== 'running') throw new ApplicationError('LIVE_INTERRUPTED', 'Live capture is not running.');
          if (!samples.byteLength || samples.byteLength % 4 || !new Float32Array(samples).every(Number.isFinite))
            throw new ApplicationError('INVALID_AUDIO', 'Captured PCM is invalid.');
          const room = maxSamples - sampleCount;
          if (samples.byteLength / 4 >= room) {
            chunks.push(pcm16(new Float32Array(samples, 0, room)).buffer); sampleCount = maxSamples;
            interrupt(new ApplicationError('RESOURCE_EXHAUSTED', `Recording reached the ${durationLabel(maxSamples / sampleRate)} limit.`));
            return;
          }
          const timestamp = sampleCount / sampleRate;
          chunks.push(pcm16(new Float32Array(samples)).buffer); sampleCount += samples.byteLength / 4;
          if (queue.length === MAX_PREVIEW_CHUNKS) {
            const dropped = queue.shift()!; droppedPackets += 1; droppedSamples += dropped.samples.byteLength / 4;
          }
          queue.push({ samples: samples.slice(0), timestamp, sequence: sequence++ });
          pump();
        },
        stop() {
          if (state !== 'running') { fail(new ApplicationError('CANCELLED', 'Recording cancelled before live analysis was ready.')); return; }
          save();
        },
        discard() { if (state !== 'closed') { close(); onEvent({ type: 'discarded' }); } },
        close,
      };
    },
  };
}
