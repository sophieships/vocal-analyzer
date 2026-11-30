import { application } from './application/bootstrap';
import { ApplicationError } from './application/contracts';
import { startAnalysisWithinCap } from './application/audio-length';
import { lengthCapAsk } from './length-cap-notice';
import { isUploadableAudio } from './application/upload-formats';
import { errorMessage } from './shared/dom-helpers';
import { canTryAgain, type FailedJob } from './job-rows';
import { displayName } from './recordings-format';

/*
 * The analyses this page started: one job per uploaded file, followed to its end.
 * The Recordings library draws a row per entry (Queued, Analyzing, Couldn't
 * finish), whichever page the upload started on. A
 * batch (two or more files chosen together) also gets one summary when its last
 * file finishes. The batch lives only in this page: the server keeps no batch
 * record.
 */

export interface UploadEntry {
  /** The file's name, or the display name of a job the page adopted. */
  filename: string;
  /** Queued until the analyzer reports progress on it. */
  status: 'queued' | 'analyzing' | 'error';
  /** The analyzer's words for what it is doing, e.g. "Measuring resonance". */
  progress?: string;
  /** The analyzer's progress, 0–1. */
  fraction?: number;
  /** The analyzer's phase ("transcribing"), once it reports one. */
  phase?: string;
  /** A job another surface created (a Practice take's analysis) that the page follows. */
  adopted?: true;
  /** A job Studio's notice follows (one file's upload, a retry, a re-analysis); the list draws no row for it. */
  rowless?: true;
  /** True while the page asks the job's status after its event stream was lost. */
  checking?: true;
  /** Set once the page has followed the job again after a lost stream; a second loss fails the row. */
  reconnected?: true;
  message?: string;
  code?: string;
  /** False while the file is still being uploaded and the entry is keyed by a temporary id. */
  hasJob: boolean;
}

export type QueueEvent =
  | { type: 'changed' }
  | { type: 'progress'; id: string }
  | { type: 'done'; id: string }
  /** `name` is the recording's display name (recordings-format.ts). */
  | { type: 'failed'; id: string; name: string }
  | { type: 'retried'; id: string };

interface BatchFile {
  jobId: string | null;
  filename: string;
  outcome: 'running' | 'done' | 'failed';
  code?: string;
}

export interface BatchSummary {
  id: number;
  total: number;
  analyzed: number;
  failed: number;
  /** The batch's failed files that Try again can run again: each has a job whose failure a second run can get past. */
  retryable: FailedJob[];
  /** Job ids of the failed files, in the order they were chosen. */
  failedIds: string[];
}

/** "37 of 40 analyzed. 3 couldn't finish." */
export function batchSummaryText(
  summary: Pick<BatchSummary, 'total' | 'analyzed' | 'failed'>
): string {
  const head = `${summary.analyzed} of ${summary.total} analyzed.`;
  return summary.failed ? `${head} ${summary.failed} couldn't finish.` : head;
}

const jobs = new Map<string, UploadEntry>();
const listeners = new Set<(event: QueueEvent) => void>();
const subscriptions = new Map<string, { close(): void }>();
let batches = 0;
// Numbers each chosen file's temporary id, so two files with the same name and size stay apart.
let uploads = 0;
let batch: { id: number; files: Map<string, BatchFile> } | null = null;
let finishedBatch: BatchSummary | null = null;

function emit(event: QueueEvent) {
  for (const listener of [...listeners]) listener(event);
}

// A recording over the length cap asks at the top of the page, outside any list that re-renders.
const askAboutLength = lengthCapAsk((node) => {
  node.classList.add('va-app-notice');
  document.querySelector('body > header')!.after(node);
});

function settleBatch(key: string, outcome: 'done' | 'failed', jobId: string | null, code?: string) {
  const entry = batch?.files.get(key);
  if (!entry) return;
  entry.outcome = outcome;
  if (jobId) entry.jobId = jobId;
  if (code) entry.code = code;
  finishBatchWhenSettled();
}

