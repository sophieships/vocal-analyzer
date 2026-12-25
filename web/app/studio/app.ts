import { createPlayback } from './playback';
import { studio } from './studio';
import { studioLibrary } from './studio-library';
import { compare } from './compare';
import * as compareLogic from './compare-logic';
import { recordingOf } from './reading';
import { isReference } from './recording-reference';
import { leaveLibrary } from './library-scroll';
import { studioPages } from './studio-page';
import { shell } from '../shell';
import { prefs } from '../prefs';
import { BenchmarkDashboard } from '../benchmarks';
import { uploadQueue } from '../upload-queue';
import { registerPackageWorker } from '../packages/register';
import { errorMessage } from '../shared/dom-helpers';
import { application } from '../application/bootstrap';
import { applicationMode } from '../application/mode';
import { collectSettingsObject, getRealtimeConfig } from './realtime-config';
import { jobProgressText, readingSkeleton, studioNotices } from './studio-notices';
import { pendingReading } from './pending-reading';
import { createReportStandIn } from './report-stand-in';
import { compareFlow } from './compare-flow';
import { ROUTES, focusRenderedRoute, parseRoute, requestRouteFocus } from './routes';
import { studioIntake } from './file-intake';
import type { AnalysisReport } from '../application/contracts';
import { pendingDeletes } from '../pending-deletes';
import { createSessionDeletes } from './session-deletes';
import { erroredRetry } from './errored-retry';
import { forgetTake } from '../practice-take-log';
import { showLegacyGoalNotice } from '../goal-notice';
import { captureSheetsForNavigation } from '../components/sheet';
import { transcriptEdits } from './transcript-edits';
import * as bands from './presented-for';
import { isSample } from '../adapters/sample-recording';
import {
  followedJob,
  openId,
  readingMachine,
  shows,
  type Reading,
  type ReadingEvent,
} from './reading-machine';

function element<T extends HTMLElement>(id: string): T {
  const found = document.getElementById(id);
  if (!found) throw new Error(`Missing application element: ${id}`);
  return found as T;
}
/**
 * Main application — wires upload, analysis, audio playback, timeline,
 * and summary together. What Recordings shows is reading-machine.ts's state; this file draws it.
 */

const noticeSlot = element<HTMLElement>('studio-notices');
const notices = studioNotices(noticeSlot, {
  retry: (jobId, name) => {
    void retryErroredJob(jobId, name);
  },
  remove: (jobId, name) => deletes.deferred(jobId, { errored: true, name }),
  cancel() {
    const jobId = followedJob(reading.get());
    if (!jobId) return;
    notices.setCancelBusy(true);
    void application
      .cancelJob(jobId)
      .catch((error) => notices.problem("Couldn't cancel the analysis", errorMessage(error)))
      .finally(() => notices.setCancelBusy(false));
  },
});
// The browser build runs the analysis in this page, so it can stop one; the server build cannot.
const cancellable = applicationMode === 'browser';
const mainContent = element<HTMLElement>('main-content');
const dashboardMain = element<HTMLElement>('dashboard-main');
const dashboard = element<HTMLElement>('dashboard');
const onRecordings = () => parseRoute().route === 'recordings';
const studioPage = studioPages(dashboard, element('studio-library'), onRecordings);

const playback = createPlayback({
  player: element('studio-player'),
  timeline: element('timeline-container'),
  transcript: element('transcript-card'),
  problem: (title, detail) => notices.problem(title, detail),
  // Space and the arrows act on the open reading while Recordings shows.
  isActive: () => onRecordings() && ['open', 'reanalyzing'].includes(reading.get().kind),
});
const edits = transcriptEdits({
  rows: playback.transcript,
  problem: notices.problem,
  put: (id, words) => application.putSessionTranscript(id, words),
  reanalyze: reanalyzeOpen,
});
playback.transcript.editing.onRerun((shown) => studio.hideReanalyze(shown));
const routeEvents = new window.AbortController();
window.addEventListener('pagehide', (event) => {
  if (!event.persisted) {
    routeEvents.abort();
    playback.release();
    comparison.releaseAudio();
    if ('dispose' in application && typeof application.dispose === 'function')
      application.dispose();
  }
});

// The open recording's name, for the notices about it.
let shownName = 'the recording';
// Set when the library opened the reading on a phone: the header's Back takes the focus after the render.
let focusBackAfterRender = false;

const nameOf = (id: string) => studioLibrary.labelOf(id) || 'this recording';

const dispatch = (event: ReadingEvent) => reading.dispatch(event);
// An upload, a retry or an older entry's Re-analyze replaces the open reading: the library
// follows the job and opens its recording when it finishes.
function follow(jobId: string, name: string) {
  dispatch({ type: 'close' });
  dispatch({ type: 'follow', jobId, name });
}

