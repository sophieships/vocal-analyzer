import {application} from './application/bootstrap';
import {ApplicationError} from './application/contracts';
import {startAnalysisWithinCap} from './application/audio-length';
import {lengthCapAsk} from './length-cap-notice';
import {isUploadableAudio} from './application/upload-formats';
import {errorMessage} from './shared/dom-helpers';
import {canTryAgain, type FailedJob} from './job-rows';
import {displayName} from './recordings-format';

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
  message?: string;
  code?: string;
  /** False while the file is still being uploaded and the entry is keyed by a temporary id. */
  hasJob: boolean;
}

export type QueueEvent =
  | {type: 'changed'}
  | {type: 'progress'; id: string}
  | {type: 'done'; id: string}
  /** `name` is the recording's display name (recordings-format.ts). */
  | {type: 'failed'; id: string; name: string}
  | {type: 'retried'; id: string};

interface BatchFile {jobId: string | null; filename: string; outcome: 'running' | 'done' | 'failed'; code?: string}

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
export function batchSummaryText(summary: Pick<BatchSummary, 'total' | 'analyzed' | 'failed'>): string {
  const head = `${summary.analyzed} of ${summary.total} analyzed.`;
  return summary.failed ? `${head} ${summary.failed} couldn't finish.` : head;
}

const jobs = new Map<string, UploadEntry>();
const listeners = new Set<(event: QueueEvent) => void>();
const subscriptions = new Map<string, {close(): void}>();
let batches = 0;
let batch: {id: number; files: Map<string, BatchFile>} | null = null;
let finishedBatch: BatchSummary | null = null;

function emit(event: QueueEvent) {
  for (const listener of [...listeners]) listener(event);
}

// A recording over the length cap asks at the top of the page, outside any list that re-renders.
const askAboutLength = lengthCapAsk(node => {
  node.classList.add('va-app-notice');
  document.querySelector('body > header')!.after(node);
});

function uploadId(file: File) { return 'pending-' + file.name + '-' + file.size; }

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
  if (files.some(file => file.outcome === 'running')) return;
  const failedFiles = files.filter(file => file.outcome === 'failed');
  finishedBatch = {
    id: batch.id,
    total: files.length,
    analyzed: files.length - failedFiles.length,
    failed: failedFiles.length,
    failedIds: failedFiles.flatMap(file => file.jobId ? [file.jobId] : []),
    retryable: failedFiles.flatMap(file => file.jobId && canTryAgain({code: file.code})
      ? [{id: file.jobId, filename: file.filename, code: file.code}] : []),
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
  if (!batch.files.size) { batch = null; return; }
  finishBatchWhenSettled();
}

function startBatch(keys: Array<{key: string; filename: string; jobId: string | null}>) {
  if (keys.length < 2) return;
  finishedBatch = null;
  batch = {id: ++batches, files: new Map(keys.map(({key, filename, jobId}) => [key, {jobId, filename, outcome: 'running' as const}]))};
}

function watch(jobId: string, filename: string) {
  subscriptions.get(jobId)?.close();
  // Closed on done or error, so no later event can bring back a row that has left.
  const subscription = application.watchJob(jobId, event => {
    if (event.type === 'progress') {
      const entry = jobs.get(jobId);
      if (!entry) return;
      entry.status = 'analyzing';
      if (event.progress.message) entry.progress = event.progress.message;
      entry.fraction = event.progress.fraction;
      entry.phase = event.progress.phase;
      emit({type: 'progress', id: jobId});
    } else if (event.type === 'done') {
      subscription.close();
      subscriptions.delete(jobId);
      jobs.delete(jobId);
      settleBatch(jobId, 'done', jobId);
      emit({type: 'done', id: jobId});
    } else if (event.type === 'error') {
      subscription.close();
      subscriptions.delete(jobId);
      const entry = jobs.get(jobId) || {filename, status: 'error', hasJob: true};
      entry.status = 'error';
      entry.code = event.error.code;
      entry.message = event.error.code === 'CONNECTION_LOST'
        ? 'Lost connection to the analyzer — reload to retry.'
        : event.error.message || 'Analysis failed';
      jobs.set(jobId, entry);
      settleBatch(jobId, 'failed', jobId, event.error.code);
      emit({type: 'failed', id: jobId, name: displayName({filename: entry.filename})});
    }
  });
  subscriptions.set(jobId, subscription);
}

function start(list: File[]) {
  for (const file of list) {
    const tempId = uploadId(file);
    jobs.set(tempId, {filename: file.name, status: 'queued', hasJob: false});
    emit({type: 'changed'});
    startAnalysisWithinCap(application, file, {}, askAboutLength).then(data => {
      jobs.delete(tempId);
      if (!data) {
        dropFromBatch(tempId);
        emit({type: 'changed'});
        return;
      }
      rekeyBatch(tempId, data.job_id);
      jobs.set(data.job_id, {filename: file.name, status: 'queued', hasJob: true});
      emit({type: 'changed'});
      watch(data.job_id, file.name);
    }).catch(error => {
      const entry = jobs.get(tempId) || {filename: file.name, status: 'error', hasJob: false};
      entry.status = 'error';
      entry.message = errorMessage(error);
      jobs.set(tempId, entry);
      settleBatch(tempId, 'failed', null);
      emit({type: 'failed', id: tempId, name: displayName({filename: file.name})});
    });
  }
}

