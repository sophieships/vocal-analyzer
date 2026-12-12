import { prepareAudio } from '../application/audio-decode';
import { ApplicationError, validateSettings } from '../application/contracts';
import type { AnalysisReport, AnalysisSettings, Contracts } from '../application/contracts';
import {
  isCurrentEvent,
  parseWorkerEvent,
  parseWorkerRequest,
  WORKER_PROTOCOL_VERSION,
} from '../application/worker-protocol';
import type { WorkerRequest } from '../application/worker-protocol';
import type { AnalysisProvenance } from '../storage/types';

type AnalyzeRequest = Extract<WorkerRequest, { type: 'analyze' }>;
/** What saving the person's words takes: the recording's stored edit and report, and the words. */
export type TranscriptEditInput = Pick<
  Extract<WorkerRequest, { type: 'edit-transcript' }>,
  'previous' | 'result' | 'words'
>;

export interface WorkerPort {
  postMessage(message: unknown, transfer?: Transferable[]): void;
  terminate(): void;
  onmessage: ((event: MessageEvent<unknown>) => void) | null;
  onerror: ((event: ErrorEvent) => void) | null;
  onmessageerror: ((event: MessageEvent<unknown>) => void) | null;
}
export interface RuntimeOptions {
  manifestUrl: string;
  expectedApplicationSha256?: string;
  createWorker?: () => WorkerPort;
  /** Called when the worker rejects the runtime package it was asked to load. */
  onPackageFailure?: () => void;
}
export interface AnalysisTask {
  jobId: string;
  requestId: string;
  generation: number;
  file: File;
  settings: AnalysisSettings;
  preferences: Contracts['Preferences'];
  config: Contracts['AppConfig'];
  speakerEmbedding?: AnalyzeRequest['speakerEmbedding'];
  referenceEmbedding?: AnalyzeRequest['referenceEmbedding'];
  speakerUnavailableReason?: string;
  modelProvenance?: AnalysisProvenance['models'];
  /** A re-analysis with the person's words: the edited transcript the analysis uses instead of Whisper's words. */
  editedTranscript?: Contracts['EditedTranscript'];
  /** The job's input hashes and runtime identity, which the pipeline writes into the report's provenance block. */
  provenance: AnalyzeRequest['provenance'];
}
type PresentationTask = Omit<AnalysisTask, 'file' | 'settings' | 'provenance'> & {
  report: AnalysisReport;
};
type ExercisesTask = Pick<
  AnalysisTask,
  'jobId' | 'requestId' | 'generation' | 'config' | 'preferences'
> & { reports: AnalysisReport[] };
type EditTask = Pick<AnalysisTask, 'jobId' | 'requestId' | 'generation'> & TranscriptEditInput;
type Result = AnalysisReport | Contracts['ExerciseLibrary'] | Contracts['EditedTranscript'];
export interface LiveLease {
  /** Exclusive access ends at release. */
  worker: WorkerPort;
  /**
   * Ends exclusive access. With `reusable`, the holder has returned the worker to idle (a live
   * session closed with `closed`) and the next operation runs on it; otherwise it is terminated.
   */
  release(reusable?: boolean): void;
}
type Progress = (progress: Contracts['JobProgress']) => void;
type Pending = {
  task: AnalysisTask | PresentationTask | ExercisesTask | EditTask;
  progress?: Progress;
  resolve: (result: Result) => void;
  reject: (error: unknown) => void;
  detach: () => void;
};
type LivePending = {
  resolve: (lease: LiveLease) => void;
  reject: (error: unknown) => void;
  detach: () => void;
};
const cancelled = () => new ApplicationError('CANCELLED', 'Analysis canceled.');
/**
 * A worker whose WebAssembly memory has grown past this size after an operation is terminated,
 * and the next operation starts a new one. The memory never shrinks, so an idle worker would keep
 * the peak of its largest analysis.
 */
