import * as M from './home-math';
import * as HL from './home-logic';
import * as F from './recordings-format';
import { el, errorMessage } from './shared/dom-helpers';
import { skeleton } from './components/skeleton';
import { genderPrefs } from './gender-prefs';
import { loadHomeExtras, type HomeExtras } from './home/extras';
import { headlineBlock, referencesSwitch, type ProfileInfo } from './home/headline';
import { nextCard } from './home/next-card';
import { standings } from './home/standings';
import { patchJob, recordingsSection } from './home/recordings';
import { trendSection, type TrendRange } from './home/trend';
import type { Plan } from './session-plan-logic';
import { confirmRuntimeDownload } from './runtime-consent';
import { prefs as P, type Preferences } from './prefs';
import { authErrorMessage } from './shared/auth-fetch';
import { application, applicationMode } from './application/bootstrap';
import { showLegacyGoalNotice } from './home-goal-notice';
import { ApplicationError, type Contracts } from './application/contracts';
import type { Subscription } from './application/operations';
import { studioLibrary } from './studio/studio-library';
import * as J from './job-rows';
import { forgetTake } from './practice-take-log';
import { uploadQueue } from './upload-queue';
import { pendingDeletes } from './pending-deletes';
type Session = Contracts['SessionList']['items'][number];
interface HomeState {
  ready: boolean; loaded: boolean; suppressRender: boolean;
  sessions: Session[]; targets: NonNullable<Contracts['SessionList']['targets']>;
  nearMargins: NonNullable<Contracts['SessionList']['near_margins']>;
  similarityTrajectory: Contracts['SimilarityTrajectory'] | null;
  listFailed: boolean; practiceRecords: M.PracticeRecord[];
  errored: J.FailedJob[]; retryBusy: Record<string, boolean>; retryErrors: Record<string, string>;
  failureSeen: Record<string, "pending" | "offscreen" | "seen">; announce: string | null;
  sessionLoadEpoch: number; refreshEpoch: number; coldLoadEpoch: number;
  prefsError: string | null; resonanceUnit: string; paintedResonanceUnit: string | null;
  practiceWatch: Record<string, string>;
  actionError: string | null; undoSlot: {key: string; at: number} | null; expandedClusters: Record<string, boolean>;
  progressView: {field: string; range: TrendRange};
  plan: Plan | null; profile: ProfileInfo | null;
}
const view = document.getElementById('home-view')!;

// ── section render functions ──────────────────────────────────────────────

// The inputs the standings, the headline and the Next card read.
function standingsInput() {
  return {
    sessions: state.sessions, targets: state.targets, nearMargins: state.nearMargins,
    resonanceUnit: state.resonanceUnit, underlay: homeCodingOn() && state.profile ? state.profile.references : null,
  };
}

function homeCodingOn() { return genderPrefs.effective("home") === true; }

// With no recording loaded because the list failed, Home is not a first visit: the list says so.
function renderHeadline() {
  if (state.listFailed && !state.sessions.length) return null;
  return headlineBlock({ ...standingsInput(), profile: state.profile, codingOn: homeCodingOn() });
}

function renderNext() {
  if (!state.sessions.length) return null;
  var action = HL.nextAction(state.plan, standings(standingsInput()).map(function (s) { return s.read; }));
  return action ? nextCard(action) : null;
}

// The trend: Metric and Range are a view for this visit; it opens on pitch.
function renderTrend() {
  return trendSection({
    sessions: state.sessions, practiceRecords: state.practiceRecords, targets: state.targets,
    nearMargins: state.nearMargins, resonanceUnit: state.resonanceUnit, similarity: state.similarityTrajectory,
    field: state.progressView.field, range: state.progressView.range, now: Date.now(),
    onField: function (field) { state.progressView.field = field; render(); },
    onRange: function (range) { state.progressView.range = range; render(); },
  });
}

// ── Recordings and practice ─────────────────────────────────────────────────
// The section is home/recordings.ts; Home keeps its state and its actions. A delete hides its
// rows at once and the Undo bar stands in their place for 8 s (pending-deletes.ts).

function reportActionError(message: string, err: unknown) {
  console.warn(message, err);
  state.actionError = message;
  paint();
}

// The shared auth-refusal message (points at Settings → Remote access), or
// null for non-auth failures so each catch keeps its own copy.
function authDeleteMessage(err: unknown) {
  return authErrorMessage(err instanceof ApplicationError ? err.status : undefined);
}

// Local-state removal for a delete: drop the practice records and/or session
// from the cached lists so the row leaves the screen immediately, before (and
// independently of) the reconciling refresh. Without this a transient failure
// of the post-delete refresh left a gone row lingering with only a
// console.warn (#347). The keep-the-cache policy still governs ambient
// refreshes — this runs ONLY on a destructive action. It calls paint(), not render(): during a
// refresh() render() does nothing, and the delete's own refresh starts from
// the already-pruned lists, sees no change and does not repaint either (#623).
function pruneDeleted(recordIds: string[], sessionIds: string[]) {
  state.practiceRecords = state.practiceRecords.filter(function (r) { return recordIds.indexOf(r.id) === -1; });
  sessionIds.forEach(function (sessionId) {
    state.sessions = state.sessions.filter(function (s) { return s.id !== sessionId; });
    state.errored = state.errored.filter(function (job) { return job.id !== sessionId; });
    state.similarityTrajectory = M.pruneSimilarityTrajectory(state.similarityTrajectory, sessionId);
  });
  paint();
}

