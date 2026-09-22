import { ApplicationError, validate, validateSettings } from '../application/contracts';
import type { AnalysisSettings, Contracts } from '../application/contracts';
import type { LiveCapture, LiveEvent } from '../application/operations';
import type { BrowserAnalysisRuntime, LiveLease } from './scheduler';
import { LIVE_PROTOCOL, parseLiveResponse } from './live-protocol';
import type { LiveRequest } from './live-protocol';

export const MAX_PREVIEW_CHUNKS = 4;
export const MAX_RECORDING_BYTES = 64 * 1024 * 1024;
export const MAX_RECORDING_SECONDS = 600;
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

export function recordingFile(chunks: ArrayBuffer[], sampleCount: number, sampleRate: number): File {
  const header = new ArrayBuffer(44);
  const view = new DataView(header);
  const word = (offset: number, value: string) => [...value].forEach((c, i) => view.setUint8(offset + i, c.charCodeAt(0)));
  word(0, 'RIFF'); view.setUint32(4, 36 + sampleCount * 4, true); word(8, 'WAVE');
  word(12, 'fmt '); view.setUint32(16, 16, true); view.setUint16(20, 3, true);
  view.setUint16(22, 1, true); view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 4, true); view.setUint16(32, 4, true); view.setUint16(34, 32, true);
  word(36, 'data'); view.setUint32(40, sampleCount * 4, true);
  return new File([header, ...chunks], 'realtime-session.wav', { type: 'audio/wav' });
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
        onEvent({ type: 'error', error: {
          code: error instanceof ApplicationError ? error.code : 'LIVE_FAILED',
          message: error instanceof Error ? error.message : String(error),
        } });
      }
      function armTimeout(ms = WORKER_TIMEOUT_MS) {
        clearTimer(); timer = setTimeout(() => fail(new ApplicationError('LIVE_INTERRUPTED',
          'Live analysis stopped responding. The interrupted recording was not saved.')), ms);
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
        acquired.worker.onerror = () => fail(new ApplicationError('LIVE_INTERRUPTED', 'The live worker restarted. Recording stopped.'));
        acquired.worker.onmessageerror = () => fail(new ApplicationError('CONTRACT_INVALID', 'Live worker message could not be read.'));
        acquired.worker.onmessage = ({ data }) => {
          try {
            const response = parseLiveResponse(data);
            if (response.id !== id || state === 'closed') return;
            if (response.type === 'error') { fail(new ApplicationError(response.error.code, response.error.message)); return; }
            if (response.type === 'started' && state === 'starting') {
              clearTimer(); state = 'running'; onEvent({ type: 'started', config: response.config });
            } else if (response.type === 'packets' && state === 'running') {
              if (response.sequence !== inFlight) throw new ApplicationError('CONTRACT_INVALID', 'Live packet order changed.');
              clearTimer(); inFlight = undefined;
              response.packets.forEach(packet => onEvent({ type: 'packet', packet }));
              pump();
            }
          } catch (error) { fail(error); }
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
          const count = samples.byteLength / 4;
          if ((sampleCount + count) * 4 > MAX_RECORDING_BYTES || (sampleCount + count) / sampleRate > MAX_RECORDING_SECONDS) {
            const error = new ApplicationError('RESOURCE_EXHAUSTED', 'Recording reached the browser capture limit. Start a shorter take.');
            fail(error); throw error;
          }
          const timestamp = sampleCount / sampleRate;
          chunks.push(samples); sampleCount += count;
          if (queue.length === MAX_PREVIEW_CHUNKS) {
            const dropped = queue.shift()!; droppedPackets += 1; droppedSamples += dropped.samples.byteLength / 4;
          }
          queue.push({ samples: samples.slice(0), timestamp, sequence: sequence++ });
          pump();
        },
        stop() {
          if (state !== 'running') { fail(new ApplicationError('CANCELLED', 'Recording cancelled before live analysis was ready.')); return; }
          state = 'finalizing'; release();
          if (sampleCount < sampleRate) { fail(new ApplicationError('AUDIO_TOO_SHORT', 'Record at least one second before saving.')); return; }
          const file = recordingFile(chunks, sampleCount, sampleRate);
          chunks = [];
          void options.finalize(file, resolvedSettings, finalize?.mode ?? 'analyze', finalize?.label)
            .then(result => { if (state !== 'closed') { state = 'closed'; onEvent({ type: 'stopped', jobId: result.job_id }); } })
            .catch(fail);
        },
        discard() { if (state !== 'closed') { close(); onEvent({ type: 'discarded' }); } },
        close,
      };
    },
  };
}
