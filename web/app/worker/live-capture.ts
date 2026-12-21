import { APP_CANCELED } from '../shared/cancellation';
import { LIVE_MAX_SECONDS, liveLimitMessage } from '../application/audio-length';
import { ApplicationError, validate, validateSettings } from '../application/contracts';
import type { AnalysisSettings, Contracts, ErrorInfo } from '../application/contracts';
import type { LiveCapture, LiveEvent } from '../application/operations';
import { captured, type BrowserAnalysisRuntime, type LiveLease } from './scheduler';
import { ARCHIVE_LIMITS } from '../storage/archive-format';
import type { TakeLog } from '../storage/takes';
import { LIVE_PROTOCOL, parseLiveResponse } from './live-protocol';
import { BYTES_PER_SAMPLE, WAV_HEADER_BYTES, pcm16, recordingFile } from '../application/wav';
import type { LiveRequest, LiveResponse } from './live-protocol';

export const MAX_PREVIEW_CHUNKS = 4;
const WORKER_TIMEOUT_MS = 30000;
const CONFIG_KEYS = [
  'schema_version',
  'sample_rate_hz',
  'channel_count',
  'pitch_floor_hz',
  'pitch_ceiling_hz',
  'min_level_dbfs',
  'enabled_metrics',
  'rolling_window_s',
  'packet_duration_s',
  'exercise',
] as const;
const SETTINGS_KEYS = [
  'pitch_floor',
  'pitch_ceiling',
  'formant_mode',
  'adaptive_pitch',
  'optimize_formant_ceiling',
  'model',
  'backend',
  'goal_profile',
  'sibilant_method',
  'passage_text',
  'passage_id',
  'alignment_backend',
  'alignment_language',
  'speaker_similarity_method',
  'speaker_reference',
  'setup_fingerprint',
] as const;
export function resolveLiveSettings(
  start: Contracts['RealtimeStart'],
  settings: AnalysisSettings = {}
): AnalysisSettings {
  return validateSettings({
    ...(start.profile !== undefined ? { goal_profile: start.profile } : {}),
    ...(start.pitch_floor_hz !== undefined ? { pitch_floor: start.pitch_floor_hz } : {}),
    ...(start.pitch_ceiling_hz !== undefined ? { pitch_ceiling: start.pitch_ceiling_hz } : {}),
    ...Object.fromEntries(
      SETTINGS_KEYS.filter((key) => start[key] !== undefined).map((key) => [key, start[key]])
    ),
    ...settings,
  });
}

export interface BrowserLiveOptions {
  runtime: Pick<BrowserAnalysisRuntime, 'reserveLive'>;
  finalize(
    file: File,
    settings: AnalysisSettings,
    mode: 'hold' | 'analyze',
    label?: string,
    recordId?: string
  ): Promise<{ job_id: string }>;
  /** Keeps a copy of each take while it is recorded, for recovery after the tab closes. */
  takes?: Pick<TakeLog, 'begin'>;
}

// A take is limited to the length the browser analyzes, and to what fits in one backup
// archive artifact: 67,108,842 samples, which only binds above about 223.7 kHz at 300 s.
export function maxRecordingSamples(sampleRate: number): number {
  return Math.min(
    LIVE_MAX_SECONDS * sampleRate,
    Math.floor((ARCHIVE_LIMITS.artifactBytes - WAV_HEADER_BYTES) / BYTES_PER_SAMPLE)
  );
}

function errorInfo(error: unknown): ErrorInfo {
  return {
    code: error instanceof ApplicationError ? error.code : 'LIVE_FAILED',
    message: error instanceof Error ? error.message : String(error),
  };
}