// The list's own entries, without the Undo bar's slot or the takes under an open practice day.
var LIST_ITEMS = '[data-block="recordings"] .va-rows[aria-label="Recordings and practice"] > [role="listitem"]';
function listRows() {
  return getMain().querySelectorAll<HTMLElement>(LIST_ITEMS + ":not(.va-undo-slot)");
}

// The list position of the entry holding the row whose `attr` is `value`, or -1 when none shows.
function slotOf(attr: string, value: string) {
  var node = Array.prototype.find.call(getMain().querySelectorAll("[" + attr + "]"), function (n: Element) {
    return n.getAttribute(attr) === value;
  }) as HTMLElement | undefined;
  var entry = node && node.closest(LIST_ITEMS);
  return entry ? Array.prototype.indexOf.call(listRows(), entry) : -1;
}

// What a delete hides, and where its Undo bar stands: in the row's place when the row shows.
function deferDelete(keys: string[], label: string, at: number, parts: {
  hide(): void; commit(): Promise<void>; restore(): void; committed(): void; failed(err: unknown): void;
}) {
  pendingDeletes.defer({
    keys: keys, label: label,
    inRow: at >= 0 ? { focusNext: function () { pendingDeletes.focusRowAt(listRows(), at); } } : undefined,
    hide: function () {
      state.undoSlot = { key: keys[0], at: at };
      parts.hide();
      pendingDeletes.focusUndo();
    },
    commit: parts.commit, restore: parts.restore, committed: parts.committed, failed: parts.failed,
  });
}

// Puts deleted rows back after Undo or a failed delete, at their old
// positions; refresh() then reconciles to the fetched truth.
function restoreDeleted(records: Array<{item: M.PracticeRecord; at: number}>, sessions: Array<{item: Session; at: number}>) {
  records.forEach(function (r) {
    if (!state.practiceRecords.some(function (p) { return p.id === r.item.id; })) state.practiceRecords.splice(Math.max(r.at, 0), 0, r.item);
  });
  sessions.forEach(function (s) {
    if (!state.sessions.some(function (p) { return p.id === s.item.id; })) state.sessions.splice(Math.max(s.at, 0), 0, s.item);
  });
  paint();
  refreshStudioRail();
  return refresh();
}

// Focuses the restored row, found by its ⋯, which carries the row's name; again after the
// reconciling refresh, which can repaint the list.
function focusRestored(label: string, restored: Promise<unknown>) {
  function place() {
    var rows = listRows();
    for (var i = 0; i < rows.length; i++) {
      var more = rows[i].querySelector(".va-row__end");
      if (more && more.getAttribute("aria-label") === "More actions for " + label) { pendingDeletes.focusRowAt(rows, i); return; }
    }
  }
  place();
  restored.then(place);
}

// A recording, or a failed analysis: Undo brings a failed one back still failed, with Try again.
function deleteSessionRow(sessionId: string, label: string, inRow: boolean) {
  var sessionAt = state.sessions.findIndex(function (s) { return s.id === sessionId; });
  var session = state.sessions[sessionAt] || null;
  var failedAt = state.errored.findIndex(function (job) { return job.id === sessionId; });
  var failed = state.errored[failedAt] || null;
  var at = inRow ? Math.max(slotOf("data-session-id", sessionId), slotOf("data-errored-id", sessionId)) : -1;
  deferDelete(["session:" + sessionId], label, at, {
    hide: function () {
      pruneDeleted([], [sessionId]);
      studioLibrary.removeLocal(sessionId);
    },
    commit: function () {
      return application.deleteSession(sessionId)
        .catch((error: unknown) => { if (!(error instanceof ApplicationError && error.status === 404)) throw error; });
    },
    restore: function () {
      if (failed && !state.errored.some(function (job) { return job.id === sessionId; })) state.errored.splice(failedAt, 0, failed);
      focusRestored(label, restoreDeleted([], session ? [{ item: session, at: sessionAt }] : []));
    },
    committed: function () {
      state.actionError = null;
      // A failure this page followed is gone with its job.
      if (uploadQueue.jobs.get(sessionId)?.status === "error") uploadQueue.dismiss(sessionId);
      // Coalesced refresh, not a bare loadSessions(): one repaint after the
      // lists settle. The Studio rail lists the same sessions; refreshing it
      // here rides the SAME deduped /sessions request.
      refreshStudioRail();
      refresh();
    },
    failed: function (err) {
      reportActionError(authDeleteMessage(err) || "Couldn't delete the recording — try again.", err);
    },
  });
}

function refreshStudioRail() {
  studioLibrary.refresh();
}