const HEAP_RECYCLE_BYTES = 384 * 2 ** 20;
/**
 * An operation whose worker sends no event for this long fails, and its worker is terminated, so a
 * hung worker does not hold back queued analyses and live capture. The worker reports progress once
 * per analysis stage. On an iPhone 13 Pro a 180 s take of continuous speech took 253 s to analyze
 * whole, so a continuous 300 s take is estimated at about 420 s whole, and each of its
 * stages takes less; the longest stage of a 120 s take is estimated at about 76 s in headless
 * Chromium, about 190 s for a 300 s take if it grows with duration.
 */
const WORKER_INACTIVITY_MS = 600_000;

/** One acoustic owner. Source Files remain with callers and survive transfers/restarts. */
export class BrowserAnalysisRuntime {
  private queue: Pending[] = [];
  private active?: Pending;
  private worker?: WorkerPort;
  private epoch = 0;
  private closed = false;
  private live: LivePending[] = [];
  private liveActive = false;
  private inactivity?: ReturnType<typeof setTimeout>;

  constructor(private readonly options: RuntimeOptions) {}

  presentReport(
    report: AnalysisReport,
    context: Pick<AnalysisTask, 'config' | 'preferences'>
  ): Promise<AnalysisReport> {
    if (this.closed)
      return Promise.reject(new ApplicationError('WORKER_CLOSED', 'Runtime is closed.'));
    const id = crypto.randomUUID();
    return new Promise((resolve, reject) => {
      this.queue.push({
        task: { ...context, report, jobId: id, requestId: id, generation: 0 },
        resolve: (result) => resolve(result as AnalysisReport),
        reject,
        detach: () => {},
      });
      void this.pump();
    });
  }

  exercises(
    reports: AnalysisReport[],
    context: Pick<AnalysisTask, 'config' | 'preferences'>
  ): Promise<Contracts['ExerciseLibrary']> {
    if (this.closed)
      return Promise.reject(new ApplicationError('WORKER_CLOSED', 'Runtime is closed.'));
    const id = crypto.randomUUID();
    return new Promise((resolve, reject) => {
      this.queue.push({
        task: { ...context, reports, jobId: id, requestId: id, generation: 0 },
        resolve: (result) => resolve(result as Contracts['ExerciseLibrary']),
        reject,
        detach: () => {},
      });
      void this.pump();
    });
  }

  /** Time `input.words`; queued behind analyses, after live capture. */
  editTranscript(input: TranscriptEditInput): Promise<Contracts['EditedTranscript']> {
    if (this.closed)
      return Promise.reject(new ApplicationError('WORKER_CLOSED', 'Runtime is closed.'));
    const id = crypto.randomUUID();
    return new Promise((resolve, reject) => {
      this.queue.push({
        task: { ...input, jobId: id, requestId: id, generation: 0 },
        resolve: (result) => resolve(result as Contracts['EditedTranscript']),
        reject,
        detach: () => {},
      });
      void this.pump();
    });
  }

  analyze(task: AnalysisTask, progress?: Progress, signal?: AbortSignal): Promise<AnalysisReport> {
    if (this.closed)
      return Promise.reject(new ApplicationError('WORKER_CLOSED', 'Runtime is closed.'));
    if (signal?.aborted) return Promise.reject(cancelled());
    validateSettings(task.settings);
    if (
      this.active?.task.jobId === task.jobId ||
      this.queue.some((item) => item.task.jobId === task.jobId)
    ) {
      return Promise.reject(new ApplicationError('JOB_CONFLICT', 'Job is already queued.'));
    }
    return new Promise((resolve, reject) => {
      const abort = () => this.cancel(task.jobId);
      signal?.addEventListener('abort', abort, { once: true });
      this.queue.push({
        task,
        progress,
        resolve: (result) => resolve(result as AnalysisReport),
        reject,
        detach: () => signal?.removeEventListener('abort', abort),
      });
      progress?.({
        phase: 'queued',
        fraction: 0,
        message: 'Queued for analysis',
        filename: task.file.name,
      });
      void this.pump();
    });
  }

