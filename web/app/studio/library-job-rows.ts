import {el} from '../shared/dom-helpers';
import * as J from '../job-rows';
import {uploadQueue, type UploadEntry} from '../upload-queue';

// The Studio library's rows for the page's own uploads and retries
// (upload-queue.ts): running jobs, and failures the loaded list lacks.

// An analysis this page started that is still uploading, waiting or running:
// a row with its state, not selectable until it is a saved session.
export function jobRow(id: string, entry: UploadEntry) {
  var rowState: J.JobRowState = entry.status === "queued" ? "queued" : "analyzing";
  return el("div", {
    class: "lib-row lib-row-job",
    attrs: { "data-job-id": id, "data-row-state": rowState, role: "listitem" },
    children: [el("div", {
      class: "lib-row-main lib-row-errmain min-w-0 flex-1",
      children: [
        el("span", { class: "font-600 truncate block", text: entry.filename }),
        el("span", { class: "lib-row-state block mt-0.5", text: J.stateLabel(rowState), attrs: { "data-job-state": "" } }),
      ],
    })],
  });
}

// The page's failed uploads and analyses that the loaded errored list does
// not carry yet, as failed jobs.
export function queueFailures(errored: J.FailedJob[]) {
  var listed: Record<string, boolean> = {};
  errored.forEach(function (e) { listed[e.id] = true; });
  var failed: Array<{job: J.FailedJob; hasJob: boolean}> = [];
  uploadQueue.jobs.forEach(function (entry, id) {
    if (entry.status !== "error" || listed[id]) return;
    failed.push({ job: { id: id, filename: entry.filename, error: entry.message, code: entry.code }, hasJob: entry.hasJob });
  });
  return failed;
}

export function runningJobs() {
  var running: Array<[string, UploadEntry]> = [];
  uploadQueue.jobs.forEach(function (entry, id) { if (entry.status !== "error") running.push([id, entry]); });
  return running;
}

// A running job's first progress turns Queued into Analyzing; only that
// row's state text changes, so the rail keeps its scroll and focus.
export function patchJobState(host: HTMLElement, jobId: string) {
  var entry = uploadQueue.jobs.get(jobId);
  var rows = host.querySelectorAll<HTMLElement>(".lib-row-job");
  for (var i = 0; i < rows.length; i++) {
    if (rows[i].getAttribute("data-job-id") !== jobId || !entry) continue;
    var rowState: J.JobRowState = entry.status === "queued" ? "queued" : "analyzing";
    if (rows[i].getAttribute("data-row-state") === rowState) return;
    rows[i].setAttribute("data-row-state", rowState);
    var label = rows[i].querySelector("[data-job-state]");
    if (label) label.textContent = J.stateLabel(rowState);
    return;
  }
}