// A practice take, or every take of a practice day, with the analyses they saved.
function deletePracticeRows(records: M.PracticeRecord[], label: string) {
  var ids = state.sessions.map(function (s) { return s.id; });
  var takes = records.map(function (rec) {
    var sessionId = HL.linkedSessionId(rec.session_id, ids);
    var sessionAt = sessionId ? state.sessions.findIndex(function (s) { return s.id === sessionId; }) : -1;
    return {
      rec: rec, sessionId: sessionId, recordAt: state.practiceRecords.findIndex(function (r) { return r.id === rec.id; }),
      session: sessionAt >= 0 ? { item: state.sessions[sessionAt], at: sessionAt } : null,
      // Set when the chain deleted the record but not its session; done when it deleted both.
      recordGone: false, done: false,
    };
  });
  var sessionIds = takes.map(function (t) { return t.sessionId; }).filter(function (id): id is string { return !!id; });
  var at = slotOf("data-practice-id", records[0].id);
  if (at < 0) at = slotOf("data-cluster", M.clusterPractice(records)[0].key);
  deferDelete(
    records.map(function (rec) { return "practice:" + rec.id; }).concat(sessionIds.map(function (id) { return "session:" + id; })),
    label, at, {
      hide: function () {
        pruneDeleted(records.map(function (rec) { return rec.id; }), sessionIds);
        sessionIds.forEach(function (id) { studioLibrary.removeLocal(id); });
      },
      // The branchy chain (record-then-linked-session, 404 tolerance, auth-aware
      // which-half messaging) lives in home-logic.ts so it can be node-tested.
      // sessionId is null for an orphaned record (see linkedSessionId), so only
      // the record is deleted. Chain rejections carry .status and
      // .recordDeleted, and their .message already routed 401/403 through
      // auth-fetch.ts authErrorMessage before the generic delete copy. Takes go one at a time.
      commit: function () {
        return takes.reduce(function (sent: Promise<void>, take) {
          return sent.then(function () {
            return HL.deletePracticeChain(application, take.rec, take.sessionId).then(function () { take.done = true; }, function (err) {
              take.recordGone = !!(err && err.recordDeleted === true);
              throw err;
            });
          });
        }, Promise.resolve());
      },
      // Partial failure: a record that IS gone stays gone, and only its session comes back, as
      // its own row with its own delete.
      restore: function () {
        var left = takes.filter(function (t) { return !t.done; });
        var restored = restoreDeleted(
          left.filter(function (t) { return !t.recordGone; }).map(function (t) { return { item: t.rec, at: t.recordAt }; }),
          left.map(function (t) { return t.session; }).filter(function (s): s is {item: Session; at: number} { return s !== null; }));
        if (left.some(function (t) { return !t.recordGone; })) focusRestored(records[0].exercise || "Free practice", restored);
      },
      committed: function () {
        state.actionError = null;
        records.forEach(function (rec) { void forgetTake(rec.id); });
        try {
          refreshStudioRail(); // may have deleted a linked session — same deduped request
        } catch (err) {
          // A throw here must not surface a raw internal error string.
          reportActionError("Couldn't delete the practice entry — try again.", err);
        }
        refresh();
      },
      failed: function (err) {
        // Only chain rejections carry a user-facing .message; anything else
        // must not surface a raw internal error string as "couldn't delete" copy.
        var fromChain = !!err && typeof (err as { recordDeleted?: unknown }).recordDeleted === "boolean";
        reportActionError(fromChain ? (err as Error).message : "Couldn't delete the practice entry — try again.", err);
      },
    });
}

// The first analysis on a device downloads the analysis runtime, so an upload
// or a retry asks first.
function homeRuntimeAgreed() {
  return confirmRuntimeDownload(function (notice) { runtimeNoticeHost().appendChild(notice); });
}

// Try again for one row or a batch's failures. Each job that starts again
// leaves its failed row for a Queued one (the queue's "retried" event); a
// refused retry keeps its row and shows why it did not start.
function tryAgainJobs(failed: J.FailedJob[]) {
  failed.forEach(function (job) { state.retryBusy[job.id] = true; delete state.retryErrors[job.id]; });
  paint();
  uploadQueue.tryAgain(failed, function () { return homeRuntimeAgreed(); }).catch(function (err) {
    var message = "Couldn't start the analysis again: " + errorMessage(err);
    failed.forEach(function (job) {
      var entry = uploadQueue.jobs.get(job.id);
      if (!entry || entry.status === "error") state.retryErrors[job.id] = message;
    });
  }).then(function () {
    failed.forEach(function (job) { delete state.retryBusy[job.id]; });
    paint();
  });
}

// Decides whether a failure this visit learned about is on screen. A row the
// list does not show is off screen at once; a shown row is checked against the
// viewport where the browser can tell (IntersectionObserver). A change repaints the notices.
var failureObservers: IntersectionObserver[] = [];