function reanalyzeOpen() {
  const id = openId(reading.get());
  if (id) dispatch({ type: 'reanalyze', id });
}

if (studioLibrary) {
  studioLibrary.init({
    onSelect: (sessionId) => {
      leaveLibrary(sessionId);
      openSession(sessionId);
    },
    // Opening the latest would drop the upload or retry the library follows.
    onOpenLatest: (id) => {
      if (reading.get().kind !== 'following') navigate('recordings/' + id, true);
    },
    onDelete: (sessionIds) => void deletes.now(sessionIds),
    onProblem: notices.problem,
    onReference: compare.markReference,
    onReanalyze: (sessionId) => void rerunRow(sessionId),
    onRetry: (jobId) => {
      void retryErroredJob(jobId);
    },
    onRetryBatch: (jobs) => intake.tryAgain(jobs),
    onCompare: (aId, bId) => {
      const target = compareLogic.compareArg(aId, bId);
      leaveLibrary(target.slice('recordings/'.length));
      window.location.hash = target;
    },
    onUpload: () => triggerUpload(),
    onCancel: cancellable
      ? (jobId) => {
          application
            .cancelJob(jobId)
            .catch((error) => notices.problem("Couldn't cancel the analysis", errorMessage(error)));
        }
      : undefined,
  });
}

// A row's Re-analyze, on an entry an older version saved: its new analysis opens when it finishes.
async function rerunRow(sessionId: string) {
  if (!(await runtimeAgreed())) return;
  const name = studioLibrary.labelOf(sessionId) || shownName;
  try {
    const data = await application.rerunSession(sessionId, await collectSettingsObject());
    follow(data.job_id, name);
  } catch (err) {
    notices.problem("Couldn't re-analyze " + name, errorMessage(err));
  }
}

const intake = studioIntake({
  parts: {
    button: element('upload-btn'),
    input: element<HTMLInputElement>('file-input'),
    overlay: element('drop-overlay'),
  },
  notices,
  cancellable,
  shownRoute: () => parseRoute().route,
  navigate,
  close: () => dispatch({ type: 'close' }),
  follow,
});
const { runtimeAgreed, open: triggerUpload } = intake;
const retryErroredJob = erroredRetry({
  notices,
  library: studioLibrary,
  runtimeAgreed,
  cancellable,
  follow,
});

const reportStandIn = createReportStandIn(dashboardMain);
// A Practice take still analyzing opens its panel, which becomes the reading when it finishes.
const pending = pendingReading({
  show: (node) => reportStandIn.show(node),
  retry: retryErroredJob,
});
function chooseSecond(id: string) {
  closeReading();
  studioLibrary.chooseSecond(id);
}

const comparison = compareFlow({
  notices,
  reportStandIn,
  close: closeComparison,
  reference: studioLibrary.reference,
  chooseSecond,
});
const deletes = createSessionDeletes({
  application,
  forgetTake,
  pendingDeletes,
  library: studioLibrary,
  notices,
  // A delete refused while another page shows leaves that page alone.
  openSession: (id) => {
    if (onRecordings()) openSession(id);
  },
  isOpen: (id) => shows(reading.get(), id),
  deleted: (id) => dispatch({ type: 'deleted', id }),
});

let renderedReading: AbortSignal | undefined;

function readingRendered(id: string, signal: AbortSignal) {
  if (signal.aborted) return;
  renderedReading = signal;
  focusRenderedRoute('recordings', id, dashboardMain);
}

// A re-analysis replaces its source recording. When it ends behind another page, Back still leads to
// the source's address, which then opens the recording that replaced it.
const replacedBehind = new Map<string, string>();

