import type {ErrorInfo} from './application/contracts';
import {el} from './shared/dom-helpers';

/*
 * Analysis jobs as rows, shared by Home's Recordings list and the Studio library:
 * the row states (Queued, Analyzing, Couldn't finish, Cancelled), why a job
 * failed, whether trying it again can succeed, the "Try again" control and the
 * list Notice. Each surface lays the pieces out in its own row markup.
 */

export interface JobFailure {text: string; retryable: boolean}

const SAVED = 'The recording is saved, so you can retry the analysis.';
const ENGINE_UNAVAILABLE: JobFailure = {
  text: 'The analysis engine could not be downloaded or started. Check the connection, then retry.',
  retryable: true,
};
const FAILURES: Record<string, JobFailure> = {
  CANCELLED: {text: 'Analysis cancelled. ' + SAVED, retryable: true},
  INTERRUPTED: {text: 'The analysis was interrupted. ' + SAVED, retryable: true},
  PACKAGE_FAILURE: ENGINE_UNAVAILABLE,
  NETWORK_ERROR: ENGINE_UNAVAILABLE,
  RELEASE_UNAVAILABLE: ENGINE_UNAVAILABLE,
  INVALID_AUDIO: {
    text: 'This recording cannot be analyzed. It may be empty, silent, shorter than one second, or in a format the analyzer cannot read.',
    retryable: false,
  },
  AUDIO_TOO_SHORT: {text: 'This recording is too short to analyze. Record at least one second.', retryable: false},
  RESOURCE_EXHAUSTED: {
    text: 'This recording needs more memory than the browser allows. Trim it or split it into shorter recordings.',
    retryable: false,
  },
  UNSUPPORTED_BROWSER: {text: 'This browser cannot run the analysis engine. Use a current version of Chrome, Firefox or Safari.', retryable: false},
  RELEASE_INVALID: {text: 'This page is out of date. Reload it, then retry the analysis.', retryable: false},
  RECORDING_UNREADABLE: {text: 'The saved recording could not be read, so it cannot be analyzed.', retryable: false},
  STORAGE_QUOTA: {
    text: 'Storage is full. Export recordings, then delete recordings or downloaded models to free space.',
    retryable: false,
  },
  CONNECTION_LOST: {text: 'Lost connection to the analyzer. Reload the page to see the result.', retryable: false},
};
const FAILED: JobFailure = {text: 'The analysis failed. ' + SAVED, retryable: true};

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
  cancelled: 'Cancelled',
};

export function stateLabel(state: JobRowState): string {
  return STATE_LABELS[state];
}

/** A failed job reads as Cancelled when the person stopped it (browser build only), else as Couldn't finish. */
export function failedState(job: Pick<FailedJob, 'code'>): JobRowState {
  return job.code === 'CANCELLED' ? 'cancelled' : 'failed';
}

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
  return !job.code || jobFailure({code: job.code}).retryable;
}

export const NO_AUDIO_HINT = 'Audio no longer available — delete only.';

/** The reason line and, when the audio is gone, the delete-only hint. */
export function failureDetails(job: FailedJob, classes: {reason: string; hint: string}): HTMLElement[] {
  const parts = [el('span', {class: classes.reason, text: failureReason(job)})];
  if (job.has_audio === false) parts.push(el('span', {class: classes.hint, text: NO_AUDIO_HINT}));
  return parts;
}

/** The row's "Try again" control; `name` makes each row's accessible name distinct. */
export function tryAgainButton(name: string, options: {class: string; busy?: boolean; onClick: () => void}) {
  const button = el('button', {
    class: options.class,
    text: TRY_AGAIN,
    attrs: {type: 'button', title: TRY_AGAIN + ' ' + name, 'aria-label': TRY_AGAIN + ' ' + name},
    on: {click: () => { if (!button.disabled) options.onClick(); }},
  });
  if (options.busy) button.disabled = true;
  return button;
}

export interface NoticeContent {
  /** Keyed so a surface re-rendering the same Notice leaves its text, and the announcement, alone. */
  key: string;
  text: string;
  actions: Array<{label: string; onClick: () => void}>;
  onDismiss: () => void;
}

/**
 * A list Notice: one line of news that no visible row carries, with its actions and
 * a dismiss control. The node is created once and kept across a surface's
 * re-renders. Its text changes only when the Notice does, so the polite status
 * role announces each Notice once.
 */
export function createListNotice(className: string) {
  const text = el('p', {class: 'list-notice-text'});
  const actions = el('div', {class: 'list-notice-actions'});
  const node = el('div', {class: className + ' list-notice', attrs: {role: 'status', 'data-list-notice': ''}, children: [text, actions]});
  let shownKey: string | null = null;
  return {
    node,
    show(content: NoticeContent | null) {
      const key = content ? content.key : null;
      if (key === shownKey) return;
      shownKey = key;
      while (actions.firstChild) actions.removeChild(actions.firstChild);
      node.classList.toggle('is-shown', !!content);
      text.textContent = content ? content.text : '';
      if (!content) return;
      for (const action of content.actions) {
        actions.appendChild(el('button', {
          class: 'list-notice-action', text: action.label, attrs: {type: 'button'}, on: {click: action.onClick},
        }));
      }
      actions.appendChild(el('button', {
        class: 'list-notice-dismiss', text: '×',
        attrs: {type: 'button', title: 'Dismiss', 'aria-label': 'Dismiss this notice'},
        on: {click: content.onDismiss},
      }));
    },
  };
}