function trackFailureVisibility() {
  // Each paint replaces the rows, so the observers of the last paint's rows go.
  failureObservers.forEach(function (observer) { observer.disconnect(); });
  failureObservers = [];
  var before = offscreenFailure();
  Object.keys(state.failureSeen).forEach(function (id) {
    if (state.failureSeen[id] === "seen") return;
    if (uploadQueue.inBatch(id)) { state.failureSeen[id] = "seen"; return; }
    var at = slotOf("data-errored-id", id);
    if (at < 0) { state.failureSeen[id] = "offscreen"; return; }
    if (typeof IntersectionObserver !== "function") { state.failureSeen[id] = "seen"; return; }
    var observer = new IntersectionObserver(function (entries) {
      var visible = entries.some(function (entry) { return entry.isIntersecting; });
      if (!visible && state.failureSeen[id] === "seen") return;
      var was = offscreenFailure();
      state.failureSeen[id] = visible ? "seen" : "offscreen";
      if (offscreenFailure() !== was) paint();
    });
    observer.observe(listRows()[at]);
    failureObservers.push(observer);
  });
  return offscreenFailure() !== before;
}

// The latest failure this visit learned about whose row is not on screen.
function offscreenFailure() {
  var ids = Object.keys(state.failureSeen).filter(function (id) { return state.failureSeen[id] === "offscreen"; });
  return ids.length ? ids[ids.length - 1] : null;
}

function renderRecordings() {
  var s = state;
  var bar = s.undoSlot && pendingDeletes.inRowBar(s.undoSlot.key);
  return recordingsSection({
    loaded: s.loaded, failed: s.listFailed, sessions: s.sessions, errored: s.errored, practiceRecords: s.practiceRecords,
    targets: s.targets, nearMargins: s.nearMargins, practiceWatch: s.practiceWatch, expanded: s.expandedClusters,
    busy: s.retryBusy, retryErrors: s.retryErrors, offscreen: offscreenFailure(), actionError: s.actionError,
    undo: bar && s.undoSlot ? { node: bar, at: s.undoSlot.at } : null, now: Date.now(),
    on: {
      open: function (id) { window.location.hash = "#studio/" + encodeURIComponent(id); },
      deleteSession: deleteSessionRow,
      deletePractice: deletePracticeRows,
      retry: tryAgainJobs,
      // paint(), not render(): a dismiss shows at once, even during a reload.
      dismiss: function (id) { uploadQueue.dismiss(id); paint(); },
      // Only the browser build can stop an analysis it runs.
      cancel: applicationMode === "browser" ? function (id) {
        application.cancelJob(id).catch(function (err) { reportActionError("Couldn't cancel the analysis: " + errorMessage(err), err); });
      } : undefined,
      toggle: function (key) { s.expandedClusters[key] = !s.expandedClusters[key]; paint(); },
      upload: uploadFiles,
      reload: refresh,
    },
  }, updateRecordingsStatus);
}

// Shown by the loader when the preferences read fails or times out; the
// recovery UI ("Reload and try again") keys off prefsError being set.
var PREFS_UNAVAILABLE_COPY = "Your saved units could not be loaded. "
  + "Reload to retry without showing incorrect defaults.";

// ── state + rendering ─────────────────────────────────────────────────────
var state: HomeState = {
  suppressRender: false,
  // First-paint gate: stays false until prefs + the boot fetches settle, so
  // the surface shows one loader and then one real paint (never an empty or
  // "—"-filled pass that re-renders a beat later).
  ready: false,
  loaded: false, sessions: [], targets: {}, nearMargins: {}, similarityTrajectory: null,
  // The last session-list load failed; the list says so with Try again.
  listFailed: false, practiceRecords: [],
  // Bumped by every loadSessions() so an older sessions / trajectory request
  // (one from before a delete, say) cannot overwrite the newer lists.
  sessionLoadEpoch: 0,
  // Latest warm refresh owns suppressRender and the final reconciliation.
  // Older overlapping activations may finish, but cannot release the paint
  // gate or probe against stale state after a newer visit began.
  refreshEpoch: 0,
  // Cold first paint never guesses saved units. A failed or wedged
  // preference request keeps content gated and shows a recoverable message.
  prefsError: null,
  coldLoadEpoch: 0,
  // Snapshot the loaded display preference instead of consulting the store
  // during DOM construction. Activation synchronizes this before every real
  // paint, so a cold or warm Home visit cannot render the default Hz unit one
  // tick before persisted preferences settle.
  resonanceUnit: "dispersion_hz",
  paintedResonanceUnit: null,
  // Practice-linked jobs probed via GET /jobs/{id}: sessionId →
  // "probing" | "analyzing" | "done" | "gone". Distinguishes "the full
  // analysis is still running" (render an Analyzing pill + count it) from
  // a dangling session_id (deleted/failed → plain row, as before).
  practiceWatch: {},
  // Last failed delete or cancel, a notice above the list.
  actionError: null,
  // The pending delete whose Undo bar stands in the list, and the list position it stands at.
  undoSlot: null,
  // Failed analyses the server keeps (GET /sessions `errored`), shown as rows.
  errored: [],
  // Job id -> true while its Try again request is in flight, and the reason
  // a refused Try again could not start.
  retryBusy: {}, retryErrors: {},
  // Failures this visit learned about, until their row has been on screen:
  // "offscreen" ones get a Notice.
  failureSeen: {},
  // A failure to name in the next live-region announcement.
  announce: null,
  // Transient per-visit expansion of practice days (cluster key -> true).
  expandedClusters: {},
  // The trend's Metric and Range for this visit.
  progressView: { field: "f0", range: "all" },
  // The session plan the Next card offers, and the goal profile's name and reference ranges.
  plan: null, profile: null,
};

