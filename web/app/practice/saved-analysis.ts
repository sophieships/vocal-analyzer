/*
 * The saved take's analysis, followed from the Practice screen: after a linked Save a notice
 * tracks the analysis to its terminal state, and a take started while it runs says it waits for
 * the worker.
 */
import { application } from '../application/bootstrap';
import { ApplicationError, type Contracts } from '../application/contracts';
import { notice, setNoticeProgress } from '../components/notice';
import { jobStepText } from '../studio/studio-notices';
import { studioLibrary } from '../studio/studio-library';
import { uploadQueue } from '../upload-queue';
import type { PracticeUI } from './types';

// Saved-analysis watcher lifecycle. Only one take's analysis is followed at
// a time (this surface shows a single saved-take notice), so a new Save stops
// reading the prior take's events and bumps a generation token that neuters any
// callback — or in-flight probe — a superseded watcher has already scheduled.
// Without this, take A's watcher/probe could resolve late and overwrite take
// B's notice.
var savedAnalysisWatcher: { close(): void } | null = null;
var savedAnalysisToken = 0;
// True from a linked Save until its analysis reaches a terminal state.
var savedAnalysisRunning = false;
// In the browser build one acoustic worker serves both analysis and live
// capture, and a live take is granted the worker only when the running
// analysis finishes; the native server runs the two independently. Null
// until the first linked Save reads the application's capabilities.
var liveWaitsForAnalysis: boolean | null = null;

// A take started while a saved take is being analyzed waits for the worker;
// say so in the startup status instead of leaving "Requesting microphone…"
// on screen for the length of the analysis.
export function startupStatus(msg: string) {
  return savedAnalysisRunning && liveWaitsForAnalysis
    ? msg + " The take will start when the running analysis finishes."
    : msg;
}

// Ceiling for the post-exhaustion probe so a hung GET /jobs/{id} can't pin
// the notice on "checking…" indefinitely; it is user-facing, so it must land.
var SAVED_ANALYSIS_PROBE_TIMEOUT_MS = 10000;

function refreshSavedAnalysisLists() {
  // The take is now a done session: tell the library, which lists it. A failure is logged and
  // must not bubble into the probe chain and replace the just-set terminal notice.
  try {
    if (studioLibrary) studioLibrary.refresh();
  } catch (err) {
    console.warn("Practice saved-analysis Recordings refresh failed", err);
  }
}

// The saved take's notice at the top of Practice's content column: one notice for this subject,
// updated in place while the analysis runs and replaced by its outcome. It stays until the person
// dismisses it or presses Start, and never takes focus; a replacement keeps focus on its action.
var shownNotice: HTMLElement | null = null;

function putNotice(ui: PracticeUI, node: HTMLElement | null) {
  var hadFocus = !!shownNotice && shownNotice.contains(document.activeElement);
  shownNotice?.remove();
  shownNotice = node;
  if (!node) return;
  ui.noticeSlot.prepend(node);
  if (hadFocus) node.querySelector<HTMLElement>('.va-notice__actions button')?.focus();
}

/** Takes the saved take's notice off the page (Start, Dismiss); its analysis is still followed. */
export function dismissSavedNotice() {
  shownNotice?.remove();
  shownNotice = null;
}

function openRecordings(route: string) {
  return { label: "Open in Recordings", onPress: () => { window.location.hash = route; } };
}

var dismiss = { label: "Dismiss", kind: "quiet" as const, onPress: dismissSavedNotice };