const reading = readingMachine({
  async pending(id) {
    await studioLibrary.activeJobs;
    return pending.has(id);
  },
  async getSession(id) {
    const presented = bands.presentedNow();
    const session = await application.getSession(id);
    bands.noteOpened(presented);
    return session;
  },
  sessionAudio: (id) => application.sessionAudio(id),
  view: {
    skeleton: (id) => {
      hideResults();
      reportStandIn.show(readingSkeleton(nameOf(id)));
    },
    clear: () => {
      hideResults();
      reportStandIn.show(null);
    },
    async render(id, session, signal) {
      // Opening the sample lists it, and the library beside the reading shows its row.
      if (isSample(id)) void studioLibrary.refresh();
      else edits.open(id, session.edited_transcript, signal);
      signal.addEventListener(
        'abort',
        () => {
          playback.detach();
          notices.clearReading();
        },
        { once: true }
      );
      reportStandIn.show(null);
      showRecording(session);
      // Presents the reading again when the goal or the bands change while it is open.
      bands.presentIfChanged(() => {
        if (!signal.aborted) dispatch({ type: 'reload' });
      });
      await renderResultPayload(session.result!);
      readingRendered(id, signal);
    },
    attach: (artifact, signal) => playback.attach(artifact, signal),
    unopened(id, error, again, close) {
      hideResults();
      reportStandIn.show(notices.unopened(error, nameOf(id), again, close));
      focusRenderedRoute('recordings', id, dashboardMain);
    },
    unanalyzed(id, session, signal) {
      hideResults();
      showRecording(session);
      signal.addEventListener('abort', () => notices.clearReading(), { once: true });
      reportStandIn.show(
        notices.unanalyzed(session.has_audio !== false, () => {
          if (isReference(id)) void studioLibrary.askDelete([id]);
          else deletes.deferred(id, { name: nameOf(id) });
        })
      );
      focusRenderedRoute('recordings', id, dashboardMain);
    },
    pending(id, signal, reopen) {
      hideResults();
      pending.show(id, signal, reopen);
      readingRendered(id, signal);
    },
    compare(a, b, signal, events) {
      hideResults();
      void comparison.open(a, b, signal, events).then(() => {
        if (!signal.aborted) focusRenderedRoute('recordings', argOf(reading.get()), dashboardMain);
      });
    },
  },
  words: edits,
  runtimeAgreed: () => runtimeAgreed(),
  rerun: async (id, words) =>
    (await application.rerunSession(id, await collectSettingsObject(), words)).job_id,
  jobs: uploadQueue,
  notices: {
    follow: (name, verb) =>
      notices.follow(name, jobProgressText({ phase: 'queued' }), { verb, cancellable }),
    step: (progress) => notices.step(progress),
    done: (node) => notices.done(node),
    failed: (jobId, error) => notices.failed(jobId, error),
    problem: (title, caption) => notices.problem(title, caption),
  },
  name: (id) => studioLibrary.labelOf(id) || shownName,
  // A job that ends while another page shows must not leave that page, where a take may be
  // recording: the reading closes behind it, and the library lists the finished recording.
  navigate(target, replace) {
    if (onRecordings()) return navigate(target, replace);
    const source = openId(reading.get());
    if (source) replacedBehind.set(source, target);
    closeReading();
  },
});

// The page follows the state: the library or the reading page, the open row marked, Re-analyze
// enabled once the open recording's audio is ready. The view effects above hide the reading in
// every state that does not draw it.
let lastOpen: string | null = null;
reading.subscribe((state) => {
  const library = state.kind === 'library' || state.kind === 'following';
  setStudioPage(library ? 'library' : 'report', library ? lastOpen : null);
  lastOpen = openId(state);
  studioLibrary.markOpen(library ? null : lastOpen);
  studio.setReanalyze(state.kind === 'open' && state.audio === 'ready');
  compare.setBusy(state.kind === 'comparing' && state.rerun !== null);
});

function setSummaryFallbackState(message: string) {
  const top = element<HTMLElement>('studio-top');
  if (!top) return;
  const placeholder = document.createElement('p');
  placeholder.textContent = message;
  placeholder.className = 'va-caption';
  placeholder.style.padding = '1.5rem 0';
  top.replaceChildren(placeholder);
  top.classList.remove('hidden');
}

export async function renderResultPayload(result: AnalysisReport) {
  mainContent.classList.remove('hidden');
  await new Promise((resolve) => requestAnimationFrame(resolve));

  const renderWarnings: string[] = [];
  try {
    studio.render(result);
    if (focusBackAfterRender) {
      focusBackAfterRender = false;
      shell.focusBack();
    }
  } catch (err) {
    setSummaryFallbackState('Summary unavailable: ' + errorMessage(err));
    renderWarnings.push('Summary unavailable: ' + errorMessage(err));
  }

  renderWarnings.push(...playback.show(result));

  const transcriptWarning = result.transcript_status?.message;
  if (transcriptWarning) renderWarnings.push(errorMessage(transcriptWarning));
  notices.missingParts(renderWarnings);
}

/** Names the loaded recording in the transport and the reading. */
function showRecording(data: Parameters<typeof recordingOf>[0]) {
  const recording = recordingOf(data);
  shownName = recording.name;
  studio.setRecording(recording);
}

// The route applyRoute last showed; null until the boot route is applied.
let shownRoute: ReturnType<typeof parseRoute> | null = null;

function routeChanged({ route, arg }: ReturnType<typeof parseRoute>) {
  return shownRoute?.route !== route || shownRoute.arg !== arg;
}

