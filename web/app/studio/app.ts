import {bindTransportKeys} from './transport-keys';
import {createPlayback} from './playback';
import {studio} from './studio';
import {studioLibrary} from './studio-library';
import {compare} from './compare';
import * as compareLogic from './compare-logic';
import {recordingOf} from './reading';
import {forgetLibraryScroll, leaveLibrary, showLibrary, showReading} from './library-scroll';
import {shell} from '../shell';
import {prefs} from '../prefs';
import {BenchmarkDashboard} from '../benchmarks';
import {jobEvents, type JobHandlers} from '../job-events';
import {registerPackageWorker} from '../packages/register';
import {el, errorMessage} from '../shared/dom-helpers';
import {application, applicationMode, device} from '../application/bootstrap';
import {collectSettingsObject, getRealtimeConfig} from './realtime-config';
import {jobProgressText, readingSkeleton, studioNotices} from './studio-notices';
import {createReportStandIn} from './report-stand-in';
import {compareFlow} from './compare-flow';
import {ROUTES, parseRoute} from './routes';
import {retryFailedJob} from '../upload-queue';
import {studioIntake} from './file-intake';
import type {AnalysisReport, Contracts} from '../application/contracts';
import {pendingDeletes} from '../pending-deletes';
import {createSessionDeletes} from './session-deletes';
import {showLegacyGoalNotice} from '../goal-notice';
import {transcriptEdits} from './transcript-edits';
import * as bands from './presented-for';
import {runtimeUsableWithoutAsking} from '../runtime-consent';
import type {TranscriptSource} from '../application/operations';

function element<T extends HTMLElement>(id: string): T {
  const found = document.getElementById(id);
  if (!found) throw new Error(`Missing application element: ${id}`);
  return found as T;
}
let studioLoadGeneration = 0;
/**
 * Main application — wires upload, analysis, audio playback, timeline,
 * and summary together.
 */


const noticeSlot = element<HTMLElement>('studio-notices');
const notices = studioNotices(noticeSlot, {
  retry: (jobId, name) => { void retryErroredJob(jobId, name); },
  remove: (jobId, name) => deletes.deferred(jobId, {errored: true, name}),
  async cancel() {
    if (!currentJobId) return;
    notices.setCancelBusy(true);
    try {await application.cancelJob(currentJobId);}
    catch (error) {notices.problem('Couldn\'t cancel the analysis', errorMessage(error));}
    finally {notices.setCancelBusy(false);}
  },
});
// The browser build runs the analysis in this page, so it can stop one; the server build cannot.
const cancellable = applicationMode === 'browser';
if (device) {
  void device().then(operations => { notices.followRuntimeDownload(operations); },
    // Surfaces that use the application report a storage or release failure themselves.
    error => console.warn('Runtime download status unavailable', error));
}
const mainContent = element<HTMLElement>('main-content');
const dashboardMain = element<HTMLElement>('dashboard-main');
const dashboard = element<HTMLElement>('dashboard');

const playback = createPlayback({
  player: element('studio-player'), timeline: element('timeline-container'), transcript: element('transcript-card'),
  problem: (title, detail) => notices.problem(title, detail),
});
const {audio, transport} = playback;
// The browser build asks for the analyzer's download at the first pencil; its notices go where the reading's do.
const edits = transcriptEdits({rows: playback.transcript, runtimeAgreed: () => runtimeAgreed(), problem: notices.problem,
  put: (id, words) => application.putSessionTranscript(id, words, runtimeUsableWithoutAsking),
  // A reading closed after an accepted edit stays closed: its re-analysis shows in the library.
  rerun: id => void collectSettingsObject().then(settings => application.rerunSession(id, settings, 'edited'))
    .then(() => studioLibrary.refresh(), err => notices.problem('Couldn\'t re-analyze with your words', errorMessage(err))),
});
window.addEventListener('pagehide', event => {
  if (!event.persisted) {
    playback.release();
    comparison.releaseAudio();
    if ('dispose' in application && typeof application.dispose === 'function') application.dispose();
  }
});