// The saved take's notice for the follow whose generation is `token`; once a newer Save claims a
// generation, or the person dismissed it, its calls change nothing on screen.
function savedNote(ui: PracticeUI, token: number, jobId: string) {
  function current() {
    return token === savedAnalysisToken;
  }
  var node: HTMLElement | null = null;
  var fraction = 0;
  function show(next: HTMLElement) {
    // Dismissed (or Start pressed): the follow goes on without a notice.
    if (node && node !== shownNotice) return;
    node = next;
    putNotice(ui, next);
  }
  function progress(caption: string) {
    if (node && node === shownNotice && node.classList.contains("va-notice--progress")) {
      setNoticeProgress(node, fraction, caption);
      return;
    }
    // Recordings lists the take from Save; its row opens the take's panel until the reading is ready.
    show(notice({ kind: "progress", title: "Analyzing your take", caption, fraction,
      actions: [openRecordings("recordings/" + jobId), dismiss] }));
  }
  // The terminal notices (ready, failed, needs refresh, gone) end the follow.
  // A progress event read before the terminal state but delivered after it
  // (the browser build publishes each store change without ordering) must
  // not replace the terminal notice.
  var settled = false;
  function settle() {
    if (!current()) return false;
    settled = true;
    savedAnalysisRunning = false;
    return true;
  }
  function showProgress(update: Pick<Contracts['JobProgress'], 'phase' | 'fraction'>) {
    if (!current() || settled) return;
    fraction = update.fraction;
    progress(jobStepText(update.phase));
  }
  function showChecking() {
    if (!current() || settled) return;
    progress("Checking how the analysis is going…");
  }
  function showReady() {
    if (!settle()) return;
    show(notice({ kind: "finished", title: "The full reading is ready",
      actions: [{ label: "Open", onPress: () => { window.location.hash = "recordings/" + jobId; } }, dismiss] }));
    refreshSavedAnalysisLists();
  }
  function showFailed() {
    if (!settle()) return;
    show(notice({ kind: "error", title: "The full analysis failed", caption: "Your practice summary is saved.",
      actions: [openRecordings("recordings"), dismiss] }));
  }
  function showNeedsRefresh() {
    if (!settle()) return;
    show(notice({ kind: "warning", title: "Couldn't check the full analysis",
      caption: "Your practice summary is saved. After a reload, Recordings lists the take once its analysis ends.",
      actions: [openRecordings("recordings"), dismiss] }));
  }
  function showGone() {
    if (!settle()) return;
    show(notice({ kind: "warning", title: "The full analysis is no longer available",
      caption: "Your practice summary is saved.", actions: [dismiss] }));
  }
  return { current, showProgress, showChecking, showReady, showFailed, showNeedsRefresh, showGone };
}

function probeAfterExhaustion(jobId: string, note: ReturnType<typeof savedNote>) {
  if (!note.current()) return;
  note.showChecking();
  // Time-bound the probe: a hung request must resolve to a terminal notice
  // rather than leaving "checking…" on screen forever. AbortError lands in
  // the catch below, which degrades to the refresh hint.
  let timer: ReturnType<typeof setTimeout>;
  const timeout = new Promise<never>((_resolve, reject) => {
    timer = setTimeout(() => reject(new Error("Saved analysis probe timed out")), SAVED_ANALYSIS_PROBE_TIMEOUT_MS);
  });
  Promise.race([application.getJob(jobId), timeout])
    .then(job => {
      if (job.status === "done") note.showReady();
      else if (job.status === "error") note.showFailed();
      else note.showNeedsRefresh();
    })
    .catch((error: unknown) => {
      if (!note.current()) return;
      if (error instanceof ApplicationError && error.status === 404) { note.showGone(); return; }
      console.warn("Practice saved-analysis probe failed", error);
      note.showNeedsRefresh();
    })
    .finally(() => clearTimeout(timer));
}

// After a linked Save, follow the analysis to its terminal state, so a failed
// analysis is never presented as eternally "running". The upload queue's
// watcher (capped reconnects) follows it, the same as an upload.
export function watchSavedAnalysis(ui: PracticeUI, jobId: string, name: string) {
  // Supersede the prior take: stop reading its events and claim a fresh
  // generation; the queue still follows it for Recordings. Any callback the old watcher/probe already queued sees a
  // stale token and no-ops instead of clobbering this take's notice.
  if (savedAnalysisWatcher) savedAnalysisWatcher.close();
  savedAnalysisWatcher = null;
  savedAnalysisToken += 1;
  var token = savedAnalysisToken;
  savedAnalysisRunning = true;
  if (liveWaitsForAnalysis === null) {
    application.getCapabilities().then(caps => {
      liveWaitsForAnalysis = caps.environment === "browser";
    }, (error: unknown) => {
      console.warn("Practice could not read the application capabilities", error);
    });
  }
  const note = savedNote(ui, token, jobId);
  note.showProgress({ phase: "queued", fraction: 0 });

  // Recordings lists the take while it runs: the page's upload queue follows the job, on the one
  // event stream for it, and this notice reads the queue's events.
  const stop = uploadQueue.subscribe(event => {
    if (event.type === "changed" || event.id !== jobId) return;
    const entry = uploadQueue.jobs.get(jobId);
    if (event.type === "progress") {
      if (entry) note.showProgress({ phase: entry.phase ?? "analyzing", fraction: entry.fraction ?? 0 });
      return;
    }
    if (event.type === "done") note.showReady();
    else if (event.type === "failed") {
      // The stream ran out of reconnects: ask for the job's status once.
      if (entry?.code === "CONNECTION_LOST") probeAfterExhaustion(jobId, note);
      else {
        // Keep the server's diagnostic rather than dropping it behind the generic notice.
        console.warn("Practice saved-analysis failed", entry?.code, entry?.message);
        note.showFailed();
      }
    }
  });
  savedAnalysisWatcher = { close: stop };
  try {
    uploadQueue.adopt(jobId, name);
  } catch (error) {
    console.warn("Practice saved-analysis watcher could not attach", error);
    note.showNeedsRefresh();
  }

}