function syncHomePrefs(prefsState: Preferences | null) {
  var resolved = prefsState && prefsState.display
    ? prefsState.display.resonance_unit : null;
  if (resolved !== "vtl_cm") resolved = "dispersion_hz";
  // No change signal needed: any unit change is observable as
  // state.paintedResonanceUnit !== state.resonanceUnit until the next
  // content paint records it.
  state.resonanceUnit = resolved;
}

function loadPractice() {
  return application.listPracticeRecords()
    .then(function (data) {
      // Rows behind the undo bar stay hidden until their delete is sent.
      state.practiceRecords = (data.items || []).filter(function (r) { return !pendingDeletes.isPending("practice:" + r.id); });
      render();
    })
    // Keep the cached rows on any failure — Practice promises "View it on
    // Home", so a transient 5xx must not blank saved sessions out of the
    // merged list (the old !ok branch replaced them with [] unlogged).
    .catch(function (err) { console.warn("Practice records load failed; keeping the cached list.", err); });
}

// Live SSE follows keyed by session id, so a follow can be closed when its
// practice record leaves the stream (deleted) instead of lingering.
var practiceWatchers: Record<string, Subscription> = {};

// Resolve every unresolved practice session_id in the merged stream: probe
// the job once, and if its analysis is still running, mark it analyzing +
// follow its SSE to completion (then reload both lists so the row links
// up). A job the server doesn't know (or that failed) is marked gone and
// renders as before; CONNECTIVITY failures (probe network error, reconnect
// cap) clear the bookkeeping instead, so the next refresh retries rather
// than freezing the row unlinked forever. Runs after each refresh;
// already-resolved ids are skipped.
function probePendingAnalyses() {

  var pending: Record<string, boolean> = {};
  M.mergedActivity(state.sessions, state.practiceRecords).forEach(function (entry) {
    if (entry.kind === "practice" && entry.pendingSessionId) pending[entry.pendingSessionId] = true;
  });
  // Ids no longer in the stream (record deleted, or the row linked up):
  // close the follow and drop the bookkeeping.
  Object.keys(practiceWatchers).forEach(function (id) {
    if (pending[id]) return;
    practiceWatchers[id].close();
    delete practiceWatchers[id];
    delete state.practiceWatch[id];
  });
  Object.keys(pending).forEach(function (id) {
    if (state.practiceWatch[id]) return;
    state.practiceWatch[id] = "probing";
    application.getJob(id)
      .catch((error: unknown) => { if (error instanceof ApplicationError && error.status === 404) return null; throw error; })
      .then(function (job) {
        if (!job || job.status === "error") {
          // probing -> gone is invisible (neither renders a pill or joins
          // the header count) — bookkeeping only, no repaint. Repainting
          // here made every dangling practice link rebuild the whole page
          // once per probe right after the first paint.
          state.practiceWatch[id] = "gone";
          return;
        }
        if (job.status === "done") {
          // Finished between refreshes — pull the lists so the row links.
          state.practiceWatch[id] = "done";
          loadSessions();
          return;
        }
        state.practiceWatch[id] = "analyzing";
        render();
        var watcher = application.watchJob(id, event => {
          if (event.type === "done") {
            delete practiceWatchers[id];
            state.practiceWatch[id] = "done";
            refresh(); // both lists together, one repaint — the row links up
          } else if (event.type === "error") {
            delete practiceWatchers[id];
            if (event.error.code === "CONNECTION_LOST") {
              // Lost the stream, but the job may still be running — let
              // the next refresh probe it again.
              delete state.practiceWatch[id];
            } else {
              state.practiceWatch[id] = "gone";
            }
            render();
          }
        });
        if (watcher) practiceWatchers[id] = watcher;
      })
      .catch(function (err) {
        console.warn("Home: probing practice job " + id + " failed; will retry.", err);
        // probing was invisible, so clearing it needs no repaint either.
        delete state.practiceWatch[id]; // network hiccup — retry next refresh
      });
  });
}

function getMain() {
  var main = view.querySelector<HTMLElement>("main.va-home");
  if (!main) {
    while (view.firstChild) view.removeChild(view.firstChild);
    main = el("main", { class: "va-home max-w-[1180px] mx-auto px-6" });
    view.appendChild(main);
  }
  return main;
}