let currentJobId: string | null = null;
let currentSessionId: string | null = null;
let loadedResultId: string | null = null;
let eventGeneration = 0;

// The open recording's name, for the notices about it.
let shownName = 'the recording';
// Set when the library opened the reading on a phone: the header's Back takes the focus after the render.
let focusBackAfterRender = false;

async function loadSession(sessionId: string) {
  const loadToken = ++studioLoadGeneration;
  if (!await reportStandIn.runtimeAgreed(loadToken, () => loadSession(sessionId), sessionId)) return;
  let data;
  const presented = bands.presentedNow();
  const name = studioLibrary.labelOf(sessionId) || 'this recording';
  const unopened = (err: unknown) => reportStandIn.show(notices.unopened(err, name, () => loadSession(sessionId), closeSession));
  if (mainContent.classList.contains('hidden')) reportStandIn.show(readingSkeleton(name));
  try {
    data = await application.getSession(sessionId);
  } catch (err) {
    if (loadToken === studioLoadGeneration) unopened(err);
    return;
  }
  if (loadToken !== studioLoadGeneration) return; // superseded

  currentSessionId = sessionId;
  bands.noteOpened(presented);
  edits.open(sessionId, data.edited_transcript);
  showRecording(data);
  const result = data.result;
  if (!result) {
    reportStandIn.show(notices.unanalyzed(data.has_audio !== false, () => deletes.deferred(sessionId, {name})));
    return;
  }
  reportStandIn.show(null);
  currentJobId = sessionId;
  eventGeneration += 1;
  notices.done();
  await renderResultPayload(result);
  loadedResultId = sessionId;
  studio.setReanalyze(true);

  if (data.has_audio === false) {
    playback.detach();
    studio.setReanalyze(false);
    return;
  }
  try {
    const artifact = await application.sessionAudio(sessionId);
    if (loadToken !== studioLoadGeneration) {
      artifact.release();
      return;
    }
    await playback.attach(artifact);
  } catch (err) {
    notices.problem('Couldn\'t load the audio', errorMessage(err));
  }
}

async function reanalyzeOpen() {
  const sourceId = currentSessionId || loadedResultId;
  const words = sourceId && await edits.settle();
  if (sourceId && words) void rerunSession(sourceId, undefined, words);
}

// `then` replaces opening the finished result (Compare opens the pair again).
async function rerunSession(sessionId: string, then?: (jobId: string) => void, transcriptSource?: TranscriptSource) {
  if (!await runtimeAgreed()) return;
  const name = studioLibrary.labelOf(sessionId) || shownName;
  // The reading, or the compare, stays on screen and playable while it is analyzed again.
  notices.follow(name, jobProgressText({phase: 'queued'}), {verb: 'Re-analyzing', cancellable});
  studio.setReanalyze(false);
  eventGeneration += 1;

  try {
    const data = await application.rerunSession(sessionId, await collectSettingsObject(), transcriptSource);

    currentJobId = data.job_id;
    currentSessionId = null;
    subscribeToJob(data.job_id, { generation: eventGeneration }, then);
  } catch (err) {
    notices.done();
    notices.problem('Couldn\'t re-analyze ' + name, errorMessage(err));
    studio.setReanalyze(true);
  }
}

