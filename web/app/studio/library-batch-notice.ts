import * as J from '../job-rows';
import {uploadQueue, batchSummaryText} from '../upload-queue';

// Scrolls to a failed row and focuses its Try again, or the row when it has none.
function showErrored(host: HTMLElement, jobId: string) {
  var rows = host.querySelectorAll<HTMLElement>("[data-errored-id]");
  for (var i = 0; i < rows.length; i++) {
    if (rows[i].getAttribute("data-errored-id") !== jobId) continue;
    if (typeof rows[i].scrollIntoView === "function") rows[i].scrollIntoView({ block: "nearest" });
    var retry = rows[i].querySelector<HTMLElement>(".lib-row-retry:not([disabled])");
    if (!retry) rows[i].setAttribute("tabindex", "-1");
    (retry || rows[i]).focus();
    return;
  }
}

// The Studio library's Notice for a finished upload batch: its summary, Show for
// the first failed row and Try again for the retryable ones. Null while no
// finished batch is waiting.
export function batchNoticeContent(
  host: HTMLElement, onRetryBatch: ((jobs: J.FailedJob[]) => void) | undefined,
): J.NoticeContent | null {
  var batch = uploadQueue.finishedBatch();
  if (!batch) return null;
  var actions = [];
  var firstFailed = batch.failedIds[0];
  if (firstFailed) actions.push({ label: "Show", onClick: function () { showErrored(host, firstFailed); } });
  if (batch.retryable.length && onRetryBatch) {
    var retryable = batch.retryable;
    actions.push({ label: J.TRY_AGAIN, onClick: function () { uploadQueue.dismissBatch(); onRetryBatch(retryable); } });
  }
  return { key: "batch-" + batch.id, text: batchSummaryText(batch), actions: actions, onDismiss: function () { uploadQueue.dismissBatch(); } };
}