// A persistent, visually-hidden polite live region for the Recordings list.
// It's a sibling of <main> (paint() tears down and rebuilds the list's
// rows every refresh), so it survives the rebuild — a live region only
// announces when its OWN text mutates while it stays in the DOM. The list
// container itself carries no aria-live: row-by-row re-renders would flood a
// screen reader. updateRecordingsStatus() sets this element's text.
function ensureRecordingsStatus() {
  var status = view.querySelector("#recordings-status");
  if (!status) {
    status = el("p", { class: "sr-only", attrs: {
      id: "recordings-status",
      role: "status",
      "aria-live": "polite",
    } });
    view.appendChild(status);
  }
  return status;
}

// Announce the list's size + freshness after it re-renders. `count` is the
// full library size (in-flight uploads + merged activity items). Pure string
// shaping lives in home-logic.ts recordingsStatus (node-tested).
function updateRecordingsStatus(count: number) {
  var failure = state.announce ? state.announce + " " : "";
  state.announce = null;
  ensureRecordingsStatus().textContent =
    failure + HL.recordingsStatus(count, new Date());
}

// Until the first load settles, Home shows a skeleton in its sections' shapes; a failed
// preferences read replaces it with the recovery message.
function renderLoader(main: HTMLElement) {
  while (main.firstChild) main.removeChild(main.firstChild);
  if (state.prefsError === null) {
    main.appendChild(skeleton({ shapes: ["standing", "standing", "standing", "chart", "row", "row"] }));
    return;
  }
  // Fill the viewport below the header and centre the message both ways.
  main.appendChild(el("div", {
    attrs: { role: "alert", "aria-label": "Preferences unavailable" },
    style: "min-height:calc(100vh - 8rem);display:flex;flex-direction:column;gap:16px;"
      + "align-items:center;justify-content:center;text-align:center",
    children: [
      el("p", { style: "color:var(--fog-2);font-size:.72rem;letter-spacing:.14em;"
        + "text-transform:uppercase", text: "Preferences unavailable" }),
      el("p", { style: "max-width:30rem;color:var(--fog-2);font-size:.86rem",
        text: state.prefsError }),
      el("button", {
        class: "btn-ghost rounded-lg px-4 h-10 text-sm",
        attrs: { type: "button" },
        text: "Reload and try again",
        on: { click: function () { window.location.reload(); } },
      }),
    ],
  }));
}

function render() {
  // Suppressed during a warm-revisit refresh() so the per-fetch renders don't
  // each rebuild the DOM (see refresh()). A user action that must show at
  // once, such as a delete, calls paint() directly.
  if (state.suppressRender) return;
  paint();
}

function paint() {
  var main = getMain();
  // Hold the loader until the first load settles (state.ready), then content.
  if (!state.ready) { renderLoader(main); return; }
  // A repaint moves the Undo bar into the new list; focus that was on it stays there.
  var active = document.activeElement as HTMLElement | null;
  var onBar = active && active.closest(".va-undo") ? active : null;
  var held = !!onBar && onBar.closest(".va-undo")!.hasAttribute("data-held");
  // Home's one layout: headline and standings, what to do next, the trend, recordings and practice.
  while (main.firstChild) main.removeChild(main.firstChild);
  [renderHeadline(), renderNext(), renderTrend(), renderRecordings()].forEach(function (node) {
    if (node) main.appendChild(node);
  });
  if (state.sessions.length) main.appendChild(referencesSwitch(homeCodingOn(), "foot"));
  if (onBar && onBar.isConnected && document.activeElement !== onBar) {
    if (held) onBar.focus(); else pendingDeletes.focusUndo();
  }
  if (trackFailureVisibility()) { paint(); return; }
  state.paintedResonanceUnit = state.resonanceUnit;
  // The entrance animation (.reveal rise, LED sweep) belongs to the FIRST
  // content paint only — the stylesheet suppresses it once the view is
  // marked settled, so later repaints swap the DOM in place instead of
  // fading the whole page back in (which read as a reload). The mark waits
  // out the animation itself (0.6s reveal; the LED sweep's staggered
  // transitions run ~0.9s) — flipping the class early would cancel it.
  if (!view.classList.contains("settled")) {
    setTimeout(function () { view.classList.add("settled"); }, 1000);
  }
}

// True when the surface already shows real content (not the loader / empty).
function homeHasContent() {
  var main = view.querySelector<HTMLElement>("main.va-home");
  return !!(main && main.children.length && !main.querySelector(":scope > .va-skeleton"));
}

// A cheap signature of the fetch-derived state refresh() can change, so a warm
// revisit can skip repainting when the background fetches returned nothing new.
// Transient view-state (actionError, expandedClusters, progressView) is excluded
// on purpose — it changes only via user actions that already render(), and
// activate() forces a repaint when a per-visit reset clears one of them.
function dataSig() {
  return [
    state.sessions.length,
    (state.sessions[0] || {}).id,
    state.practiceRecords.length,
    Array.from(uploadQueue.jobs, function (entry) { return entry[0] + ":" + entry[1].status; }).join(","),
    state.listFailed,
    JSON.stringify(state.practiceWatch),
    state.errored.map(function (job) { return job.id; }).join(","),
    (uploadQueue.finishedBatch() || { id: 0 }).id,
    JSON.stringify(state.targets),
    JSON.stringify(state.similarityTrajectory),
    JSON.stringify(state.plan),
    JSON.stringify(state.profile),
  ].join("|");
}