function closeSession() {
  edits.leave();
  const openId = currentSessionId;
  shownArg = null;
  studioLoadGeneration += 1;
  eventGeneration += 1;
  currentJobId = null;
  currentSessionId = null;
  playback.detach();
  notices.done();
  notices.clearReading();
  hideResults();
  showLibraryPage(true, openId);
  if (window.location.hash.replace(/^#/, '').indexOf('recordings/') === 0) {
    window.history.replaceState(null, '', '#recordings');
  }
}

// Try again on a failed job, through the shared retry path (upload-queue.ts).
async function retryErroredJob(jobId: string, known = 'the recording') {
  let outcome;
  const name = studioLibrary.labelOf(jobId) || known;
  try {
    outcome = await retryFailedJob(jobId, () => runtimeAgreed(), () => {
      studioLibrary.setErroredBusy(jobId, true);
      notices.follow(name, jobProgressText({phase: 'queued'}), {cancellable});
    });
  } catch (error) {
    notices.done();
    notices.problem('Couldn\'t try ' + name + ' again', errorMessage(error));
    studioLibrary.setErroredBusy(jobId, false);
    return;
  }
  if (outcome === 'busy' || outcome === 'declined') return;
  studioLibrary.removeErrored(jobId);
  if (outcome === 'done') {
    notices.done();
    void studioLibrary.refresh();
    return;
  }
  eventGeneration += 1;
  currentJobId = jobId;
  currentSessionId = null;
  subscribeToJob(jobId, { generation: eventGeneration });
}

if (studioLibrary) {
  studioLibrary.init({
    onSelect: (sessionId) => {
      leaveLibrary(sessionId);
      openSession(sessionId);
    },
    onOpenLatest: (sessionId) => {
      window.history.replaceState(null, '', '#recordings/' + sessionId);
      applyRoute('recordings', sessionId); // replaceState fires no hashchange
    },
    onDelete: (sessionIds) => void deletes.now(sessionIds),
    onReanalyze: (sessionId) => void rerunSession(sessionId),
    onRetry: (jobId) => retryErroredJob(jobId),
    onRetryBatch: (jobs) => intake.tryAgain(jobs),
    onCompare: (aId, bId) => {
      const target = compareLogic.compareArg(aId, bId);
      leaveLibrary(target.slice('recordings/'.length));
      window.location.hash = target;
    },
    onUpload: () => triggerUpload(),
    onCancel: cancellable ? (jobId) => {
      application.cancelJob(jobId).catch((error) => notices.problem('Couldn\'t cancel the analysis', errorMessage(error)));
    } : undefined,
  });
}


const intake = studioIntake({
  parts: {button: element('upload-btn'), input: element<HTMLInputElement>('file-input'), overlay: element('drop-overlay')},
  notices, noticeSlot, cancellable, shownRoute: () => shownRoute, navigate, closeSession,
  clearReading() { hideResults(); eventGeneration += 1; },
  follow(jobId) { currentJobId = jobId; subscribeToJob(jobId, {generation: eventGeneration}); },
});
const {runtimeAgreed, open: triggerUpload} = intake;

const isCurrentLoad = (loadToken: number) => loadToken === studioLoadGeneration;
const reportStandIn = createReportStandIn({pane: dashboardMain, showReport: () => setStudioPage('report'), runtimeAgreed,
  current: isCurrentLoad,
  recording: async sessionId => ({artifact: await application.sessionAudio(sessionId), filename: studioLibrary.fileOf(sessionId) || 'recording'})});
const comparison = compareFlow({notices, reportStandIn, current: isCurrentLoad,
  newLoad: () => studioLoadGeneration += 1,
  leaveReading() { currentJobId = null; currentSessionId = null; audio.pause(); hideResults(); },
  showLibrary() { hideResults(); showLibraryPage(true); },
  close() {
    window.history.replaceState(null, '', '#recordings');
    applyRoute('recordings', null); // replaceState fires no hashchange
    studioLibrary.leaveCompare();
  },
  rerun: (sessionId, then) => void rerunSession(sessionId, then),
});
const deletes = createSessionDeletes({
  application, pendingDeletes, library: studioLibrary, notices, closeSession, openSession,
  isOpen: (sessionId) => currentSessionId === sessionId,
  compareInvolves: (sessionId) => compare.involves(sessionId), exitCompare: () => comparison.exit(),
});

function isEventCurrent(jobId: string, eventState: {generation: number}) {
  return currentJobId === jobId && eventState.generation === eventGeneration;
}

function stopJobEvents() {
  currentJobId = null;
  studio.setReanalyze(loadedResultId !== null);
}

function subscribeToJob(jobId: string, eventState: {generation: number}, then: (jobId: string) => unknown = loadResults) {
  if (!isEventCurrent(jobId, eventState)) return;
  const handlers: JobHandlers = {
    onProgress(data) {
      if (!isEventCurrent(jobId, eventState)) {
        watcher?.close();
        return;
      }
      notices.step(data);
    },
    onDone: async () => {
      watcher?.close();
      studioLibrary.refresh();
      if (!isEventCurrent(jobId, eventState)) return;
      stopJobEvents();
      notices.done();
      await then(jobId);
    },
    onError(info) {
      if (info.transient) {
        if (isEventCurrent(jobId, eventState)) notices.step('Connection interrupted. Reconnecting…');
        return;
      }
      watcher?.close();
      studioLibrary.refresh();
      if (!isEventCurrent(jobId, eventState)) return;
      stopJobEvents();
      notices.failed(jobId, info.exhausted ? {code: 'CONNECTION_LOST'} : info.payload);
    },
  };
  const watcher = jobEvents.watchJob(jobId, handlers);
}


function setSummaryFallbackState(message: string) {
  const bays = element<HTMLElement>('studio-bays');
  if (!bays) return;
  bays.replaceChildren();
  const placeholder = document.createElement('p');
  placeholder.textContent = message;
  placeholder.className = 'text-fog2';
  placeholder.style.padding = '1.5rem 0';
  bays.appendChild(placeholder);
}

export async function renderResultPayload(result: AnalysisReport) {
  mainContent.classList.remove('hidden');
  showLibraryPage(false);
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

  if (result.transcript_status && result.transcript_status.message) {
    renderWarnings.push(String(result.transcript_status.message));
  }
  notices.missingParts(renderWarnings);
}

/** Names the loaded recording in the transport and the reading. */
function showRecording(data: Parameters<typeof recordingOf>[0]) {
  const recording = recordingOf(data);
  shownName = recording.name;
  studio.setRecording(recording);
}

async function loadResults(jobId: string) {
  let data;
  try {
    data = await application.getJob(jobId);
    if (!data.result) throw new Error('Analysis is not complete yet.');
  } catch (err) {
    transport.setPlaying(false);
    notices.problem('Couldn\'t open the result', errorMessage(err));
    return;
  }

  edits.open(jobId, null);
  showRecording(data);
  await renderResultPayload(data.result);
  loadedResultId = jobId;
  studio.setReanalyze(true);

  try {
    await playback.attach(await application.jobAudio(jobId));
  } catch (err) {
    notices.problem('Couldn\'t load the audio', errorMessage(err));
  }
}


const analyzerView = element<HTMLElement>('analyzer-view');

function currentRoute() {
  return parseRoute().route;
}

// The route applyRoute last showed; null until the boot route is applied.
let shownRoute: string | null = null;
// The argument of the Studio route last shown: the open session, or the compare pair.
let shownArg: string | null = null;

function applyRoute(route: string, arg: string | null = null) {
  // #studio is the library and never shows a reading on its own (#900): arriving there closes
  // the reading an argument opened (Back) or one left open when another surface was shown.
  const leavingReport = route === 'recordings' && !arg
    && (shownArg !== null || currentSessionId !== null || loadedResultId !== null);
  shownArg = route === 'recordings' ? arg : null;
  // The library loads at boot. Returning to Studio from another surface
  // reloads it, so sessions added there in this tab (a backup restore in
  // Settings, a Practice save) appear without a page reload.
  if (route === 'recordings' && shownRoute !== null && shownRoute !== 'recordings' && studioLibrary) {
    void studioLibrary.refresh();
  }
  shownRoute = route;
  if (route === 'recordings') showLegacyGoalNotice(dashboard, document.getElementById('studio-library'));
  Object.keys(ROUTES).forEach((name) => {
    const view = document.getElementById(ROUTES[name]);
    if (view) view.classList.toggle('hidden', name !== route);
  });
  if (route === 'recordings' && arg) {
    const cmp = compareLogic.parseCompareArg(arg);
    if (cmp) {
      void comparison.open(cmp.aId, cmp.bId);
    } else {
      comparison.exit();
      if (arg !== currentSessionId) {
        loadSession(arg);
      } else {
        studioLoadGeneration += 1;
        bands.presentIfChanged(() => { if (shownArg === arg) loadSession(arg); });
      }
    }
  } else {
    const toreDown = comparison.exit();
    if (leavingReport) {
      closeSession();
    } else if (toreDown && !currentSessionId && !loadedResultId && !currentJobId) {
      hideResults();
      showLibraryPage(true);
    }
  }
  if (route === 'benchmarks' && typeof BenchmarkDashboard !== 'undefined') {
    BenchmarkDashboard.activate();
  }
}

function navigate(route: string) {
  if (window.location.hash.replace(/^#/, '') === route) {
    applyRoute(route); // hash unchanged — no hashchange will fire
  } else {
    window.location.hash = route; // triggers hashchange -> applyRoute
  }
}

window.addEventListener('hashchange', () => {
  const parsed = parseRoute();
  applyRoute(parsed.route, parsed.arg);
});
queueMicrotask(() => {const bootRoute = parseRoute(); applyRoute(bootRoute.route, bootRoute.arg);});

if (prefs && typeof prefs.load === 'function') {
  prefs.load().catch((err) => {
    console.warn('Failed to load preferences at boot', err);
  });
}

function openSession(sessionId: string) {
  const target = 'recordings/' + sessionId;
  if (window.location.hash.replace(/^#/, '') === target) {
    applyRoute('recordings', sessionId); // hash unchanged — no hashchange will fire
  } else {
    window.location.hash = target; // triggers hashchange -> applyRoute
  }
}


export const app = {
  getRealtimeConfig,
  openSession,
};

studio.setHandlers({status: notices.problem, header: shell.setBack, back: closeSession, reanalyze: reanalyzeOpen});
application.getDocsLinks().then(studio.setDocsLinks, (err) => {
  console.warn('The user guide links could not be loaded; metric explanations show no Read more link.', err);
});


function isAnalyzerActive() {
  return !analyzerView || !analyzerView.classList.contains('hidden');
}

bindTransportKeys(isAnalyzerActive, transport.toggle, audio);


/** Shows the library page, or with false the reading page. */
function showLibraryPage(visible: boolean, sessionId: string | null = null) {
  setStudioPage(visible ? 'library' : 'report', sessionId);
}

/**
 * Studio is two pages (#900): the library at #studio and the reading at #studio/<id>. Below
 * 1024 px input.css hides the one not shown; from 1024 px the library stays as the reading's rail
 * (studio-reading.css). Returning to the library restores its scroll position from before the row
 * was opened (library-scroll.ts) and focuses `sessionId`'s row.
 */
function setStudioPage(page: 'library' | 'report', sessionId: string | null = null) {
  if (dashboard.dataset.studioPage === page) return;
  dashboard.dataset.studioPage = page;
  studioLibrary.markOpen(page === 'library' ? null : undefined);
  if (!isAnalyzerActive()) {
    forgetLibraryScroll();
    return;
  }
  if (page === 'report') {
    // The opened row is hidden on a phone; focus moves to the header's Back once the reading is drawn.
    focusBackAfterRender = showReading(shownArg);
    return;
  }
  const kept = showLibrary(element('studio-library'));
  if (sessionId && studioLibrary) studioLibrary.focusRow(sessionId, {preventScroll: kept});
}

function hideResults() {
  playback.hide();
  mainContent.classList.add('hidden');
  loadedResultId = null;
  reportStandIn.show(null);
  studio.setReanalyze(false);
  studio.clear();
}



if ('serviceWorker' in navigator) void registerPackageWorker().catch(error => console.warn('Service worker registration failed:', error));