// Once no file of the batch is still uploading or analyzing, its summary replaces it.
function finishBatchWhenSettled() {
  if (!batch) return;
  const files = [...batch.files.values()];
  if (files.some((file) => file.outcome === 'running')) return;
  const failedFiles = files.filter((file) => file.outcome === 'failed');
  finishedBatch = {
    id: batch.id,
    total: files.length,
    analyzed: files.length - failedFiles.length,
    failed: failedFiles.length,
    failedIds: failedFiles.flatMap((file) => (file.jobId ? [file.jobId] : [])),
    retryable: failedFiles.flatMap((file) =>
      file.jobId && canTryAgain({ code: file.code })
        ? [{ id: file.jobId, filename: file.filename, code: file.code }]
        : []
    ),
  };
  batch = null;
}

// A batch key is the temporary upload id until the server answers with a job id.
function rekeyBatch(tempId: string, jobId: string) {
  const entry = batch?.files.get(tempId);
  if (!batch || !entry) return;
  batch.files.delete(tempId);
  entry.jobId = jobId;
  batch.files.set(jobId, entry);
}

// A file the person chose not to analyze (declined the length question) leaves the batch.
function dropFromBatch(key: string) {
  if (!batch?.files.delete(key)) return;
  if (!batch.files.size) {
    batch = null;
    return;
  }
  finishBatchWhenSettled();
}

// Files chosen while a batch runs join it, so its one notice and its summary count them too.
function startBatch(keys: Array<{ key: string; filename: string; jobId: string | null }>) {
  const files = keys.map(
    ({ key, filename, jobId }) => [key, { jobId, filename, outcome: 'running' as const }] as const
  );
  if (batch) {
    for (const [key, file] of files) batch.files.set(key, file);
    return;
  }
  if (keys.length < 2) return;
  finishedBatch = null;
  batch = { id: ++batches, files: new Map(files) };
}

// Jobs another surface created that this page follows (adopt); Try again keeps them adopted.
const adoptedIds = new Set<string>();
// Ceiling for the status check after a lost stream, so a hung request cannot keep a row checking.
const PROBE_TIMEOUT_MS = 10000;
const LOST = { code: 'CONNECTION_LOST', message: '' };

function finish(jobId: string) {
  jobs.delete(jobId);
  settleBatch(jobId, 'done', jobId);
  emit({ type: 'done', id: jobId });
}

function fail(jobId: string, filename: string, error: { code: string; message?: string }) {
  const entry = jobs.get(jobId) || { filename, status: 'error', hasJob: true };
  entry.status = 'error';
  entry.code = error.code;
  entry.message =
    error.code === 'CONNECTION_LOST'
      ? 'Lost connection to the analyzer. Reload the page to see the result.'
      : error.message || 'Analysis failed';
  jobs.set(jobId, entry);
  settleBatch(jobId, 'failed', jobId, error.code);
  emit({ type: 'failed', id: jobId, name: displayName({ filename: entry.filename }) });
}

// The event stream ran out of reconnects while the analyzer may still be working: ask for the
// job's status once. Done and failed end the row as their events would; a job still running is
// followed again, once; a status that cannot be read fails the row as a lost connection.
function checkLostJob(jobId: string, filename: string) {
  const entry = jobs.get(jobId);
  if (!entry) {
    fail(jobId, filename, LOST);
    return;
  }
  entry.checking = true;
  emit({ type: 'progress', id: jobId });
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<never>((_resolve, reject) => {
    timer = setTimeout(() => reject(new Error('The job status check timed out')), PROBE_TIMEOUT_MS);
  });
  // A retry or a dismissal while the check runs replaced the entry; its answer is stale.
  const stale = () => jobs.get(jobId) !== entry;
  Promise.race([application.getJob(jobId), timeout])
    .then(
      (job) => {
        if (stale()) return;
        delete entry.checking;
        if (job.status === 'done') finish(jobId);
        else if (job.status === 'error')
          fail(jobId, filename, job.error ?? { code: 'ANALYSIS_FAILED' });
        else if (!entry.reconnected) {
          entry.reconnected = true;
          // The status names the step until the stream reports progress again.
          entry.phase = job.phase || job.status;
          if (job.status !== 'queued') entry.status = 'analyzing';
          watch(jobId, filename);
          emit({ type: 'progress', id: jobId });
        } else fail(jobId, filename, LOST);
      },
      (error: unknown) => {
        if (stale()) return;
        delete entry.checking;
        if (error instanceof ApplicationError && error.status === 404) {
          fail(jobId, filename, {
            code: 'JOB_GONE',
            message: 'The analysis is no longer available.',
          });
        } else {
          console.warn('The job status check after a lost stream failed', error);
          fail(jobId, filename, LOST);
        }
      }
    )
    .finally(() => clearTimeout(timer));
}