const retrying = new Set<string>();

/**
 * Runs a failed analysis again (`POST /jobs/{id}/analyze`), the one retry path of
 * Recordings. `agree` asks for the analysis runtime first. Resolves 'busy'
 * while the same job's retry is still in flight, 'declined' when the person said
 * no, 'queued' when the job is waiting for the analyzer (or already running) and
 * 'done' when it had already finished. A refusal rejects.
 */
export async function retryFailedJob(jobId: string, agree: () => Promise<boolean>, onStart?: () => void) {
  if (retrying.has(jobId)) return 'busy' as const;
  retrying.add(jobId);
  try {
    if (!await agree()) return 'declined' as const;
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
    return () => { listeners.delete(listener); };
  },

  /**
   * Starts one analysis per uploadable file once `agree` (the analysis runtime
   * question) says yes. Two or more files form a batch.
   */
  upload(files: FileList | File[], agree: () => Promise<boolean>) {
    const list = Array.from(files).filter(isUploadableAudio);
    if (!list.length) return Promise.resolve();
    return agree().then(agreed => {
      if (!agreed) return;
      startBatch(list.map(file => ({key: uploadId(file), filename: file.name, jobId: null})));
      start(list);
    }, error => {
      for (const file of list) {
        jobs.set(uploadId(file), {filename: file.name, status: 'error', hasJob: false,
          message: 'The analysis runtime could not be checked: ' + errorMessage(error)});
      }
      emit({type: 'changed'});
    });
  },

  /**
   * Follows a job another surface already created (a Practice take's analysis) as one of the
   * page's own, named `name` until its recording is listed. A job the page already follows keeps
   * its one event stream.
   */
  adopt(jobId: string, name: string) {
    if (jobs.has(jobId)) return;
    jobs.set(jobId, {filename: name, status: 'queued', hasJob: true, adopted: true});
    try {
      watch(jobId, name);
    } finally {
      if (!subscriptions.has(jobId)) jobs.delete(jobId);
      emit({type: 'changed'});
    }
  },

  /** Removes a failed upload that never reached the server; nothing else lists it. */
  dismiss(id: string) {
    if (!jobs.delete(id)) return;
    emit({type: 'changed'});
  },

  /**
   * Drops failed entries the server now lists itself (`errored` of the session
   * list), so each failure shows as one row. Returns true when an entry left.
   */
  adoptServerFailures(ids: string[]) {
    let changed = false;
    for (const id of ids) {
      const entry = jobs.get(id);
      if (entry && entry.status === 'error') { jobs.delete(id); changed = true; }
    }
    return changed;
  },

  /**
   * Try again for failed jobs this page then follows like a new upload. Two or
   * more jobs form a new batch. Resolves the jobs that were queued; a refused
   * retry rejects with that job's error after the others have been sent.
   */
  async tryAgain(failed: FailedJob[], agree: () => Promise<boolean>) {
    let agreed: Promise<boolean> | null = null;
    const askOnce = () => (agreed ??= agree());
    const queued: string[] = [];
    let refusal: unknown = null;
    const outcomes = await Promise.all(failed.map(job => retryFailedJob(job.id, askOnce).catch(error => {
      refusal ??= error;
      return 'refused' as const;
    })));
    const requeued = failed.filter((_, i) => outcomes[i] === 'queued');
    startBatch(requeued.map(job => ({key: job.id, filename: job.filename || job.id, jobId: job.id})));
    for (const job of requeued) {
      const filename = job.filename || job.label || job.id;
      jobs.set(job.id, {filename, status: 'queued', hasJob: true});
      queued.push(job.id);
      emit({type: 'retried', id: job.id});
      watch(job.id, filename);
    }
    failed.forEach((job, i) => { if (outcomes[i] === 'done') emit({type: 'done', id: job.id}); });
    if (refusal) throw refusal;
    return queued;
  },

  /** The summary of the last batch to finish, until it is dismissed or another batch starts. */
  finishedBatch(): BatchSummary | null { return finishedBatch; },

  /** True while a batch has files still uploading or analyzing. */
  batchRunning(): boolean { return batch !== null; },

  /** True when the job belongs to the running batch or the finished one, whose summary reports it. */
  inBatch(jobId: string): boolean {
    if (batch && (batch.files.has(jobId) || [...batch.files.values()].some(file => file.jobId === jobId))) return true;
    return !!finishedBatch && finishedBatch.failedIds.includes(jobId);
  },

  dismissBatch() {
    if (!finishedBatch) return;
    finishedBatch = null;
    emit({type: 'changed'});
  },
};