function applyRoute(destination: ReturnType<typeof parseRoute>) {
  const source = destination.route === 'recordings' ? (destination.arg ?? '') : '';
  const replacement = replacedBehind.get(source);
  if (replacement) {
    replacedBehind.delete(source);
    return navigate(replacement, true);
  }
  if (routeChanged(destination)) {
    const close = captureSheetsForNavigation();
    requestRouteFocus(shownRoute !== null && close() ? destination : undefined);
  }
  const { route, arg } = destination;
  // The library loads at boot. Returning to Studio from another surface
  // reloads it, so sessions added there in this tab (a backup restore in
  // Settings, a Practice save) appear without a page reload.
  const libraryReady =
    route === 'recordings' && shownRoute !== null && shownRoute.route !== 'recordings'
      ? studioLibrary.refresh()
      : undefined;
  shownRoute = destination;
  const pair = route === 'recordings' ? compareLogic.parseCompareArg(arg) : null;
  const subview = pair ? 'comparisonTitle' : 'readingTitle';
  const label = route === 'recordings' && arg ? ROUTES.recordings[subview] : ROUTES[route].label;
  document.title = label + ' | Vocal Analyzer';
  if (route === 'recordings')
    showLegacyGoalNotice(dashboard, document.getElementById('studio-library'));
  Object.entries(ROUTES).forEach(([name, entry]) => {
    const view = document.getElementById(entry.viewId);
    if (view) view.classList.toggle('hidden', name !== route);
  });
  if (route === 'recordings') {
    // #recordings is the library and never shows a reading on its own.
    const previous = reading.get();
    dispatch(
      pair ? { type: 'route', id: pair.aId, vs: pair.bId } : { type: 'route', id: arg, vs: null }
    );
    if (!arg) {
      if (libraryReady) void libraryReady.then(() => focusRenderedRoute('recordings'));
      else focusRenderedRoute('recordings');
    } else if (reading.get() === previous && renderedReading && !renderedReading.aborted) {
      focusRenderedRoute('recordings', arg, dashboardMain);
    }
  } else {
    dispatch({ type: 'away' });
  }
  if (route === 'benchmarks' && typeof BenchmarkDashboard !== 'undefined') {
    BenchmarkDashboard.activate();
    focusRenderedRoute('benchmarks');
  }
}

// Sets the URL to `#<target>` and applies it; `replace` keeps the history entry, and
// replaceState fires no hashchange.
function navigate(target: string, replace = false) {
  if (window.location.hash.replace(/^#/, '') === target) return void applyRoute(parseRoute());
  if (!replace) {
    window.location.hash = target;
    return;
  } // triggers hashchange -> applyRoute
  window.history.replaceState(null, '', '#' + target);
  applyRoute(parseRoute());
}

// Back closes the reading in place, and the library focuses the row that was open.
function closeReading() {
  dispatch({ type: 'close' });
}

// Compare's Close: the focus returns to Select.
function closeComparison() {
  closeReading();
  if (onRecordings()) studioLibrary.leaveCompare();
}

function followHistory() {
  const destination = parseRoute();
  if (routeChanged(destination)) applyRoute(destination);
}

// Back can dispatch popstate before hashchange. Capture before destination listeners can open sheets.
window.addEventListener('popstate', followHistory, { capture: true, signal: routeEvents.signal });
window.addEventListener('hashchange', followHistory, { capture: true, signal: routeEvents.signal });
queueMicrotask(() => applyRoute(parseRoute()));

if (prefs && typeof prefs.load === 'function') {
  prefs.load().catch((err) => {
    console.warn('Failed to load preferences at boot', err);
  });
}

function openSession(sessionId: string) {
  navigate('recordings/' + sessionId);
}

export const app = {
  getRealtimeConfig,
  openSession,
};

studio.setHandlers({
  status: notices.problem,
  header: shell.setBack,
  back: closeReading,
  reanalyze: reanalyzeOpen,
  compare() {
    const id = openId(reading.get());
    if (!id) return;
    void studioLibrary.referencePair(id).then((pair) => {
      if (!onRecordings() || id !== openId(reading.get())) return;
      if (pair) navigate(compareLogic.compareArg(pair.aId, pair.bId));
      else chooseSecond(id);
    });
  },
});
application.getDocsLinks().then(studio.setDocsLinks, (err) => {
  console.warn(
    'The user guide links could not be loaded; metric explanations show no Read more link.',
    err
  );
});

function setStudioPage(page: 'library' | 'report', sessionId: string | null = null) {
  focusBackAfterRender = studioPage(page, sessionId, argOf(reading.get())) ?? focusBackAfterRender;
}
// The reading's route argument, the one the library remembered its scroll for.
function argOf(state: Reading) {
  return state.kind === 'comparing'
    ? compareLogic.compareArg(state.a, state.b).slice('recordings/'.length)
    : openId(state);
}

function hideResults() {
  playback.hide();
  mainContent.classList.add('hidden');
  studio.setReanalyze(false);
  studio.clear();
}

if ('serviceWorker' in navigator)
  void registerPackageWorker().catch((error) =>
    console.warn('Service worker registration failed:', error)
  );