export function createBrowserLiveRuntime(options: BrowserLiveOptions) {
  return {
    startLive(
      start: Contracts['RealtimeStart'],
      onEvent: (event: LiveEvent) => void,
      finalize?: { mode: 'hold'; label?: string; record_id?: string },
      settings: AnalysisSettings = {}
    ): LiveCapture {
      validate('RealtimeStart', start);
      const config = validate(
        'RealtimeConfig',
        Object.fromEntries(
          CONFIG_KEYS.filter((key) => start[key] !== undefined).map((key) => [key, start[key]])
        )
      );
      config.schema_version = 'realtime-config-v1';
      if (config.channel_count !== 1 || !config.sample_rate_hz)
        throw new ApplicationError(
          'CONTRACT_INVALID',
          'Browser capture requires mono PCM at its source rate.'
        );
      const sampleRate = config.sample_rate_hz;
      const maxSamples = maxRecordingSamples(sampleRate);
      const resolvedSettings = resolveLiveSettings(start, settings);
      const id = crypto.randomUUID();
      const reservation = new AbortController();
      let lease: LiveLease | undefined;
      let state: 'starting' | 'running' | 'finalizing' | 'closed' = 'starting';
      let chunks: ArrayBuffer[] = [];
      let sampleCount = 0;
      // Set by `discard`. A save in progress then reports nothing; a plain `close` still lets it
      // report its job id or hand the take back.
      let discarded = false;
      // A write failure after Stop is not reported: the take in memory is being saved, and a
      // failed save hands it back for download.
      const log = !finalize?.record_id
        ? options.takes?.begin(
            { sampleRate, maxSamples, settings: resolvedSettings, label: finalize?.label ?? null },
            (error) => {
              if (state === 'running')
                interrupt(
                  new ApplicationError(
                    'RECORDING_STORAGE_FAILED',
                    `The recording could not be written to browser storage. ${errorInfo(error).message}`
                  )
                );
            }
          )
        : undefined;
      // The log is deleted once the take is saved or nothing of it is kept; otherwise it stays
      // for recovery on the next start.
      function endLog(keep: boolean) {
        if (log)
          void (keep ? log.close() : log.remove()).catch((error) =>
            console.warn(
              'The unsaved copy of the take could not be updated; it will be offered again on the next start.',
              error
            )
          );
      }
      let queue: { samples: ArrayBuffer; timestamp: number; sequence: number }[] = [];
      let inFlight: number | undefined;
      let sequence = 0;
      let droppedPackets = 0;
      let droppedSamples = 0;
      let timer: ReturnType<typeof setTimeout> | undefined;
      // True from `started` until the worker fails. Only an open session is closed, which keeps
      // the worker for the next operation; any other release terminates it.
      let sessionOpen = false;
      function clearTimer() {
        if (timer !== undefined) clearTimeout(timer);
        timer = undefined;
      }
      function release() {
        clearTimer();
        reservation.abort(APP_CANCELED);
        const held = lease;
        lease = undefined;
        if (held) {
          held.worker.onmessage = null;
          held.worker.onerror = null;
          held.worker.onmessageerror = null;
          if (sessionOpen) closeSession(held);
          else held.release();
        }
        sessionOpen = false;
        queue = [];
        inFlight = undefined;
      }
      // Sends `close` and returns the worker once it answers `closed`. The worker handles a feed
      // within one task, so a packet still in flight arrives first and is ignored. Any other
      // answer, a crash or no answer terminates the worker.
      function closeSession(held: LiveLease) {
        const worker = held.worker;
        const done = (reusable: boolean) => {
          clearTimeout(deadline);
          worker.onmessage = null;
          worker.onerror = null;
          worker.onmessageerror = null;
          held.release(reusable);
        };
        const deadline = setTimeout(() => done(false), WORKER_TIMEOUT_MS);
        worker.onerror = () => done(false);
        worker.onmessageerror = () => done(false);
        worker.onmessage = ({ data }) => {
          let response: LiveResponse;
          try {
            response = parseLiveResponse(data);
          } catch {
            done(false);
            return;
          }
          if (response.id === id && response.type !== 'packets') done(response.type === 'closed');
        };
        worker.postMessage({
          kind: 'live',
          version: LIVE_PROTOCOL,
          id,
          type: 'close',
        } satisfies LiveRequest);
      }
      // Closing a running take keeps its log; a finalizing take's log follows the save outcome.
      function close() {
        if (state === 'running') endLog(true);
        else if (state === 'starting') endLog(false);
        state = 'closed';
        chunks = [];
        release();
      }
      function fail(error: unknown) {
        if (state === 'closed') return;
        endLog(false);
        close();
        onEvent({ type: 'error', error: errorInfo(error) });
      }
      // Ends the take and saves the audio captured so far. A failure while
      // saving hands the take back in the error event for download.
      function save(interruption?: ErrorInfo) {
        state = 'finalizing';
        release();
        if (sampleCount < sampleRate) {
          fail(
            interruption
              ? new ApplicationError(
                  interruption.code,
                  interruption.message + ' Less than one second was recorded, so nothing was kept.'
                )
              : new ApplicationError('AUDIO_TOO_SHORT', 'Record at least one second before saving.')
          );
          return;
        }
        const file = recordingFile(chunks, sampleCount, sampleRate, 'realtime-session.wav');
        // Preview packets can be dropped. Use the exact quantized capture that went into the WAV.
        if (finalize?.mode === 'hold' && sampleCount <= 15 * sampleRate) {
          const samples = new Float32Array(sampleCount);
          let offset = 0;
          for (const chunk of chunks)
            for (const v of new Int16Array(chunk)) samples[offset++] = v / 32768;
          captured.set(file, { samples, sampleRate });
        }
        chunks = [];
        void options
          .finalize(
            file,
            resolvedSettings,
            finalize?.mode ?? 'analyze',
            finalize?.label,
            finalize?.record_id
          )
          .then((result) => {
            endLog(false);
            if (!discarded) {
              state = 'closed';
              onEvent({ type: 'stopped', jobId: result.job_id });
            }
          })
          .catch((error) => {
            endLog(true);
            if (discarded) return;
            state = 'closed';
            const cause = errorInfo(error);
            onEvent({
              type: 'error',
              recording: file,
              error: {
                code: cause.code,
                message: `The recording could not be saved. ${cause.message} Download the take to keep it.`,
              },
            });
          });
      }
      // A failure after capture started keeps the audio recorded so far;
      // losing the live preview never costs the recording.
      function interrupt(error: unknown) {
        if (state !== 'running') {
          fail(error);
          return;
        }
        const info = errorInfo(error);
        if (sampleCount >= sampleRate) onEvent({ type: 'interrupted', error: info });
        save(info);
      }
      // The worker cannot be reused after it failed.
      function workerFailed(error: unknown) {
        sessionOpen = false;
        interrupt(error);
      }
      function armTimeout(ms = WORKER_TIMEOUT_MS) {
        clearTimer();
        timer = setTimeout(
          () =>
            workerFailed(
              new ApplicationError('LIVE_INTERRUPTED', 'Live analysis stopped responding.')
            ),
          ms
        );
      }
      function post(request: LiveRequest, transfer?: Transferable[]) {
        if (!lease)
          throw new ApplicationError('LIVE_INTERRUPTED', 'The live worker is unavailable.');
        lease.worker.postMessage(request, transfer);
      }
      function pump() {
        if (state !== 'running' || inFlight !== undefined || !queue.length) return;
        const next = queue.shift()!;
        inFlight = next.sequence;
        armTimeout();
        post(
          {
            kind: 'live',
            version: LIVE_PROTOCOL,
            id,
            type: 'feed',
            ...next,
            queueDepth: queue.length,
            droppedPackets,
            droppedSamples,
          },
          [next.samples]
        );
      }
      void options.runtime
        .reserveLive(reservation.signal)
        .then((acquired) => {
          // No session was started on this worker, so it is still idle.
          if (state === 'closed') {
            acquired.release(true);
            return;
          }
          lease = acquired;
          acquired.worker.onerror = () =>
            workerFailed(new ApplicationError('LIVE_INTERRUPTED', 'The live worker restarted.'));
          acquired.worker.onmessageerror = () =>
            workerFailed(
              new ApplicationError('CONTRACT_INVALID', 'Live worker message could not be read.')
            );
          acquired.worker.onmessage = ({ data }) => {
            try {
              const response = parseLiveResponse(data);
              if (response.id !== id || state === 'closed') return;
              if (response.type === 'error') {
                workerFailed(new ApplicationError(response.error.code, response.error.message));
                return;
              }
              if (response.type === 'started' && state === 'starting') {
                clearTimer();
                state = 'running';
                sessionOpen = true;
                onEvent({ type: 'started', config: response.config });
              } else if (response.type === 'packets' && state === 'running') {
                if (response.sequence !== inFlight)
                  throw new ApplicationError('CONTRACT_INVALID', 'Live packet order changed.');
                clearTimer();
                inFlight = undefined;
                response.packets.forEach((packet) => onEvent({ type: 'packet', packet }));
                pump();
              }
            } catch (error) {
              workerFailed(error);
            }
          };
          armTimeout(120000);
          post({
            kind: 'live',
            version: LIVE_PROTOCOL,
            id,
            type: 'start',
            config,
          });
        })
        .catch(fail);
      return {
        isOpen: () => state === 'running',
        sendAudio(samples) {
          if (state !== 'running')
            throw new ApplicationError('LIVE_INTERRUPTED', 'Live capture is not running.');
          if (
            !samples.byteLength ||
            samples.byteLength % 4 ||
            !new Float32Array(samples).every(Number.isFinite)
          )
            throw new ApplicationError('INVALID_AUDIO', 'Captured PCM is invalid.');
          const room = maxSamples - sampleCount;
          if (samples.byteLength / 4 >= room) {
            const last = pcm16(new Float32Array(samples, 0, room)).buffer;
            chunks.push(last);
            sampleCount = maxSamples;
            log?.append(last);
            interrupt(
              new ApplicationError('RESOURCE_EXHAUSTED', liveLimitMessage(maxSamples / sampleRate))
            );
            return;
          }
          const timestamp = sampleCount / sampleRate;
          const pcm = pcm16(new Float32Array(samples)).buffer;
          chunks.push(pcm);
          sampleCount += samples.byteLength / 4;
          log?.append(pcm);
          if (queue.length === MAX_PREVIEW_CHUNKS) {
            const dropped = queue.shift()!;
            droppedPackets += 1;
            droppedSamples += dropped.samples.byteLength / 4;
          }
          queue.push({ samples: samples.slice(0), timestamp, sequence: sequence++ });
          pump();
        },
        stop() {
          if (state !== 'running') {
            fail(
              new ApplicationError(
                'CANCELLED',
                'Recording canceled before live analysis was ready.'
              )
            );
            return;
          }
          save();
        },
        discard() {
          if (state !== 'closed') {
            discarded = true;
            endLog(false);
            close();
            onEvent({ type: 'discarded' });
          }
        },
        close,
      };
    },
  };
}
