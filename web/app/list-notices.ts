import { notice } from './components/notice';
import * as J from './job-rows';
import { uploadQueue, batchSummaryText } from './upload-queue';

/** Scrolls to a failed row and focuses its Try again, or the row when it has none. */
export function showErrored(host: HTMLElement, jobId: string) {
  const found = [...host.querySelectorAll<HTMLElement>('[data-errored-id]')].find(
    (row) => row.getAttribute('data-errored-id') === jobId
  );
  if (!found) return;
  if (typeof found.scrollIntoView === 'function') found.scrollIntoView({ block: 'nearest' });
  const retry = found.querySelector<HTMLElement>('.va-row__retry:not([aria-disabled="true"])');
  if (!retry) found.setAttribute('tabindex', '-1');
  (retry || found).focus();
}

/**
 * The Notice for a finished upload batch (SYSTEM-STATES.md §2): its summary, then Try again for
 * the retryable files or Show for the first failed row, and Dismiss. Null while no finished batch
 * is waiting.
 */
export function batchNotice(
  host: HTMLElement,
  onRetryBatch: ((jobs: J.FailedJob[]) => void) | undefined
) {
  const batch = uploadQueue.finishedBatch();
  if (!batch) return null;
  const dismiss = {
    label: 'Dismiss',
    kind: 'quiet' as const,
    onPress: () => uploadQueue.dismissBatch(),
  };
  const retryable = batch.retryable;
  const first = batch.failedIds[0];
  const lead =
    retryable.length && onRetryBatch
      ? {
          label: J.TRY_AGAIN,
          onPress: () => {
            uploadQueue.dismissBatch();
            onRetryBatch(retryable);
          },
        }
      : first
        ? { label: 'Show', onPress: () => showErrored(host, first) }
        : null;
  return notice({
    kind: batch.failed ? 'warning' : 'finished',
    title: batchSummaryText(batch),
    actions: lead ? [lead, dismiss] : [dismiss],
  });
}
