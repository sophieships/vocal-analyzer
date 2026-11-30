import type { ErrorInfo } from './application/contracts';
import { el } from './shared/dom-helpers';

/*
 * Analysis jobs as rows in the Recordings library (list-rows.ts): the row
 * states (Queued, Uploading, Analyzing, Couldn't finish, Not analyzed), why a job failed and
 * whether trying it again can succeed.
 */

export interface JobFailure {
  text: string;
  retryable: boolean;
}

const SAVED = 'The recording is saved, so you can retry the analysis.';
const ENGINE_UNAVAILABLE: JobFailure = {
  text: 'The analyzer could not be downloaded or started. Check the connection, then retry.',
  retryable: true,
};
const FAILURES: Record<string, JobFailure> = {
  CANCELLED: { text: 'Analysis canceled. ' + SAVED, retryable: true },
  INTERRUPTED: { text: 'The analysis was interrupted. ' + SAVED, retryable: true },
  PACKAGE_FAILURE: ENGINE_UNAVAILABLE,
  NETWORK_ERROR: ENGINE_UNAVAILABLE,
  RELEASE_UNAVAILABLE: ENGINE_UNAVAILABLE,
  INVALID_AUDIO: {
    text: 'This recording cannot be analyzed. It may be empty, silent, shorter than one second, or in a format the analyzer cannot read.',
    retryable: false,
  },
  AUDIO_TOO_SHORT: {
    text: 'This recording is too short to analyze. Record at least one second.',
    retryable: false,
  },
  RESOURCE_EXHAUSTED: {
    text: 'This recording needs more memory than the browser allows. Trim it or split it into shorter recordings.',
    retryable: false,
  },
  UNSUPPORTED_BROWSER: {
    text: 'This browser cannot run the analyzer. Use a current version of Chrome, Firefox or Safari.',
    retryable: false,
  },
  RELEASE_INVALID: {
    text: 'This page is out of date. Reload it, then retry the analysis.',
    retryable: false,
  },
  RECORDING_UNREADABLE: {
    text: 'The saved recording could not be read, so it cannot be analyzed.',
    retryable: false,
  },
  STORAGE_QUOTA: {
    text: 'Storage is full. Export recordings, then delete recordings or downloaded models to free space.',
    retryable: false,
  },
  CONNECTION_LOST: {
    text: 'Lost connection to the analyzer. Reload the page to see the result.',
    retryable: false,
  },
};
const FAILED: JobFailure = { text: 'The analysis failed. ' + SAVED, retryable: true };

/** The sentence for a failure code, and whether retrying the same recording can succeed. */
export function jobFailure(error: Pick<ErrorInfo, 'code'> | undefined): JobFailure {
  return (error && FAILURES[error.code]) ?? FAILED;
}

/** The one label for running a failed analysis again, in every list and status line. */
export const TRY_AGAIN = 'Try again';

/** A failed analysis job as the lists show it. `error` is the reason; `code` is its failure code when known. */
export interface FailedJob {
  id: string;
  filename?: string | null;
  label?: string | null;
  timestamp?: string;
  error?: string | null;
  code?: string | null;
  has_audio?: boolean;
}

export type JobRowState = 'queued' | 'uploading' | 'analyzing' | 'failed' | 'cancelled';

const STATE_LABELS: Record<JobRowState, string> = {
  queued: 'Queued',
  uploading: 'Uploading',
  analyzing: 'Analyzing',
  failed: "Couldn't finish",
  cancelled: 'Not analyzed',
};

export function stateLabel(state: JobRowState): string {
  return STATE_LABELS[state];
}

/** A failed job reads as Not analyzed when the person stopped it (browser build only), else as Couldn't finish. */
export function failedState(job: Pick<FailedJob, 'code'>): JobRowState {
  return job.code === 'CANCELLED' ? 'cancelled' : 'failed';
}

/** A failed job's reason as its row words it. */
export function failureReason(job: Pick<FailedJob, 'error'>): string {
  return job.error || 'Analysis failed.';
}

/**
 * True when Try again can succeed: the stored audio is still there (a missing
 * `has_audio`, from an older payload, counts as present) and the failure code,
 * when known, is one that a second run of the same recording can get past.
 */
export function canTryAgain(job: Pick<FailedJob, 'code' | 'has_audio'>): boolean {
  if (job.has_audio === false) return false;
  return !job.code || jobFailure({ code: job.code }).retryable;
}

const NO_AUDIO_HINT = 'The audio is gone, so this can only be deleted.';

/** The reason line and, when the audio is gone, the delete-only hint. */
export function failureDetails(
  job: FailedJob,
  classes: { reason: string; hint: string }
): HTMLElement[] {
  const parts = [el('span', { class: classes.reason, text: failureReason(job) })];
  if (job.has_audio === false) parts.push(el('span', { class: classes.hint, text: NO_AUDIO_HINT }));
  return parts;
}