// Quiet background refresh for a warm revisit: the content from the last visit
// stays on screen, the per-fetch render() calls are suppressed, and we repaint
// exactly once — and only if the data actually changed. Without this a revisit
// fired four renders (cache + one per fetch, each resolving a frame apart), so
// rAF can't coalesce them — they rebuilt the DOM (and the trend chart) four
// times: the flicker the user saw as "loading twice" on every return to Home.
function refresh() {
  var before = dataSig();
  var refreshEpoch = ++state.refreshEpoch;
  state.suppressRender = true;
  var sessionsLoaded = loadSessions();
  loadHomeExtras(recorded(sessionsLoaded), showExtra);
  return Promise.allSettled([sessionsLoaded, loadPractice()]).then(function () {
    if (refreshEpoch !== state.refreshEpoch) return;
    state.suppressRender = false;
    if (dataSig() !== before) render();
    probePendingAnalyses();
  });
}

// ── data ──────────────────────────────────────────────────────────────────
function loadSessions() {
  var requestEpoch = ++state.sessionLoadEpoch;
  // Similarity is an optional enrichment. Start it with the core request but
  // never make the session library's first paint or refresh wait for it.
  application.similarityTrajectory().then(function (trajectory) {
    if (requestEpoch !== state.sessionLoadEpoch) return;
    
    // Repaint only when the chart's input actually changed: the common case
    // (similarity extra not installed -> an empty payload replacing an
    // empty payload) would otherwise rebuild the whole Home layout on
    // every cold visit for nothing.
    var hadSeries = M.similaritySeries(state.similarityTrajectory).length >= 2;
    state.similarityTrajectory = trajectory;
    if (hadSeries || M.similaritySeries(trajectory).length >= 2) render();
  }).catch(function (err) {
    console.warn("Home: failed to load similarity trajectory", err);
  });
  return application.listSessions().then(function (payload) {
    if (requestEpoch !== state.sessionLoadEpoch) return;
    state.sessions = (payload.items || []).filter(function (s) { return !pendingDeletes.isPending("session:" + s.id); });
    state.targets = payload.targets || {};
    var listed = (payload.errored || []) as unknown as J.FailedJob[];
    var errored = listed.filter(function (job) { return !pendingDeletes.isPending("session:" + job.id); });
    // A failure that appears after the first load is news for this visit (it
    // failed in another tab, or while Home was not shown).
    if (state.loaded) {
      var known: Record<string, boolean> = {};
      state.errored.forEach(function (job) { known[job.id] = true; });
      errored.forEach(function (job) {
        if (!known[job.id] && !(job.id in state.failureSeen)) noteFailure(job.id, F.displayName(job));
      });
    }
    state.errored = errored;
    uploadQueue.adoptServerFailures(listed.map(function (job) { return job.id; }));
    state.nearMargins = payload.near_margins || {};
    state.listFailed = false;
  }).catch(function (err) {
    // The cached list stays; the list says it didn't load, with Try again.
    console.warn("Home: failed to load sessions", err);
    if (requestEpoch === state.sessionLoadEpoch) state.listFailed = true;
  }).then(function () {
    if (requestEpoch !== state.sessionLoadEpoch) return;
    state.loaded = true;
    render();
  });
}

// Repaints only when an extra changed, so a warm revisit with the same plan does not rebuild Home.
function showExtra<K extends keyof HomeExtras>(key: K, value: HomeExtras[K]) {
  if (JSON.stringify(state[key]) === JSON.stringify(value)) return;
  state[key] = value as (typeof state)[K];
  render();
}

// Settles true when the recordings loaded and there is at least one.
function recorded(sessionsLoaded: Promise<unknown>) {
  return Promise.allSettled([sessionsLoaded]).then(function () { return state.sessions.length > 0; });
}

// ── multi-file upload + background queue + live refresh ────────────────────
// Holds the runtime download's notice above the page, outside the content
// that each render rebuilds.
function runtimeNoticeHost() {
  var host = view.querySelector<HTMLElement>("#home-runtime-notice");
  if (!host) {
    host = el("div", { class: "max-w-[1180px] mx-auto px-6", attrs: { id: "home-runtime-notice" } });
    view.insertBefore(host, getMain());
  }
  return host;
}

// The first analysis on a device downloads the analysis runtime, so an upload asks first.
function uploadFiles(files: FileList | File[]) {
  void uploadQueue.upload(files, function () { return homeRuntimeAgreed(); });
}

// Records a failure this visit learned about, so the list names it once and,
// if its row is not on screen, a Notice points at it. A failure in a batch is
// left to the batch's summary.
function noteFailure(id: string, name: string) {
  if (uploadQueue.inBatch(id)) return;
  state.failureSeen[id] = "pending";
  state.announce = name + " couldn't be analyzed.";
}

