import type { AnalysisResult } from '../application/analysis-report-payload';
import { prepareAudio } from '../application/audio-decode';
import { ApplicationError, validateSettings } from '../application/contracts';
import type { AnalysisSettings, Contracts } from '../application/contracts';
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
  createWorker?: () => WorkerPort;
  /** Called when the worker rejects the runtime package it was asked to load. */
  onPackageFailure?: () => void;
}
export const captured = new WeakMap<
  File,
  { samples: Float32Array<ArrayBuffer>; sampleRate: number }
>();
export interface AnalysisTask {
  pcm?: ReturnType<typeof captured.get>;
  checkpoint?: Blob;
  persist?: (blob: Blob) => Promise<boolean>;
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
  previousReading?: Contracts['AnalysisReport']['reading_vowels'];
  /** The job's input hashes and runtime identity, which the pipeline writes into the report's provenance block. */
  provenance: AnalyzeRequest['provenance'];
}
type EditTask = Pick<AnalysisTask, 'jobId' | 'requestId' | 'generation'> & TranscriptEditInput;
type Result = AnalysisResult | Contracts['EditedTranscript'];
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
  task: AnalysisTask | EditTask;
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
 * The reported peak belongs to a disposable batch instance. Retire the worker after
 * a large allocation to prompt reclamation once the separate live core is free.
 */
const HEAP_RECYCLE_BYTES = 384 * 2 ** 20;
/**
 * An operation whose worker sends no event for this long fails, and its worker is terminated, so a
 * hung worker does not hold back queued analyses and live capture. The worker reports progress once
 * per analysis stage and per candidate ceiling.
 */
const WORKER_INACTIVITY_MS = 600_000;

/** One acoustic owner. Source Files remain with callers and survive transfers/restarts. */
export class BrowserAnalysisRuntime {
  private queue: Pending[] = [];
  private active?: Pending;
  private worker?: {
    port: WorkerPort;
    lifetime: AbortController;
    policy: 'reuse' | 'retire';
  };
  private vowelSnapshot?: AbortSignal;
  private epoch = 0;
  private closed = false;
  private live: LivePending[] = [];
  private liveActive = false;
  private inactivity?: ReturnType<typeof setTimeout>;

  constructor(private readonly options: RuntimeOptions = {}) {}

  private prepared?: { id: string; result: Promise<AnalysisResult> };
  prepare(task: AnalysisTask) {
    // Discard terminates a running preparation. With a vowel baseline on the same
    // worker, wait for Save so Discard can leave the calibration in place.
    if (this.vowelSnapshot) return;
    const result = this.analyze(task);
    // A discarded take may never get a subscriber.
    void result.catch(() => {
      if (this.prepared?.result === result) this.prepared = undefined;
    });
    this.prepared = { id: task.jobId, result };
  }

  /** Time `input.words` after pending analyses and live capture. */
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