  cancel(jobId: string): void {
    const index = this.queue.findIndex((item) => item.task.jobId === jobId);
    if (index !== -1) {
      const [pending] = this.queue.splice(index, 1);
      pending.detach();
      pending.reject(cancelled());
    }
    if (this.active?.task.jobId === jobId) {
      // Termination interrupts non-yielding native Praat calls and frees their WASM heap.
      this.resetWorker();
      this.finish(undefined, cancelled());
    }
  }

  reserveLive(signal?: AbortSignal): Promise<LiveLease> {
    if (this.closed)
      return Promise.reject(new ApplicationError('WORKER_CLOSED', 'Runtime is closed.'));
    if (signal?.aborted) return Promise.reject(cancelled());
    return new Promise((resolve, reject) => {
      const abort = () => {
        const index = this.live.indexOf(pending);
        if (index === -1) return;
        this.live.splice(index, 1);
        pending.detach();
        reject(cancelled());
      };
      const pending = {
        resolve,
        reject,
        detach: () => signal?.removeEventListener('abort', abort),
      };
      this.live.push(pending);
      signal?.addEventListener('abort', abort, { once: true });
      void this.pump();
    });
  }

  dispose(): void {
    this.closed = true;
    this.resetWorker();
    for (const live of this.live.splice(0)) {
      live.detach();
      live.reject(cancelled());
    }
    this.liveActive = false;
    for (const pending of this.queue.splice(0)) {
      pending.detach();
      pending.reject(cancelled());
    }
    this.finish(undefined, cancelled());
  }

  private resetWorker(): void {
    ++this.epoch;
    this.worker?.terminate();
    this.worker = undefined;
  }

  private getWorker(): WorkerPort {
    if (!this.worker) {
      if (!this.options.createWorker && typeof Worker === 'undefined')
        throw new ApplicationError(
          'UNSUPPORTED_BROWSER',
          'This browser cannot start the analyzer.'
        );
      this.worker =
        this.options.createWorker?.() ??
        new Worker(new URL('./acoustic.worker.ts', import.meta.url), { type: 'module' });
    }
    return this.worker;
  }

  /** Clears the last owner's callbacks; a crash while idle drops the worker. */
  private idle(worker: WorkerPort): void {
    worker.onmessage = null;
    worker.onerror = worker.onmessageerror = () => {
      if (this.worker === worker) this.resetWorker();
    };
  }

  private finish(report?: Result, error?: unknown): void {
    const pending = this.active;
    this.active = undefined;
    clearTimeout(this.inactivity);
    if (this.worker) this.idle(this.worker);
    if (pending) {
      pending.detach();
      if (error) pending.reject(error);
      else pending.resolve(report!);
    }
    void this.pump();
  }