// The upload queue reports each change of the page's uploads and retries:
// progress patches its row, a finished job reloads the lists (it is now a
// Ready recording, or the server lists the failure itself).
uploadQueue.subscribe(function (event) {
  if (event.type === "progress") {
    // Patch only this row; full render() is the fallback when it isn't on
    // screen. Stops the whole surface rebuilding several times/sec per
    // upload — the M8 SSE-progress hot path.
    if (!patchJob(getMain(), event.id)) render();
    return;
  }
  if (event.type === "failed") noteFailure(event.id, event.filename);
  if (event.type === "retried") {
    state.errored = state.errored.filter(function (job) { return job.id !== event.id; });
    delete state.failureSeen[event.id];
  }
  render();
  if (event.type === "done") loadSessions();
});

// ── activation ─────────────────────────────────────────────────────────────
function activate() {
  showLegacyGoalNotice(view, getMain());
  syncHomePrefs(P && P.get ? P.get() : null);
  // Capture whether either per-visit reset actually clears something the DOM
  // is still showing: the warm path below skips the per-fetch repaint, so a
  // reset that changed the view (but not the fetched data) must force one — or
  // a stale banner / expanded list would survive the revisit.
  var resetChanged = state.actionError !== null
    || Object.keys(state.expandedClusters).length > 0;
  state.actionError = null; // a stale failure banner shouldn't outlive the visit
  state.expandedClusters = {}; // each visit opens with sessions collapsed
  if (state.ready) {
    // Warm revisit: last visit's content is still in the DOM, so leave it on
    // screen (repaint only if it's missing/stale, or a reset above just
    // cleared something visible), then refresh quietly and repaint once — and
    // only if the data actually changed. This is what stops the
    // return-to-Home flicker.
    if (!homeHasContent() || resetChanged
        || state.paintedResonanceUnit !== state.resonanceUnit) render();
    refresh();
    return;
  }
  // First visit: hold the loader until prefs (the display unit) settle, then paint the real content exactly once. Other boot
  // requests share a safety timeout. Preferences remain a hard gate: a
  // failed/wedged read shows a recoverable error rather than guessing the
  // saved unit and flashing different content later.
  state.prefsError = null; // a fresh activation is a fresh retry, not a dead end
  render(); // loader
  var coldEpoch = ++state.coldLoadEpoch;
  var revealed = false;
  function reveal() {
    if (revealed) return;
    revealed = true;
    state.ready = true;
    if (isHomeActive()) render();
    probePendingAnalyses();
  }
  var prefs = P && P.load
    ? P.load().then(function (loaded) {
        if (coldEpoch !== state.coldLoadEpoch) return;
        syncHomePrefs(loaded);
      })
    : Promise.resolve();
  var bootSessions = loadSessions();
  loadHomeExtras(recorded(bootSessions), showExtra);
  var bootFetches = Promise.allSettled([bootSessions, loadPractice()]);
  var bootReady = Promise.race([
    bootFetches,
    new Promise(function (resolve) { setTimeout(resolve, 4000); }),
  ]);
  var prefsTimer = setTimeout(function () {
    if (coldEpoch !== state.coldLoadEpoch || state.ready) return;
    state.prefsError = PREFS_UNAVAILABLE_COPY;
    if (isHomeActive()) render();
  }, 10000);
  // Two-arm then: the rejection arm handles ONLY the prefs read failing. A
  // trailing .catch also swallowed throws from reveal()/render() and
  // re-rendered them as a prefs error — hiding the real failure behind a
  // second doomed paint.
  prefs.then(
    function () {
      if (coldEpoch !== state.coldLoadEpoch) return;
      clearTimeout(prefsTimer);
      state.prefsError = null;
      return bootReady.then(reveal);
    },
    function () {
      if (coldEpoch !== state.coldLoadEpoch) return;
      clearTimeout(prefsTimer);
      state.prefsError = PREFS_UNAVAILABLE_COPY;
      if (isHomeActive()) render();
    }
  );
}

function isHomeActive() {
  var hash = (window.location.hash || "").replace(/^#/, "");
  return hash === "" || hash === "home";
}

window.addEventListener("hashchange", function () {
  if (isHomeActive()) activate();
});
queueMicrotask(() => { if (isHomeActive()) activate(); });

// Re-render when the preferences change, e.g. after Settings updates targets or the unit.
function onPrefsChange() {
  syncHomePrefs(P && P.get ? P.get() : null);
  if (isHomeActive()) render();
}
// Covers the preferences store and the global gender-coding default.
genderPrefs.subscribe(onPrefsChange);

// reload() is the coalesced refresh(): BOTH lists reload together (a
// practice row's linked/analyzing state derives from sessions AND practice
// records, so half-fresh inputs painted the stale "no Open in Studio"
// card), the per-fetch renders are suppressed, and the surface repaints at
// most once — only when the data signature actually changed.
export const home = {
  activate: activate,
  reload: refresh,
};

// Test hook (same pattern as practice.ts' practiceTestHooks) for the jsdom harness. Not part of
// the surface's public contract.
export const homeTestHooks = {
  state: state,
  render: render,
};