  analyze(task: AnalysisTask, progress?: Progress, signal?: AbortSignal): Promise<AnalysisResult> {
    if (this.closed)
      return Promise.reject(new ApplicationError('WORKER_CLOSED', 'Runtime is closed.'));
    if (signal?.aborted) return Promise.reject(cancelled());
    validateSettings(task.settings);
    const pending =
      this.active?.task.jobId === task.jobId
        ? this.active
        : this.queue.find((item) => item.task.jobId === task.jobId);
    const abort = () => this.cancel(task.jobId);
    const detach = () => signal?.removeEventListener('abort', abort);
    if (this.prepared?.id === task.jobId) {
      if (pending) {
        signal?.addEventListener('abort', abort, { once: true });
        Object.assign(pending, { progress, detach });
      }
      const { result } = this.prepared;
      this.prepared = undefined;
      return result;
    }
    if (pending) {
      return Promise.reject(new ApplicationError('JOB_CONFLICT', 'Job is already queued.'));
    }
    return new Promise((resolve, reject) => {
      signal?.addEventListener('abort', abort, { once: true });
      this.queue.push({
        task,
        progress,
        resolve: (result) => resolve(result as AnalysisResult),
        reject,
        detach,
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
    if (this.prepared?.id === jobId) this.prepared = undefined;
    const index = this.queue.findIndex((item) => item.task.jobId === jobId);
    if (index !== -1) {
      const [pending] = this.queue.splice(index, 1);
      pending.detach();
      pending.reject(cancelled());
    }
    if (this.active?.task.jobId === jobId) {
      // Termination interrupts synchronous WebAssembly calls and frees their WASM heap.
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
    const current = this.worker;
    current?.port.terminate();
    this.worker = undefined;
    this.vowelSnapshot = undefined;
    current?.lifetime.abort();
  }

  /** A calibration spans live leases. Its own port keeps replies out of the current job. */
  openVowelSnapshot(signal: AbortSignal, lost: () => void): MessagePort {
    if (this.closed) throw new ApplicationError('WORKER_CLOSED', 'Runtime is closed.');
    if (signal.aborted) throw cancelled();
    const worker = this.getWorker();
    // In installed mode the WebSocket owns capture. Calibration alone needs this worker.
    const standalone = !this.liveActive && !this.active;
    const { port1, port2 } = new MessageChannel();
    worker.port.postMessage({ kind: 'vowel-snapshot', port: port2 }, [port2]);
    worker.lifetime.signal.addEventListener('abort', lost, { signal });
    this.vowelSnapshot = signal;
    if (standalone) this.idle();
    signal.addEventListener(
      'abort',
      () => {
        if (this.vowelSnapshot !== signal) return;
        this.vowelSnapshot = undefined;
        if (standalone) worker.policy = 'retire';
        this.idle();
      },
      { signal: worker.lifetime.signal, once: true }
    );
    return port1;
  }

  private getWorker() {
    if (!this.worker) {
      if (!this.options.createWorker && typeof Worker === 'undefined')
        throw new ApplicationError(
          'UNSUPPORTED_BROWSER',
          'This browser cannot start the analyzer.'
        );
      const port =
        this.options.createWorker?.() ??
        new Worker(new URL('./acoustic.worker.ts', import.meta.url), { type: 'module' });
      this.worker = { port, lifetime: new AbortController(), policy: 'reuse' };
    }
    return this.worker;
  }

  /** Clears the last owner's callbacks; a crash while idle drops the worker. */
  private idle(): void {
    const worker = this.worker;
    if (!worker || this.active || this.liveActive) return;
    if (worker.policy === 'retire' && !this.vowelSnapshot) return this.resetWorker();
    worker.port.onmessage = null;
    worker.port.onerror = worker.port.onmessageerror = () => {
      if (this.worker === worker) this.resetWorker();
    };
  }

  private finish(report?: Result, error?: unknown): void {
    const pending = this.active;
    this.active = undefined;
    clearTimeout(this.inactivity);
    this.idle();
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
          worker: worker.port,
          release: (reusable = false) => {
            if (released) return;
            released = true;
            this.liveActive = false;
            // A worker replaced while leased was already terminated.
            if (this.worker === worker) {
              if (reusable) this.idle();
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
      const owner = this.getWorker();
      const worker = owner.port;
      worker.onmessage = ({ data, ports }) => {
        if (!current()) return;
        restartLimit();
        try {
          const persist = 'file' in pending.task && pending.task.persist;
          if (data instanceof Blob && ports?.length && persist) {
            const port = ports[0];
            void persist(data).then(
              () => port.postMessage(true),
              () => port.postMessage(false)
            );
            return;
          }
          const event = parseWorkerEvent(data);
          if (!isCurrentEvent(event, pending.task)) return;
          if (event.type === 'progress') pending.progress?.(event.progress);
          else if (event.type === 'result' || event.type === 'edit-transcript-result') {
            const expected = 'words' in pending.task ? 'edit-transcript-result' : 'result';
            if (event.type !== expected)
              throw new ApplicationError(
                'CONTRACT_INVALID',
                'Worker result does not match the requested operation.'
              );
            if (event.heapBytes > HEAP_RECYCLE_BYTES) owner.policy = 'retire';
            this.finish(
              event.type === 'result' && event.reportBlob
                ? { index: event.result, blob: event.reportBlob }
                : event.result
            );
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
      const audio =
        'file' in pending.task
          ? (pending.task.pcm ?? (await prepareAudio(pending.task.file)))
          : undefined;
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
          : {
              ...identity,
              type: 'edit-transcript',
              previous: pending.task.previous,
              result: pending.task.result,
              words: pending.task.words,
            };
      worker.postMessage(
        {
          request: parseWorkerRequest(request),
          audio,
          ...('words' in pending.task
            ? {}
            : {
                checkpoint: pending.task.checkpoint,
                persist: !!pending.task.persist,
                previousReading: pending.task.previousReading,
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
