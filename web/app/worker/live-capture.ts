import { ANALYSIS_MAX_SECONDS, durationText } from '../application/audio-length';
import { ApplicationError, validate, validateSettings } from '../application/contracts';
import type { AnalysisSettings, Contracts, ErrorInfo } from '../application/contracts';
import { practiceRecord, submitPracticeAnalysis } from '../application/take-records';
import type { ApplicationOperations, LiveCapture, LiveEvent } from '../application/operations';
import type { BrowserAnalysisRuntime, LiveLease } from './scheduler';
import { ARCHIVE_LIMITS } from '../storage/interchange';
import type { TakeLog, TakeWriter } from '../storage/takes';
import { LIVE_PROTOCOL, parseLiveResponse } from './live-protocol';
import { BYTES_PER_SAMPLE, WAV_HEADER_BYTES, pcm16, recordingFile } from '../application/wav';
import type { LiveRequest, LiveResponse } from './live-protocol';

export const MAX_PREVIEW_CHUNKS = 4;
const WORKER_TIMEOUT_MS = 30000;
const CONFIG_KEYS = ['schema_version', 'sample_rate_hz', 'channel_count', 'pitch_floor_hz',
  'pitch_ceiling_hz', 'min_level_dbfs', 'enabled_metrics', 'rolling_window_s',
  'packet_duration_s', 'exercise'] as const;
const SETTINGS_KEYS = ['pitch_floor', 'pitch_ceiling', 'formant_mode', 'adaptive_pitch',
  'optimize_formant_ceiling', 'model', 'backend', 'goal_profile', 'sibilant_method',
  'alignment_backend', 'alignment_language', 'speaker_similarity_method', 'speaker_reference'] as const;
export function resolveLiveSettings(start: Contracts['RealtimeStart'], settings: AnalysisSettings = {}): AnalysisSettings {
  return validateSettings({
    ...(start.profile !== undefined ? { goal_profile: start.profile } : {}),
    ...(start.pitch_floor_hz !== undefined ? { pitch_floor: start.pitch_floor_hz } : {}),
    ...(start.pitch_ceiling_hz !== undefined ? { pitch_ceiling: start.pitch_ceiling_hz } : {}),
    ...Object.fromEntries(SETTINGS_KEYS.filter(key => start[key] !== undefined).map(key => [key, start[key]])),
    ...settings,
  });
}

export interface BrowserLiveOptions {
  runtime: Pick<BrowserAnalysisRuntime, 'reserveLive'>;
  manifestUrl: string;
  expectedApplicationSha256?: string;
  finalize(file: File, settings: AnalysisSettings, mode: 'hold' | 'analyze', label?: string, recordId?: string): Promise<{ job_id: string }>;
  /** Keeps a copy of each take while it is recorded, for recovery after the tab closes. */
  takes?: Pick<TakeLog, 'begin'>;
  /** Called when the worker rejects the runtime package it was asked to load. */
  onPackageFailure?: () => void;
}