function watch(jobId: string, filename: string) {
  subscriptions.get(jobId)?.close();
  // Closed on done or error, so no later event can bring back a row that has left.
  const subscription = application.watchJob(jobId, (event) => {
    if (event.type === 'progress') {
      const entry = jobs.get(jobId);
      if (!entry) return;
      entry.status = 'analyzing';
      if (event.progress.message) entry.progress = event.progress.message;
      entry.fraction = event.progress.fraction;
      entry.phase = event.progress.phase;
      emit({ type: 'progress', id: jobId });
      return;
    }
    if (event.type === 'reconnecting') return;
    subscription.close();
    subscriptions.delete(jobId);
    if (event.type === 'done') finish(jobId);
    else if (event.type === 'error' && event.error.code === 'CONNECTION_LOST')
      checkLostJob(jobId, filename);
    else if (event.type === 'error') fail(jobId, filename, event.error);
  });
  subscriptions.set(jobId, subscription);
}

function start(list: File[], ids: string[]) {
  list.forEach((file, i) => {
    const tempId = ids[i];
    jobs.set(tempId, { filename: file.name, status: 'queued', hasJob: false });
    emit({ type: 'changed' });
    startAnalysisWithinCap(application, file, {}, askAboutLength)
      .then((data) => {
        jobs.delete(tempId);
        if (!data) {
          dropFromBatch(tempId);
          emit({ type: 'changed' });
          return;
        }
        rekeyBatch(tempId, data.job_id);
        jobs.set(data.job_id, { filename: file.name, status: 'queued', hasJob: true });
        emit({ type: 'changed' });
        watch(data.job_id, file.name);
      })
      .catch((error) => {
        const entry = jobs.get(tempId) || { filename: file.name, status: 'error', hasJob: false };
        entry.status = 'error';
        entry.message = errorMessage(error);
        jobs.set(tempId, entry);
        settleBatch(tempId, 'failed', null);
        emit({ type: 'failed', id: tempId, name: displayName({ filename: file.name }) });
      });
  });
}

const retrying = new Set<string>();

/**
 * Runs a failed analysis again (`POST /jobs/{id}/analyze`), the one retry path of
 * Recordings. `agree` asks for the analysis runtime first. Resolves 'busy'
 * while the same job's retry is still in flight, 'declined' when the person said
 * no, 'queued' when the job is waiting for the analyzer (or already running) and
 * 'done' when it had already finished. A refusal rejects.
 */
export async function retryFailedJob(
  jobId: string,
  agree: () => Promise<boolean>,
  onStart?: () => void
) {
  if (retrying.has(jobId)) return 'busy' as const;
  retrying.add(jobId);
  try {
    if (!(await agree())) return 'declined' as const;
    onStart?.();
    try {
      await application.submitHeldJob(jobId);
      return 'queued' as const;
    } catch (error) {
      const status = error instanceof ApplicationError ? String(error.details?.status) : '';
      if (status === 'done') return 'done' as const;
      if (['queued', 'analyzing', 'transcribing'].includes(status)) return 'queued' as const;
      throw error;
    }
  } finally {
    retrying.delete(jobId);
  }
}

