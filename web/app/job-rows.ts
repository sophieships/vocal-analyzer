import { jobFailure, type AnalysisFailure } from './application/job-failure';
import { el } from './shared/dom-helpers';
export { jobFailure };

/*
 * Analysis jobs as rows in the Recordings library (list-rows.ts): the row
 * states (Queued, Uploading, Analyzing, Couldn't finish, Not analyzed), why a job failed and
 * whether trying it again can succeed.
 */

/** The one label for running a failed analysis again, in every list and status line. */
export const TRY_AGAIN = 'Try again';

/** A failed analysis job as the lists show it. `error` is the reason; `code` is its failure code when known. */
export interface FailedJob extends AnalysisFailure {
  id: string;
  filename?: string | null;
  label?: string | null;
  timestamp?: string;
  error?: string | null;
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

/** A quota error can occur before saving. Only retry it when the job confirms saved audio. */
export function canTryAgain(job: AnalysisFailure): boolean {
  if (job.has_audio === false) return false;
  return jobFailure(job).retryable;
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
