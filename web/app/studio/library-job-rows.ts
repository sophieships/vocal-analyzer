import {el} from '../shared/dom-helpers';
import * as F from '../recordings-format';
import type {SessionSummary} from '../application/generated';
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

// The rail's selection state and callbacks a session row reads (studio-library.ts owns them).
export interface SessionRowState {
  activeId: string | null;
  onSelect?: (id: string) => void;
  onDelete?: (id: string, options?: {errored: boolean}) => void;
}

// Recording-card language (mm:ss, "Jun 7", "Live session", "median N Hz")
// comes from the shared recordings-format.ts module — same words as Home's rows.

export function sessionRow(session: SessionSummary, state: SessionRowState) {
  var meta = [];
  var when = F.dateLabel(session.timestamp);
  if (when) meta.push(when);
  var dur = F.clock(session.duration_seconds);
  if (dur) meta.push(dur);
  var f0 = session.headlines && session.headlines.f0;
  var median = F.medianHz(f0);
  if (median) meta.push(median);
  var name = F.displayName(session);
  var select = el("button", {
    class: "lib-row-main min-w-0 flex-1",
    attrs: { type: "button", "aria-pressed": session.id === state.activeId ? "true" : "false" },
    on: { click: function () { if (state.onSelect) state.onSelect(session.id); } },
    children: [
      el("span", {
        class: "font-600 truncate block",
        text: name,
        attrs: { title: session.filename || "" },
      }),
      el("span", { class: "mono text-xs text-fog2 block mt-0.5", text: meta.join(" · ") }),
    ],
  });
  // Delete lives beside the select target, not inside it (buttons cannot
  // nest); app.ts owns the confirm + DELETE + open-pane teardown.
  var del = el("button", {
    class: "lib-row-del",
    text: "×",
    attrs: { type: "button", title: "Delete " + name, "aria-label": "Delete " + name },
    on: { click: function () { if (state.onDelete) state.onDelete(session.id); } },
  });
  return el("div", {
    class: "lib-row" + (session.id === state.activeId ? " on" : ""),
    attrs: { "data-session-id": session.id, role: "listitem" },
    children: [select, del],
  });
}