// A take is limited to the length the browser analyzes, and to what fits in one backup
// archive artifact, which only matters above 96 kHz.
export function maxRecordingSamples(sampleRate: number): number {
  return Math.min(ANALYSIS_MAX_SECONDS * sampleRate,
    Math.floor((ARCHIVE_LIMITS.artifactBytes - WAV_HEADER_BYTES) / BYTES_PER_SAMPLE));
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
      finalize?: { mode: 'hold'; label?: string; record_id?: string }, settings: AnalysisSettings = {}): LiveCapture {
      validate('RealtimeStart', start);
      const config = validate('RealtimeConfig', Object.fromEntries(CONFIG_KEYS
        .filter(key => start[key] !== undefined).map(key => [key, start[key]])));
      config.schema_version = 'realtime-config-v1';
      if (config.channel_count !== 1 || !config.sample_rate_hz)
        throw new ApplicationError('CONTRACT_INVALID', 'Browser capture requires mono PCM at its source rate.');
      const sampleRate = config.sample_rate_hz;
      const maxSamples = maxRecordingSamples(sampleRate);
      const resolvedSettings = resolveLiveSettings(start, settings);
      const id = crypto.randomUUID();
      const reservation = new AbortController();
      let lease: LiveLease | undefined;
      let state: 'starting' | 'running' | 'finalizing' | 'closed' = 'starting';
      let chunks: ArrayBuffer[] = [];
      let sampleCount = 0;
      // A write failure after Stop is not reported: the take in memory is being saved, and a
      // failed save hands it back for download.
      const log = !finalize?.record_id ? options.takes?.begin({ sampleRate, maxSamples, settings: resolvedSettings, label: finalize?.label ?? null }, error => {
        if (state === 'running') interrupt(new ApplicationError('RECORDING_STORAGE_FAILED',
          `The recording could not be written to browser storage. ${errorInfo(error).message}`));
      }) : undefined;
      // The log is deleted once the take is saved or nothing of it is kept; otherwise it stays
      // for recovery on the next start.
      function endLog(keep: boolean) {
        if (log) void (keep ? log.close() : log.remove()).catch(error => console.warn('The unsaved copy of the take could not be updated; it will be offered again on the next start.', error));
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
      function clearTimer() { if (timer !== undefined) clearTimeout(timer); timer = undefined; }
      function release() {
        clearTimer(); reservation.abort();
        const held = lease;
        lease = undefined;
        if (held) {
          held.worker.onmessage = null; held.worker.onerror = null; held.worker.onmessageerror = null;
          if (sessionOpen) closeSession(held); else held.release();
        }
        sessionOpen = false; queue = []; inFlight = undefined;
      }
      // Sends `close` and returns the worker once it answers `closed`. The worker handles a feed
      // within one task, so a packet still in flight arrives first and is ignored. Any other
      // answer, a crash or no answer terminates the worker.
      function closeSession(held: LiveLease) {
        const worker = held.worker;
        const done = (reusable: boolean) => {
          clearTimeout(deadline);
          worker.onmessage = null; worker.onerror = null; worker.onmessageerror = null;
          held.release(reusable);
        };
        const deadline = setTimeout(() => done(false), WORKER_TIMEOUT_MS);
        worker.onerror = () => done(false);
        worker.onmessageerror = () => done(false);
        worker.onmessage = ({ data }) => {
          let response: LiveResponse;
          try { response = parseLiveResponse(data); } catch { done(false); return; }
          if (response.id === id && response.type !== 'packets') done(response.type === 'closed');
        };
        worker.postMessage({ kind: 'live', version: LIVE_PROTOCOL, id, type: 'close' } satisfies LiveRequest);
      }
      // Closing a running take keeps its log; a finalizing take's log follows the save outcome.
      function close() {
        if (state === 'running') endLog(true); else if (state === 'starting') endLog(false);
        state = 'closed'; chunks = []; release();
      }
      function fail(error: unknown) {
        if (state === 'closed') return;
        endLog(false); close();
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
        const file = recordingFile(chunks, sampleCount, sampleRate, 'realtime-session.wav');
        chunks = [];
        void options.finalize(file, resolvedSettings, finalize?.mode ?? 'analyze', finalize?.label, finalize?.record_id)
          .then(result => { endLog(false); if (state !== 'closed') { state = 'closed'; onEvent({ type: 'stopped', jobId: result.job_id }); } })
          .catch(error => {
            endLog(true);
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
      // The worker cannot be reused after it failed.
      function workerFailed(error: unknown) { sessionOpen = false; interrupt(error); }
      function armTimeout(ms = WORKER_TIMEOUT_MS) {
        clearTimer(); timer = setTimeout(() => workerFailed(new ApplicationError('LIVE_INTERRUPTED',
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
        // No session was started on this worker, so it is still idle.
        if (state === 'closed') { acquired.release(true); return; }
        lease = acquired;
        acquired.worker.onerror = () => workerFailed(new ApplicationError('LIVE_INTERRUPTED', 'The live worker restarted.'));
        acquired.worker.onmessageerror = () => workerFailed(new ApplicationError('CONTRACT_INVALID', 'Live worker message could not be read.'));
        acquired.worker.onmessage = ({ data }) => {
          try {
            const response = parseLiveResponse(data);
            if (response.id !== id || state === 'closed') return;
            if (response.type === 'error') {
              if (response.error.code === 'PACKAGE_FAILURE') options.onPackageFailure?.();
              workerFailed(new ApplicationError(response.error.code, response.error.message));
              return;
            }
            if (response.type === 'started' && state === 'starting') {
              clearTimer(); state = 'running'; sessionOpen = true; onEvent({ type: 'started', config: response.config });
            } else if (response.type === 'packets' && state === 'running') {
              if (response.sequence !== inFlight) throw new ApplicationError('CONTRACT_INVALID', 'Live packet order changed.');
              clearTimer(); inFlight = undefined;
              response.packets.forEach(packet => onEvent({ type: 'packet', packet }));
              pump();
            }
          } catch (error) { workerFailed(error); }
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
            const last = pcm16(new Float32Array(samples, 0, room)).buffer;
            chunks.push(last); sampleCount = maxSamples; log?.append(last);
            interrupt(new ApplicationError('RESOURCE_EXHAUSTED', `Recording reached the limit of ${durationText(maxSamples / sampleRate)}.`));
            return;
          }
          const timestamp = sampleCount / sampleRate;
          const pcm = pcm16(new Float32Array(samples)).buffer;
          chunks.push(pcm); sampleCount += samples.byteLength / 4; log?.append(pcm);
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
        discard() { if (state !== 'closed') { endLog(false); close(); onEvent({ type: 'discarded' }); } },
        close,
      };
    },
  };
}

/** A live take whose tab closed before the take was saved. */
export interface InterruptedTake {
  id: string;
  /** Null when the log was written by a version this one cannot read. */
  startedAt: string | null;
  durationSeconds: number | null;
  label: string | null;
  /** False for a log this version cannot read: it can be downloaded as raw bytes or discarded. */
  savable: boolean;
  /** True when the user deleted the take's practice record: it can be downloaded or discarded. */
  deleted: boolean;
}
export const TAKE_RECORD_DELETED = "This take's record was deleted — it can't be saved again.";
const recordDeleted = () => new ApplicationError('practice_record_deleted', TAKE_RECORD_DELETED, 409);
export interface TakeRecovery {
  list(): Promise<InterruptedTake[]>;
  /** The take in the saved recording format, or the log's raw bytes when it cannot be read. */
  file(id: string): Promise<File>;
  /** Saves the take through the live save path and queues its analysis, then deletes the log. */
  save(id: string): Promise<RecoveredSave>;
  saveOwned(writer: TakeWriter): Promise<RecoveredSave>;
  discardOwned(writer: TakeWriter, jobId?: string | null): Promise<void>;
  discard(id: string): Promise<void>;
}

interface RecoveredSave { job_id: string; practice?: Contracts['PracticeRecord'] }

export function createTakeRecovery(takes: Pick<TakeLog, 'list' | 'read' | 'remove' | 'withLock' | 'update'>,
  finalize: BrowserLiveOptions['finalize'], application?: Pick<ApplicationOperations, 'createPracticeRecord' | 'listPracticeRecords' | 'submitHeldJob' | 'deleteSession' | 'hasAnalysis'>): TakeRecovery {
  async function recording(id: string) {
    const { record, chunks } = await takes.read(id);
    if (!record) return { record, file: new File(chunks, `unsaved-take-${id}.pcm`, { type: 'application/octet-stream' }) };
    const sampleCount = chunks.reduce((total, chunk) => total + chunk.byteLength / BYTES_PER_SAMPLE, 0);
    return { record, sampleCount, file: recordingFile(chunks, sampleCount, record.sampleRate, 'realtime-session.wav') };
  }
  async function save(id: string, remove: () => Promise<void>): Promise<RecoveredSave> {
    const { record, sampleCount, file } = await recording(id);
    if (!record) throw new ApplicationError('TAKE_UNREADABLE', 'This recording was stored by another version of Vocal Analyzer. Download it or discard it.');
    if (record.deleted) throw recordDeleted();
    const { exercise, ...settings } = record.settings;
    let jobId = record.jobId;
    const linked = application && jobId && (await submitPracticeAnalysis(application, jobId)).linked;
    if (!linked) {
      if (sampleCount! < record.sampleRate) throw new ApplicationError('AUDIO_TOO_SHORT', 'Less than one second was recorded, so the take cannot be analyzed. Download it or discard it.');
      jobId = (await finalize(file, settings, 'analyze', record.label ?? undefined, record.context?.record_id)).job_id;
      await takes.update(id, { jobId });
    }
    let practice: Contracts['PracticeRecord'] | undefined;
    if (record.context) {
      if (!application) throw new ApplicationError('TAKE_UNREADABLE', 'Practice recovery requires practice storage.');
      if (!linked && !(await submitPracticeAnalysis(application, jobId!)).linked)
        throw new ApplicationError('NOT_FOUND', 'The analysis is unavailable. Save again to retry.', 404);
      try {
        practice = await application.createPracticeRecord(practiceRecord(record.context, sampleCount! / record.sampleRate, {
          exercise: exercise?.title ?? null, ...record.practice, session_id: jobId!,
        }));
      } catch (error) {
        if (!(error instanceof ApplicationError && error.code === 'practice_record_deleted')) throw error;
        // The user deleted this take's record: no record links the analysis this save made.
        await deleteAnalysis(jobId!);
        await takes.update(id, { deleted: true });
        throw recordDeleted();
      }
      if (!practice.session_id || !await application.hasAnalysis(practice.session_id))
        throw new ApplicationError('NOT_FOUND', 'The saved practice record has no available analysis. Save again to retry.', 404);
      jobId = practice.session_id;
    }
    await remove();
    return { job_id: jobId!, practice };
  }
  async function deleteAnalysis(jobId: string) {
    try { await application!.deleteSession(jobId); }
    catch (error) { if (!(error instanceof ApplicationError && error.status === 404)) throw error; }
  }
  async function discard(id: string, remove: () => Promise<void>, knownJobId?: string | null) {
    const { record } = await takes.read(id);
    const jobId = record?.jobId ?? knownJobId;
    if (jobId) {
      if (!application) throw new ApplicationError('TAKE_UNREADABLE', 'Discard requires analysis storage.');
      // A practice record that links this analysis keeps it: the take was saved.
      const linked = record?.context && (await application.listPracticeRecords()).items.some(saved => saved.session_id === jobId);
      if (!linked) await deleteAnalysis(jobId);
    }
    await remove();
  }
  return {
    async list() {
      return (await takes.list()).map(({ id, record }) => ({
        id, startedAt: record?.startedAt ?? null, label: record?.label ?? null, savable: !!record, deleted: !!record?.deleted,
        durationSeconds: record ? record.sampleCount / record.sampleRate : null,
      }));
    },
    async file(id) { return (await recording(id)).file; },
    save: id => takes.withLock(id, remove => save(id, remove)),
    saveOwned: async writer => { await writer.flush(); return save(writer.id, () => writer.remove()); },
    discard: id => takes.withLock(id, remove => discard(id, remove)),
    discardOwned: (writer, jobId) => discard(writer.id, () => writer.remove(), jobId),
  };
}