export const uploadQueue = {
  /** Entries keyed by job id, or by a temporary id while the file uploads. */
  jobs,

  subscribe(listener: (event: QueueEvent) => void) {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  },

  /**
   * Starts one analysis per uploadable file once `agree` (the analysis runtime
   * question) says yes. Two or more files form a batch; files chosen while one runs join it.
   */
  upload(files: FileList | File[], agree: () => Promise<boolean>) {
    const list = Array.from(files).filter(isUploadableAudio);
    if (!list.length) return Promise.resolve();
    const ids = list.map(() => 'pending-' + ++uploads);
    return agree().then(
      (agreed) => {
        if (!agreed) return;
        startBatch(list.map((file, i) => ({ key: ids[i], filename: file.name, jobId: null })));
        start(list, ids);
      },
      (error) => {
        list.forEach((file, i) => {
          jobs.set(ids[i], {
            filename: file.name,
            status: 'error',
            hasJob: false,
            message: 'The analyzer could not be checked: ' + errorMessage(error),
          });
        });
        emit({ type: 'changed' });
      }
    );
  },

  /**
   * Follows a job another surface already created (a Practice take's analysis) as one of the
   * page's own, named `name` until its recording is listed. A job the page already follows keeps
   * its one event stream. `row: false` is a job Studio's notice follows: it gets no row of its
   * own and is no Practice take.
   */
  adopt(jobId: string, name: string, { row = true } = {}) {
    if (row) adoptedIds.add(jobId);
    // A failed entry is followed again (Try again); a running one keeps its stream.
    if (jobs.has(jobId) && jobs.get(jobId)!.status !== 'error') return;
    jobs.set(jobId, {
      filename: name,
      status: 'queued',
      hasJob: true,
      ...(row ? { adopted: true as const } : { rowless: true as const }),
    });
    try {
      watch(jobId, name);
    } finally {
      if (!subscriptions.has(jobId)) jobs.delete(jobId);
      emit({ type: 'changed' });
    }
  },

  /** True for a job the page adopted (a Practice take), whether or not it still has an entry. */
  isAdopted(jobId: string) {
    return adoptedIds.has(jobId);
  },

  /** Removes a failed upload that never reached the server; nothing else lists it. */
  dismiss(id: string) {
    if (!jobs.delete(id)) return;
    emit({ type: 'changed' });
  },

  /**
   * Drops failed entries the server now lists itself (`errored` of the session
   * list), so each failure shows as one row. Returns true when an entry left.
   */
  adoptServerFailures(ids: string[]) {
    let changed = false;
    for (const id of ids) {
      const entry = jobs.get(id);
      if (entry && entry.status === 'error') {
        jobs.delete(id);
        changed = true;
      }
    }
    return changed;
  },

  /**
   * Try again for failed jobs this page then follows like a new upload. Two or
   * more jobs form a new batch; while one runs, they join it. Resolves the jobs that were queued; a refused
   * retry rejects with that job's error after the others have been sent.
   */
  async tryAgain(failed: FailedJob[], agree: () => Promise<boolean>) {
    let agreed: Promise<boolean> | null = null;
    const askOnce = () => (agreed ??= agree());
    const queued: string[] = [];
    let refusal: unknown = null;
    const outcomes = await Promise.all(
      failed.map((job) =>
        retryFailedJob(job.id, askOnce).catch((error) => {
          refusal ??= error;
          return 'refused' as const;
        })
      )
    );
    const requeued = failed.filter((_, i) => outcomes[i] === 'queued');
    startBatch(
      requeued.map((job) => ({ key: job.id, filename: job.filename || job.id, jobId: job.id }))
    );
    for (const job of requeued) {
      const filename = job.filename || job.label || job.id;
      jobs.set(job.id, {
        filename,
        status: 'queued',
        hasJob: true,
        ...(adoptedIds.has(job.id) ? { adopted: true as const } : {}),
      });
      queued.push(job.id);
      emit({ type: 'retried', id: job.id });
      watch(job.id, filename);
    }
    failed.forEach((job, i) => {
      if (outcomes[i] === 'done') emit({ type: 'done', id: job.id });
    });
    if (Boolean(refusal)) throw refusal;
    return queued;
  },

  /** The summary of the last batch to finish, until it is dismissed or another batch starts. */
  finishedBatch(): BatchSummary | null {
    return finishedBatch;
  },

  /** True while a batch has files still uploading or analyzing. */
  batchRunning(): boolean {
    return batch !== null;
  },

  /** True when the job belongs to the running batch or the finished one, whose summary reports it. */
  inBatch(jobId: string): boolean {
    if (
      batch &&
      (batch.files.has(jobId) || [...batch.files.values()].some((file) => file.jobId === jobId))
    )
      return true;
    return !!finishedBatch && finishedBatch.failedIds.includes(jobId);
  },

  dismissBatch() {
    if (!finishedBatch) return;
    finishedBatch = null;
    emit({ type: 'changed' });
  },
};