  private async pump(): Promise<void> {
    if (this.closed || this.active || this.liveActive) return;
    const live = this.live.shift();
    if (live) {
      live.detach();
      this.liveActive = true;
      try {
        const worker = this.getWorker();
        let released = false;
        live.resolve({
          worker,
          release: (reusable = false) => {
            if (released) return;
            released = true;
            this.liveActive = false;
            // A worker replaced while leased was already terminated.
            if (this.worker === worker) {
              if (reusable) this.idle(worker);
              else this.resetWorker();
            }
            void this.pump();
          },
        });
      } catch (error) {
        this.liveActive = false;
        live.reject(error);
        void this.pump();
      }
      return;
    }
    const pending = this.queue.shift();
    if (!pending) return;
    this.active = pending;
    const epoch = this.epoch;
    const current = () => this.active === pending && this.epoch === epoch && !this.closed;
    const restartLimit = () => {
      clearTimeout(this.inactivity);
      this.inactivity = setTimeout(() => {
        if (!current()) return;
        this.resetWorker();
        this.finish(
          undefined,
          new ApplicationError('WORKER_TIMEOUT', 'The analyzer stopped responding.')
        );
      }, WORKER_INACTIVITY_MS);
    };
    restartLimit();
    try {
      const worker = this.getWorker();
      worker.onmessage = ({ data }) => {
        if (!current()) return;
        restartLimit();
        try {
          const event = parseWorkerEvent(data);
          if (!isCurrentEvent(event, pending.task)) return;
          if (event.type === 'progress') pending.progress?.(event.progress);
          else if (
            event.type === 'result' ||
            event.type === 'exercises-result' ||
            event.type === 'edit-transcript-result'
          ) {
            const expected =
              'reports' in pending.task
                ? 'exercises-result'
                : 'words' in pending.task
                  ? 'edit-transcript-result'
                  : 'result';
            if (event.type !== expected)
              throw new ApplicationError(
                'CONTRACT_INVALID',
                'Worker result does not match the requested operation.'
              );
            if (event.heapBytes > HEAP_RECYCLE_BYTES) this.resetWorker();
            this.finish(event.result);
          } else if (event.type === 'cancelled') this.finish(undefined, cancelled());
          else if (event.type === 'error') {
            if (event.error.code === 'PACKAGE_FAILURE') this.options.onPackageFailure?.();
            this.resetWorker();
            this.finish(
              undefined,
              new ApplicationError(
                event.error.code,
                event.error.message,
                event.error.code === 'validation_failed' ? 422 : undefined
              )
            );
          }
        } catch (error) {
          this.resetWorker();
          this.finish(undefined, error);
        }
      };
      worker.onerror = (event) => {
        if (!current()) return;
        this.resetWorker();
        this.finish(
          undefined,
          new ApplicationError('ENGINE_ERROR', event.message || 'The analyzer crashed.')
        );
      };
      worker.onmessageerror = () => {
        if (!current()) return;
        this.resetWorker();
        this.finish(
          undefined,
          new ApplicationError('CONTRACT_INVALID', 'Worker response could not be decoded.')
        );
      };
      const audio = 'file' in pending.task ? await prepareAudio(pending.task.file) : undefined;
      if (!current()) return;
      const { jobId, requestId, generation } = pending.task;
      const identity = { version: WORKER_PROTOCOL_VERSION, jobId, requestId, generation } as const;
      const request: WorkerRequest =
        'file' in pending.task
          ? {
              ...identity,
              config: pending.task.config,
              preferences: pending.task.preferences,
              type: 'analyze',
              settings: pending.task.settings,
              filename: pending.task.file.name,
              provenance: pending.task.provenance,
              audio: {
                id: jobId,
                kind: 'audio',
                byteLength: audio instanceof Blob ? audio.size : audio!.samples.byteLength,
                mediaType: pending.task.file.type,
              },
              ...(pending.task.speakerEmbedding
                ? { speakerEmbedding: pending.task.speakerEmbedding }
                : {}),
              ...(pending.task.referenceEmbedding
                ? { referenceEmbedding: pending.task.referenceEmbedding }
                : {}),
              ...(pending.task.speakerUnavailableReason
                ? { speakerUnavailableReason: pending.task.speakerUnavailableReason }
                : {}),
              ...(pending.task.editedTranscript
                ? { editedTranscript: pending.task.editedTranscript }
                : {}),
            }
          : 'report' in pending.task
            ? {
                ...identity,
                config: pending.task.config,
                preferences: pending.task.preferences,
                type: 'present',
                report: pending.task.report,
              }
            : 'words' in pending.task
              ? {
                  ...identity,
                  type: 'edit-transcript',
                  previous: pending.task.previous,
                  result: pending.task.result,
                  words: pending.task.words,
                }
              : {
                  ...identity,
                  config: pending.task.config,
                  preferences: pending.task.preferences,
                  type: 'exercises',
                  reports: pending.task.reports,
                };
      worker.postMessage(
        {
          request: parseWorkerRequest(request),
          audio,
          ...('words' in pending.task
            ? {}
            : {
                manifestUrl: this.options.manifestUrl,
                expectedApplicationSha256: this.options.expectedApplicationSha256,
              }),
        },
        audio && !(audio instanceof Blob) ? [audio.samples.buffer] : []
      );
    } catch (error) {
      if (!current()) return;
      this.resetWorker();
      this.finish(undefined, error);
    }
  }
}
