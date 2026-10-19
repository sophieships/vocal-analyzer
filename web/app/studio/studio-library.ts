import {application, device} from '../application/bootstrap';
import type {SessionSummary} from '../application/generated';
import {el} from '../shared/dom-helpers';
import * as F from '../recordings-format';
import * as C from './compare-logic';
import {readViewState, writeViewState} from '../view-storage';
import * as J from '../job-rows';
import {uploadQueue, type UploadEntry} from '../upload-queue';
type ErroredSession = J.FailedJob;
export interface LibraryCallbacks { onSelect?: (id: string) => void; onDelete?: (id: string, options?: {errored: boolean}) => void; onCompare?: (a: string, b: string) => void; onRetry?: (id: string) => void }
interface LibraryState extends LibraryCallbacks { sessions: SessionSummary[]; errored: ErroredSession[]; busy: Record<string, boolean>; activeId: string | null; loaded: boolean; failed: boolean; collapsed: boolean }
/*
 * Studio library rail — the scrollable session list beside the analysis pane.
 *
 * The Studio surface is a master–detail view: this module owns the master
 * (one row per saved session: name, date, duration, median pitch, active
 * highlight) and reports clicks to app.ts, which owns the detail pane.
 * DOM is built with createElement/textContent (security hook). app.ts calls
 * init() once at boot and refresh()/setActive() as sessions change.
 */

  var host = document.getElementById("studio-library");

  // Collapse is per-device view state (like the theme), not a server pref.
  var COLLAPSE_KEY = "va-studio-library-collapsed";

  function readCollapsed() {
    return readViewState(COLLAPSE_KEY) === "1"; // unreadable storage keeps the rail visible
  }

  var state: LibraryState = {
    sessions: [],
    errored: [],
    // job id -> true while a retry/delete request for that errored row is in
    // flight; the row's controls disable so a double-click can't double-submit.
    busy: {},
    activeId: null,
    onSelect: undefined,
    onDelete: undefined,
    onCompare: undefined,
    onRetry: undefined,
    loaded: false,
    failed: false,
    collapsed: readCollapsed(),
  };

  function setCollapsed(next: boolean) {
    state.collapsed = !!next;
    writeViewState(COLLAPSE_KEY, state.collapsed ? "1" : "0");
    render();
  }

  // Recording-card language (mm:ss, "Jun 7", "Live session", "median N Hz")
  // comes from the shared recordings-format.ts module — same words as Home's rows.

  function row(session: SessionSummary) {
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

  // A failed analysis: a quiet, distinct row carrying the error message so a
  // take that errored server-side is visible (it used to vanish everywhere —
  // Home's inflight map is page-session-only and the done-list excludes it,
  // #348) instead of a selectable session. The message is server text rendered
  // via textContent (el's `text`), never raw HTML. The state, reason, hint and
  // Try again come from job-rows.ts, shared with Home's list.
  function erroredRow(item: J.FailedJob, options: {dismiss?: () => void} = {}) {
    var name = F.displayName(item);
    var when = F.dateLabel(item.timestamp);
    var busy = !!state.busy[item.id];
    var main = el("div", {
      class: "lib-row-main lib-row-errmain min-w-0 flex-1",
      children: [
        el("span", {
          class: "font-600 truncate block",
          text: name,
          attrs: { title: item.filename || "" },
        }),
        el("span", { class: "lib-row-state block mt-0.5", text: J.stateLabel(J.failedState(item)) }),
        ...J.failureDetails(item, { reason: "lib-row-errmsg block mt-0.5", hint: "mono text-xs text-fog2 block mt-0.5" }),
        when
          ? el("span", { class: "mono text-xs text-fog2 block mt-0.5 truncate", text: when })
          : null,
      ],
    });
    // Try again reuses the analyze go-signal (error→queued) via app.ts, which
    // owns the POST + progress subscription; the row is dropped optimistically
    // on success (removeErrored). While a retry is in flight (setBusy) both
    // controls disable, so a double-click can't race the first request into a
    // scary-looking 409 after it already succeeded. A file that never reached
    // the server has no job to run again or delete, so it offers Dismiss.
    var retry = !options.dismiss && J.canTryAgain(item) ? J.tryAgainButton(name, {
      class: "lib-row-retry",
      busy: busy,
      onClick: function () { if (!state.busy[item.id] && state.onRetry) state.onRetry(item.id); },
    }) : null;
    // Delete reuses the session row's affordance + app.ts's confirm → DELETE →
    // prune (removeLocal) → refresh path; DELETE /sessions/{id} accepts errored
    // jobs. On an errored row it stays visible (no select target to hover
    // against — see .lib-row-errored .lib-row-del in web/ui-src/input.css). The errored flag
    // lets app.ts pick accurate confirm copy (a failed analysis, not a session).
    var verb = options.dismiss ? "Dismiss " : "Delete ";
    var del = el("button", {
      class: "lib-row-del",
      text: "×",
      attrs: { type: "button", title: verb + name, "aria-label": verb + name },
      on: {
        click: function () {
          if (options.dismiss) { options.dismiss(); return; }
          if (!state.busy[item.id] && state.onDelete) state.onDelete(item.id, { errored: true });
        },
      },
    });
    if (busy) del.setAttribute("disabled", "");
    return el("div", {
      class: "lib-row lib-row-errored",
      attrs: { "data-errored-id": item.id, "data-row-state": J.failedState(item), role: "listitem" },
      children: [main, retry, del],
    });
  }

  // An analysis this page started that is still uploading, waiting or running:
  // a row with its state, not selectable until it is a saved session.
  function jobRow(id: string, entry: UploadEntry) {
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
  function queueFailures() {
    var listed: Record<string, boolean> = {};
    state.errored.forEach(function (e) { listed[e.id] = true; });
    var failed: Array<{job: J.FailedJob; hasJob: boolean}> = [];
    uploadQueue.jobs.forEach(function (entry, id) {
      if (entry.status !== "error" || listed[id]) return;
      failed.push({ job: { id: id, filename: entry.filename, error: entry.message, code: entry.code }, hasJob: entry.hasJob });
    });
    return failed;
  }

  function runningJobs() {
    var running: Array<[string, UploadEntry]> = [];
    uploadQueue.jobs.forEach(function (entry, id) { if (entry.status !== "error") running.push([id, entry]); });
    return running;
  }

  // The failed-analysis group renders below the saved sessions under its own
  // quiet heading, so errored takes are visible without reordering or diluting
  // the saved-session list (#348).
  function renderErrored() {
    if (!host) return;
    var fromQueue = queueFailures();
    if (!state.errored.length && !fromQueue.length) return;
    host.appendChild(el("p", { class: "kicker lib-errored-head", text: "Needs attention" }));
    var list = el("div", { class: "lib-list", attrs: { role: "list" } });
    fromQueue.forEach(function (failure) {
      list.appendChild(erroredRow(failure.job, failure.hasJob ? {} : { dismiss: function () { uploadQueue.dismiss(failure.job.id); } }));
    });
    state.errored.forEach(function (item) {
      list.appendChild(erroredRow(item));
    });
    host.appendChild(list);
  }

  function render() {
    if (!host) return;
    while (host.firstChild) host.removeChild(host.firstChild);
    host.classList.toggle("collapsed", state.collapsed);
    if (state.collapsed) {
      // The whole rail folds to a single re-opener so one analysis can own
      // the page; the list (and its fetch cache) come straight back.
      host.appendChild(el("button", {
        class: "lib-collapse",
        text: "\u203a",
        attrs: {
          type: "button",
          title: "Show the library",
          "aria-label": "Show the library",
          "aria-expanded": "false",
        },
        on: { click: function () { setCollapsed(false); } },
      }));
      return;
    }
    host.appendChild(el("div", {
      class: "flex items-center justify-between mb-3",
      children: [
        el("p", { class: "kicker", text: "Library" }),
        el("button", {
          class: "lib-collapse",
          text: "\u2039",
          attrs: {
            type: "button",
            title: "Hide the library",
            "aria-label": "Hide the library",
            "aria-expanded": "true",
          },
          on: { click: function () { setCollapsed(true); } },
        }),
      ],
    }));
    var running = runningJobs();
    if (!state.sessions.length && !state.errored.length && !uploadQueue.jobs.size) {
      if (state.failed) {
        // A failed FIRST load is an error, not an empty library — telling a
        // user with fifty sessions "No recordings yet" buries the failure.
        host.appendChild(el("p", { class: "text-xs text-fog2", text: "Couldn't load the library." }));
        host.appendChild(el("button", {
          class: "btn-ghost rounded-lg px-3 h-8 text-xs mt-2",
          text: "Retry",
          attrs: { type: "button" },
          on: { click: refresh },
        }));
        return;
      }
      host.appendChild(el("p", {
        class: "text-xs text-fog2",
        text: state.loaded
          ? "No recordings yet — drop an audio file to analyze one."
          : "Loading…",
      }));
      return;
    }
    if (state.sessions.length || running.length) {
      // Compare affordance slot: syncCompareSlot fills it (and re-fills it on
      // selection changes) without rebuilding the rail — a full re-render here
      // would collapse the rail's scroll position and drop keyboard focus.
      host.appendChild(el("div", { class: "lib-compare-slot" }));
      syncCompareSlot();
      var list = el("div", { class: "lib-list", attrs: { role: "list" } });
      // The page's own uploads are the newest takes, so their rows lead.
      running.forEach(function (job) { list.appendChild(jobRow(job[0], job[1])); });
      state.sessions.forEach(function (s) { list.appendChild(row(s)); });
      host.appendChild(list);
    }
    // Failed analyses render last, in their own group — a library that is
    // otherwise empty still surfaces them (they are never "No recordings yet").
    renderErrored();
  }

  // Fill the Compare slot: suggest an A/B pair (B = the open session or the
  // newest; A = the closest earlier take by duration — compare-logic.ts,
  // node-tested) and hand it to app.ts, which owns the deep link. The button
  // only renders when a pair actually exists, so it can't offer a dead end.
  function syncCompareSlot() {
    if (!host) return;
    var slot = host.querySelector(".lib-compare-slot");
    if (!slot) return; // collapsed / placeholder states carry no slot
    while (slot.firstChild) slot.removeChild(slot.firstChild);
    const pair = C.suggestPair(state.sessions, state.activeId);
    if (!pair || !state.onCompare) return;
    slot.appendChild(el("button", {
      class: "btn-ghost rounded-lg px-3 h-8 text-xs mb-3 w-full",
      text: "Compare A/B",
      attrs: {
        type: "button",
        title: "Hear two takes side by side — the open (or newest) take vs a similar earlier one",
      },
      on: { click: function () { state.onCompare?.(pair.aId, pair.bId); } },
    }));
  }

  // Overlapping refreshes (a save in this tab, a change in another tab, a
  // return to Studio) can answer out of order, so only the latest call's
  // answer is applied; an older one could drop a new session or bring back a
  // deleted row.
  var refreshes = 0;

  function refresh() {
    var call = ++refreshes;
    return application.listSessions()
      .then(async function (data) {
        while (data.next_cursor) {
          var page = await application.listSessions(data.next_cursor);
          data = Object.assign({}, data, { items: data.items.concat(page.items), next_cursor: page.next_cursor });
        }
        return data;
      })
      .then(function (data) {
        if (call !== refreshes) return;
        var sessions = (data && data.items) || [];
        var errored = (data.errored || []) as unknown as ErroredSession[];
        // Rebuilding the rail resets its scroll position and drops focus from a row, so a
        // reload that finds the same sessions (a return to Studio, a change elsewhere in the
        // store) leaves the rows in place.
        var unchanged = state.loaded && !state.failed
          && JSON.stringify(sessions) === JSON.stringify(state.sessions)
          && JSON.stringify(errored) === JSON.stringify(state.errored);
        state.sessions = sessions;
        state.errored = errored;
        state.loaded = true;
        state.failed = false;
        if (!unchanged) render();
      })
      .catch(function (err) {
        if (call !== refreshes) return;
        // Keep whatever the rail already shows — a transient failure must not
        // blank a loaded library out from under the user. With nothing loaded
        // yet, render() shows the error + Retry instead of a false empty state.
        console.warn("Studio library refresh failed; keeping the current list.", err);
        state.failed = true;
        render();
      });
  }

  // Optimistically drop a session the server just confirmed deleted, so its
  // row leaves the rail immediately — the follow-up refresh() reconciles to the
  // fetched truth, but a transient failure of THAT refresh must not leave a
  // confirmed-gone row on screen (the keep-the-cache policy is for ambient
  // refreshes, not right after a destructive action the server acknowledged).
  // #347. A no-op if the id wasn't loaded here.
  function removeLocal(sessionId: string) {
    if (!sessionId) return;
    delete state.busy[sessionId];
    var before = state.sessions.length + state.errored.length;
    state.sessions = state.sessions.filter(function (s) { return s.id !== sessionId; });
    // Errored rows delete through this same path (app.ts's shared onDelete), so
    // prune them here too — a deleted failure must not linger if the reconciling
    // refresh transiently fails.
    state.errored = state.errored.filter(function (e) { return e.id !== sessionId; });
    if (state.sessions.length + state.errored.length !== before) render();
  }

  // Optimistically drop an errored row the user just retried (the job is
  // re-queued and no longer errored), so it leaves the group immediately; the
  // reconciling refresh() then agrees. A no-op for unknown ids. True when the
  // row left (and the rail re-rendered).
  function removeErrored(jobId: string) {
    if (!jobId) return false;
    delete state.busy[jobId];
    var before = state.errored.length;
    state.errored = state.errored.filter(function (e) { return e.id !== jobId; });
    if (state.errored.length === before) return false;
    render();
    return true;
  }

  // Mark an errored row's controls busy (disabled) while its retry/delete
  // request is outstanding; app.ts clears the flag on failure, and success
  // paths clear it via removeErrored/removeLocal.
  function setErroredBusy(jobId: string, busy: boolean) {
    if (!jobId) return;
    if (busy) state.busy[jobId] = true;
    else delete state.busy[jobId];
    render();
  }

  // A running job's first progress turns Queued into Analyzing; only that
  // row's state text changes, so the rail keeps its scroll and focus.
  function patchJobState(jobId: string) {
    if (!host) return;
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

  function setActive(sessionId: string | null) {
    if (!host) return;
    var changed = state.activeId !== (sessionId || null);
    state.activeId = sessionId || null;
    var rows = host.querySelectorAll(".lib-row");
    for (var i = 0; i < rows.length; i++) {
      var on = rows[i].getAttribute("data-session-id") === state.activeId;
      rows[i].classList.toggle("on", on);
      var select = rows[i].querySelector(".lib-row-main");
      if (select) select.setAttribute("aria-pressed", on ? "true" : "false");
    }
    // The Compare affordance's suggested pair is keyed to the active session
    // (B = the open take), so a selection change re-fills just the Compare
    // slot. Never a full render() here: rebuilding the rail collapses its
    // scroll position and drops keyboard focus from the clicked row.
    if (changed) syncCompareSlot();
  }

  // Focuses a session's row, for returning to the library from its report.
  function focusRow(sessionId: string, options?: FocusOptions) {
    if (!host) return;
    var rows = host.querySelectorAll<HTMLElement>(".lib-row");
    for (var i = 0; i < rows.length; i++) {
      if (rows[i].getAttribute("data-session-id") !== sessionId) continue;
      rows[i].querySelector<HTMLElement>(".lib-row-main")?.focus(options);
      return;
    }
  }

  export const studioLibrary = {
    init: function (callbacks: LibraryCallbacks) {
      state.onSelect = callbacks && callbacks.onSelect;
      state.onDelete = callbacks && callbacks.onDelete;
      state.onCompare = callbacks && callbacks.onCompare;
      state.onRetry = callbacks && callbacks.onRetry;
      render();
      refresh();
      // The page's uploads and retries show as rows here as well as on Home.
      // A job that finishes or fails reloads the list: it is now a saved
      // session, or the server lists the failure itself.
      uploadQueue.subscribe(function (event) {
        if (event.type === "progress") { patchJobState(event.id); return; }
        // A retried job leaves its failed row, loaded or the queue's own, for a Queued one.
        if (event.type === "retried") { if (!removeErrored(event.id)) render(); return; }
        render();
        if (event.type === "done" || event.type === "failed") void refresh();
      });
      // In the browser build every tab shares one store, so a session saved,
      // imported or deleted, or an analysis failing, in any tab reloads the rail.
      if (device) {
        device().then(function (operations) {
          operations.watchSessions(function () { void refresh(); });
          operations.watchFailedJobs(function () { void refresh(); });
        }, function () {
          // Without storage the rail's own load fails and shows its error.
        });
      }
    },
    refresh: refresh,
    removeLocal: removeLocal,
    removeErrored: removeErrored,
    setErroredBusy: setErroredBusy,
    setActive: setActive,
    focusRow: focusRow,
  };
