import type {Contracts, ErrorInfo} from '../application/contracts';
import type {DeviceOperations} from '../application/device';
import {showRuntimeDownload} from '../runtime-download';
import {jobFailure} from '../job-rows';

/**
 * The Studio status region: progress and errors of uploads, analyses and loads. Job phases
 * and error codes are mapped to sentences here, so neither reaches the screen.
 */

const PROGRESS: Record<string, string> = {
  queued: 'Waiting for the analyzer to start…',
  loading: 'Starting the analysis engine…',
  transcribing: 'Transcribing the recording…',
  analyzing: 'Analyzing the recording…',
};

export function jobProgressText(progress: Pick<Contracts['JobProgress'], 'phase'>): string {
  return PROGRESS[progress.phase] ?? PROGRESS.analyzing;
}

export interface StatusElements {
  region: HTMLElement;
  text: HTMLElement;
  retry: HTMLButtonElement;
  cancel: HTMLButtonElement;
  dismiss: HTMLButtonElement;
}

export function createStudioStatus(elements: StatusElements, actions: {retry(jobId: string): void; cancel(): void}) {
  const {region, text, retry, cancel, dismiss} = elements;
  let retryJobId: string | null = null;
  // The last job progress sentence, shown again when the runtime download finishes mid-job.
  let jobText = '';

  function refresh() {
    region.hidden = !text.textContent && cancel.hidden;
  }

  /** Shows a message; an error stays until it is dismissed or another message replaces it. */
  function show(message: string, options: {error?: boolean; retryJobId?: string | null} = {}) {
    text.textContent = message;
    region.classList.toggle('is-error', !!options.error);
    retryJobId = options.error ? options.retryJobId ?? null : null;
    retry.hidden = retryJobId === null;
    dismiss.hidden = !options.error;
    refresh();
  }

  // The player bar and the library rail dock below the region (web/ui-src/input.css), so it publishes its height.
  const host = region.parentElement;
  if (host && typeof ResizeObserver === 'function') {
    new ResizeObserver(() => host.style.setProperty('--studio-status-height', region.offsetHeight + 'px')).observe(region);
  }

  retry.addEventListener('click', () => {
    if (retryJobId !== null) actions.retry(retryJobId);
  });
  cancel.addEventListener('click', () => actions.cancel());
  dismiss.addEventListener('click', () => show(''));

  return {
    show,
    /** Shows a job's progress as a sentence for its phase. */
    jobProgress(progress: Pick<Contracts['JobProgress'], 'phase'>) {
      jobText = jobProgressText(progress);
      show(jobText);
    },
    /** Shows why a job failed, with Try again when retrying the same recording can succeed; returns the sentence. */
    jobFailed(jobId: string, error: Pick<ErrorInfo, 'code'> | undefined): string {
      const failure = jobFailure(error);
      show(failure.text, {error: true, retryJobId: failure.retryable ? jobId : null});
      return failure.text;
    },
    /** Shows Cancel while a job this page can cancel is running. */
    setCancellable(cancellable: boolean) {
      cancel.hidden = !cancellable;
      if (!cancellable) jobText = '';
      refresh();
    },
    setCancelBusy(busy: boolean) {
      cancel.disabled = busy;
    },
    /**
     * Shows the analysis runtime download, then the job's progress again once it finishes. A
     * download can outlive the job, so it never replaces an error.
     */
    followRuntimeDownload(operations: Pick<DeviceOperations, 'watchRuntimeDownload'>) {
      return showRuntimeDownload(operations, {
        get textContent() { return text.textContent ?? ''; },
        set textContent(value: string) { if (!region.classList.contains('is-error')) show(value || jobText); },
      });
    },
  };
}
