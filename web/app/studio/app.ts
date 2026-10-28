import {SyncTranscript} from './transcript';
import {AudioController} from './audio';
import {bindTransportKeys} from './transport-keys';
import {TimelineRenderer} from './timeline';
import {renderTimelineHead} from './timeline-head';
import {studio} from './studio';
import {sketchPanel} from './sketch-panel';
import {studioLibrary} from './studio-library';
import {compare} from './compare';
import type {CompareSide} from './types';
import * as phraseCards from './phrase-consistency';
import {seekTimeFromKey} from './scrub-logic';
import * as compareLogic from './compare-logic';
import {openRecordingMenu, recordingOf} from './reading';
import {player} from '../components/player';
import {clock} from '../recordings-format';
import {forgetLibraryScroll, leaveLibrary, showLibrary, showReading} from './library-scroll';
import {shell} from '../shell';
import {sessionModel} from './session-model';
import {prefs} from '../prefs';
import {genderPrefs} from '../gender-prefs';
import {BenchmarkDashboard} from '../benchmarks';
import {jobEvents, type JobHandlers} from '../job-events';
import {registerPackageWorker} from '../packages/register';
import {el, errorMessage} from '../shared/dom-helpers';
import {application, applicationMode, device} from '../application/bootstrap';
import {collectSettingsObject, getRealtimeConfig} from './realtime-config';
import {jobProgressText, readingDeclined, readingSkeleton, studioNotices} from './studio-notices';
import {ROUTES, parseRoute} from './routes';
import {confirmRuntimeDownload} from '../runtime-consent';
import {startAnalysisWithinCap} from '../application/audio-length';
import {lengthCapAsk} from '../length-cap-notice';
import {retryFailedJob, uploadQueue} from '../upload-queue';
import {isUploadableAudio, UPLOAD_ACCEPT} from '../application/upload-formats';
import type {AnalysisReport, Contracts} from '../application/contracts';
import type {AudioArtifact} from '../application/operations';
import {pendingDeletes} from '../pending-deletes';

function element<T extends HTMLElement>(id: string): T {
  const found = document.getElementById(id);
  if (!found) throw new Error(`Missing application element: ${id}`);
  return found as T;
}
let studioLoadGeneration = 0;
// Home's callbacks: main.ts passes them in before the boot route runs.
interface HomeHandlers {reload(): void}
let homeHandlers: HomeHandlers = {reload() {}};
/**
 * Main application — wires upload, analysis, audio playback, timeline,
 * and summary together.
 */


const uploadBtn = element<HTMLButtonElement>('upload-btn');
const fileInput = element<HTMLInputElement>('file-input');
fileInput.accept = UPLOAD_ACCEPT;
fileInput.multiple = true;
const noticeSlot = element<HTMLElement>('studio-notices');
const askAboutLength = lengthCapAsk(node => noticeSlot.prepend(node));
const notices = studioNotices(noticeSlot, {
  retry: (jobId, name) => { void retryErroredJob(jobId, name); },
  remove: (jobId, name) => deleteSession(jobId, {errored: true, name}),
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
const dropOverlay = element<HTMLElement>('drop-overlay');
const playerHost = element<HTMLElement>('studio-player');
const timelineContainer = element<HTMLElement>('timeline-container');
const mainContent = element<HTMLElement>('main-content');
const dashboardMain = element<HTMLElement>('dashboard-main');
const dashboard = element<HTMLElement>('dashboard');

const audio = new AudioController();
const transport = player({
  clock: seconds => clock(seconds) ?? '0:00',
  keyTime: seekTimeFromKey,
  onToggle() {
    audio.toggle().then(playing => {
      if (playing) sketchPanel.pause();
      transport.setPlaying(playing);
    }, err => {
      transport.setPlaying(false);
      notices.problem('Couldn\'t play the recording', errorMessage(err));
    });
  },
  onSpeed() { transport.setSpeed(audio.cycleSpeed()); },
  onSeek: seekTo,
  onReanalyze: reanalyzeOpen,
  onMore(opener) { openRecordingMenu(opener, false); },
  ids: true,
});
playerHost.appendChild(transport.root);
let currentAudioArtifact: AudioArtifact | null = null;
window.addEventListener('pagehide', event => {
  if (!event.persisted) {
    currentAudioArtifact?.release();
    for (const artifact of compareArtifacts) artifact.release();
    if ('dispose' in application && typeof application.dispose === 'function') application.dispose();
  }
});
const timeline = new TimelineRenderer(element<HTMLCanvasElement>('timeline-canvas'));
const transcript = new SyncTranscript(element<HTMLElement>('transcript-card'));

let currentJobId: string | null = null;
let currentSessionId: string | null = null;
let compareState: {aId: string; bId: string} | null = null;
let compareArtifacts: AudioArtifact[] = [];
let loadedResultId: string | null = null;
// What the detail pane shows in place of a report that needs the runtime (standInForReport).
let reportStandIn: HTMLElement | null = null;
let eventGeneration = 0;

// The open recording's name, for the notices about it.
let shownName = 'the recording';
// Set when the library opened the reading on a phone: the header's Back takes the focus after the render.
let focusBackAfterRender = false;

async function loadSession(sessionId: string) {
  await loadJob(sessionId, { session: true });
}

async function loadJob(jobId: string, options?: {session?: boolean}) {
  const loadToken = studioLoadGeneration + 1;
  studioLoadGeneration = loadToken;
  if (options && options.session && !await reportRuntimeAgreed(loadToken, () => loadSession(jobId))) return;
  let data;
  const name = studioLibrary.labelOf(jobId) || 'this recording';
  const unopened = (err: unknown) => standInForReport(notices.unopened(err, name, () => loadSession(jobId), closeSession));
  if (mainContent.classList.contains('hidden')) standInForReport(readingSkeleton(name));
  try {
    data = options && options.session
      ? await application.getSession(jobId)
      : await application.getJob(jobId);
  } catch (err) {
    if (loadToken === studioLoadGeneration) unopened(err);
    return;
  }
  if (loadToken !== studioLoadGeneration) return; // superseded

  const result = data.result;
  if (!result) {
    unopened(new Error('Its analysis hasn\'t finished.'));
    return;
  }

  standInForReport(null);
  currentJobId = jobId;
  currentSessionId = options && options.session ? jobId : null;
  eventGeneration += 1;
  notices.done();
  showRecording(data);
  await renderResultPayload(result);
  void sketchPanel.show(result, jobId);
  loadedResultId = jobId;
  transport.setReanalyze(true);

  if ("has_audio" in data && data.has_audio === false) {
    audio.pause();
    currentAudioArtifact?.release();
    currentAudioArtifact = null;
    transport.setReanalyze(false);
    transport.setAudio(false);
    return;
  }
  try {
    const artifact = options && options.session
      ? await application.sessionAudio(jobId)
      : await application.jobAudio(jobId);
    if (loadToken !== studioLoadGeneration) {
      artifact.release();
      return;
    }
    audio.pause();
    currentAudioArtifact?.release();
    currentAudioArtifact = artifact;
    await audio.load(artifact.url);
    transport.setAudio(true);
  } catch (err) {
    transport.setAudio(false);
    audio.pause();
    currentAudioArtifact?.release();
    currentAudioArtifact = null;
    notices.problem('Couldn\'t load the audio', errorMessage(err));
  }
}

function reanalyzeOpen() {
  const sourceId = currentSessionId || loadedResultId;
  if (sourceId) void rerunSession(sourceId);
}

// `then` replaces opening the finished result (Compare opens the pair again).
async function rerunSession(sessionId: string, then?: (jobId: string) => void) {
  if (!await runtimeAgreed('re-run')) return;
  const name = studioLibrary.labelOf(sessionId) || shownName;
  // The reading, or the compare, stays on screen and playable while it is analyzed again.
  notices.follow(name, jobProgressText({phase: 'queued'}), {verb: 'Re-analyzing', cancellable});
  transport.setReanalyze(false);
  eventGeneration += 1;

  try {
    const data = await application.rerunSession(sessionId, await collectSettingsObject());

    currentJobId = data.job_id;
    currentSessionId = null;
    subscribeToJob(data.job_id, { generation: eventGeneration }, then);
  } catch (err) {
    notices.done();
    notices.problem('Couldn\'t re-analyze ' + name, errorMessage(err));
    transport.setReanalyze(true);
  }
}

function closeSession() {
  const openId = currentSessionId;
  shownArg = null;
  studioLoadGeneration = studioLoadGeneration + 1;
  eventGeneration += 1;
  currentJobId = null;
  currentSessionId = null;
  audio.pause();
  currentAudioArtifact?.release();
  currentAudioArtifact = null;
  notices.done();
  notices.clearReading();
  hideResults();
  showLibraryPage(true, openId);
  if (window.location.hash.replace(/^#/, '').indexOf('studio/') === 0) {
    window.history.replaceState(null, '', '#studio');
  }
}

// The delete is deferred behind the undo bar (pending-deletes.ts): the row
// leaves the rail at once, the open reading closes, and the delete is sent
// when the bar expires. Undo brings the row back and reopens the reading.
function deleteSession(sessionId: string, opts?: {errored?: boolean; name?: string}) {
  const wasOpen = currentSessionId === sessionId;
  const label = studioLibrary.labelOf(sessionId) || opts?.name || (opts?.errored ? 'failed analysis' : 'recording');
  pendingDeletes.defer({
    keys: ['session:' + sessionId],
    label,
    hide() {
      const at = studioLibrary.indexOf(sessionId);
      if (wasOpen) closeSession();
      if (compare && compare.involves(sessionId)) {
        exitCompare();
        closeSession();
      }
      studioLibrary.removeLocal(sessionId);
      pendingDeletes.focusRowAt(studioLibrary.rows(), at);
    },
    commit: () => application.deleteSession(sessionId),
    restore() {
      void studioLibrary.refresh().then(() => {
        if (wasOpen) openSession(sessionId);
        pendingDeletes.focusRowAt(studioLibrary.rows(), studioLibrary.indexOf(sessionId));
      });
    },
    committed() { studioLibrary.refresh(); },
    failed(err) {
      console.warn('Session delete failed:', err);
      notices.problem('Couldn\'t delete ' + label, errorMessage(err));
    },
  });
}

// Try again on a failed job, through the retry path Home shares (upload-queue.ts).
async function retryErroredJob(jobId: string, known = 'the recording') {
  let outcome;
  const name = studioLibrary.labelOf(jobId) || known;
  try {
    outcome = await retryFailedJob(jobId, () => runtimeAgreed('retry'), () => {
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
    onDelete: (sessionId, opts) => deleteSession(sessionId, opts),
    onRetry: (jobId) => retryErroredJob(jobId),
    onRetryBatch: (jobs) => {
      uploadQueue.tryAgain(jobs, () => runtimeAgreed('retry')).catch((error) => {
        notices.problem('Couldn\'t try again', errorMessage(error));
      });
    },
    onCompare: (aId, bId) => {
      const target = compareLogic.compareArg(aId, bId);
      leaveLibrary(target.slice('studio/'.length));
      window.location.hash = target;
    },
    onUpload: () => triggerUpload(),
    onCancel: cancellable ? (jobId) => {
      application.cancelJob(jobId).catch((error) => notices.problem('Couldn\'t cancel the analysis', errorMessage(error)));
    } : undefined,
  });
}


function triggerUpload() { fileInput.click(); }

uploadBtn.addEventListener('click', triggerUpload);

fileInput.addEventListener('change', () => {
  if (fileInput.files?.length) handleFiles(Array.from(fileInput.files));
  fileInput.value = '';
});

document.addEventListener('dragover', (e) => {
  e.preventDefault();
  dropOverlay.classList.add('active');
});
document.addEventListener('dragleave', (e) => {
  if (e.relatedTarget === null) dropOverlay.classList.remove('active');
});
document.addEventListener('drop', (e) => {
  e.preventDefault();
  dropOverlay.classList.remove('active');
  if (e.dataTransfer?.files.length) handleFiles(Array.from(e.dataTransfer.files));
});

// The first analysis on a device downloads the analysis runtime, so an upload,
// a re-run or a retry asks first. False when the user declined or the check failed.
async function runtimeAgreed(verb: string, place = (notice: HTMLElement) => { noticeSlot.prepend(notice); }, surface = 'studio') {
  try {
    return await confirmRuntimeDownload(surface, place, verb);
  } catch (err) {
    notices.problem('Couldn\'t check the analyzer', errorMessage(err));
    return false;
  }
}

// Showing a saved report runs the analysis runtime, which refreshes its summary from the
// current targets, so opening a report or a compare on a device without the runtime asks
// first. The question, and after "Not now" a way to ask again, stand in the detail pane
// where the report would show; the library stays usable. False when the user declined or
// another load replaced this one (`loadToken`).
async function reportRuntimeAgreed(loadToken: number, askAgain: () => void) {
  const agreed = await runtimeAgreed('open', standInForReport, 'report');
  if (loadToken !== studioLoadGeneration) return false;
  standInForReport(agreed ? null : readingDeclined(askAgain));
  return agreed;
}

/** Shows `node` at the top of the reading in place of the report, or with null removes the one shown. */
function standInForReport(node: HTMLElement | null) {
  reportStandIn?.remove();
  reportStandIn = node;
  if (!node) return;
  setStudioPage('report');
  dashboardMain.prepend(node);
  node.scrollIntoView?.({block: 'nearest', behavior: 'instant'}); // jsdom has none
}

// One audio file opens its report when it finishes. Two or more go through the upload
// queue Home uses: each is a row in the library, and the library shows the
// batch's summary when the last one finishes. The open report stays open.
function handleFiles(files: File[]) {
  const uploadable = files.filter(isUploadableAudio);
  if (uploadable.length <= 1) { void handleFile(uploadable[0] || files[0]); return; }
  const skipped = files.length - uploadable.length;
  if (shownRoute !== 'analyze') navigate('analyze');
  if (skipped) {
    notices.warn(`${skipped} of ${files.length} files skipped`, 'Only WAV, MP3, AIFF, M4A and FLAC files can be analyzed.');
  }
  void uploadQueue.upload(uploadable, () => runtimeAgreed('analyze'));
}

async function handleFile(file: File) {
  if (!isUploadableAudio(file)) {
    notices.warn((file?.name || 'This file') + ' can\'t be analyzed', 'Use WAV, MP3, AIFF, M4A or FLAC.');
    return;
  }

  // A file dropped on another page asks in Studio. Opening Studio keeps the open recording.
  if (shownRoute !== 'studio') navigate('studio');
  if (!await runtimeAgreed('analyze')) return;

  // An upload replaces the open recording, so the route drops its session first.
  closeSession();
  navigate('studio');

  notices.follow(file.name, 'Saving the recording…', {cancellable: false});
  hideResults();
  eventGeneration += 1;

  try {
    const data = await startAnalysisWithinCap(application, file, await collectSettingsObject(), askAboutLength);
    if (!data) {
      notices.done();
      return;
    }
    currentJobId = data.job_id;
    notices.follow(file.name, jobProgressText({phase: 'queued'}), {cancellable});
    subscribeToJob(data.job_id, { generation: eventGeneration });
  } catch (err) {
    notices.done();
    notices.problem('Couldn\'t save ' + file.name, errorMessage(err));
  }
}


function isEventCurrent(jobId: string, eventState: {generation: number}) {
  return currentJobId === jobId && eventState.generation === eventGeneration;
}

function stopJobEvents() {
  currentJobId = null;
  transport.setReanalyze(loadedResultId !== null);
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
      homeHandlers.reload();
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
  playerHost.classList.remove('hidden');
  timelineContainer.classList.remove('hidden');
  mainContent.classList.remove('hidden');
  showLibraryPage(false);
  if (genderPrefs) await genderPrefs.ready();
  await new Promise((resolve) => requestAnimationFrame(resolve));

  const renderWarnings: string[] = [];

  let timelineRendered = false;
  try {
    if (!result.timeline) throw new Error('No timeline data.');
    timeline.setData(result.timeline, result.ranges ?? {}, result.targets ?? {});
    timelineRendered = true;
  } catch (err) {
    timelineContainer.classList.add('hidden');
    renderWarnings.push('Timeline unavailable: ' + errorMessage(err));
  }
  if (timelineRendered) renderTimelineHead(element('timeline-head'), zoom => timeline.setZoomMode(zoom));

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

  try {
    if (result.transcript && result.transcript.segments && result.transcript.segments.length) {
      transcript.setData(result.transcript);
    } else {
      transcript.clear();
    }
  } catch (err) {
    transcript.clear();
    renderWarnings.push('Transcript unavailable: ' + errorMessage(err));
  }

  try {
    phraseCards.render(result);
  } catch (err) {
    phraseCards.clear();
    renderWarnings.push('Phrase cards unavailable: ' + errorMessage(err));
  }

  syncTime();

  if (result.transcript_status && result.transcript_status.message) {
    renderWarnings.push(String(result.transcript_status.message));
  }
  notices.missingParts(renderWarnings);
}

/** Names the loaded recording in the transport and the reading. */
function showRecording(data: Parameters<typeof recordingOf>[0]) {
  const recording = recordingOf(data);
  shownName = recording.name;
  transport.setRecording(recording);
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

  showRecording(data);
  await renderResultPayload(data.result);
  void sketchPanel.show(data.result, jobId);
  loadedResultId = jobId;
  transport.setReanalyze(true);

  try {
    const artifact = await application.jobAudio(jobId);
    audio.pause();
    currentAudioArtifact?.release();
    currentAudioArtifact = artifact;
    await audio.load(artifact.url);
    transport.setAudio(true);
  } catch (err) {
    transport.setAudio(false);
    audio.pause();
    currentAudioArtifact?.release();
    currentAudioArtifact = null;
    notices.problem('Couldn\'t load the audio', errorMessage(err));
  }
}


function seekTo(time: number) {
  audio.seek(time);
  timeline.setCursorTime(time);
  transcript.update(time);
  syncTime();
}

audio.onTimeUpdate((time) => {
  timeline.setCursorTime(time);
  transcript.update(time);
  syncTime();
});

audio.onEnded(() => {
  transport.setPlaying(false);
  syncTime();
});

timeline.onSeek(seekTo);
transcript.onSeek(seekTo);

function syncTime() {
  transport.setTime(audio.currentTime, audio.duration);
}


const analyzerView = element<HTMLElement>('analyzer-view');
const homeCustomizeBtn = element<HTMLButtonElement>('home-customize-btn');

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
  const leavingReport = route === 'studio' && !arg
    && (shownArg !== null || currentSessionId !== null || loadedResultId !== null);
  shownArg = route === 'studio' ? arg : null;
  // The library loads at boot. Returning to Studio from another surface
  // reloads it, so sessions added there in this tab (a backup import in
  // Settings, a Practice save, a Home upload) appear without a page reload.
  if (route === 'studio' && shownRoute !== null && shownRoute !== 'studio' && studioLibrary) {
    void studioLibrary.refresh();
  }
  shownRoute = route;
  Object.keys(ROUTES).forEach((name) => {
    const view = document.getElementById(ROUTES[name]);
    if (view) view.classList.toggle('hidden', name !== route);
  });
  if (homeCustomizeBtn) {
    homeCustomizeBtn.classList.toggle('hidden', route !== 'home');
  }
  if (route === 'studio' && arg) {
    const cmp = compareLogic.parseCompareArg(arg);
    if (cmp) {
      openCompare(cmp.aId, cmp.bId);
    } else {
      exitCompare();
      if (arg !== currentSessionId) {
        loadSession(arg);
      } else {
        studioLoadGeneration = studioLoadGeneration + 1;
      }
    }
  } else {
    const toreDown = exitCompare();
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
  const target = 'studio/' + sessionId;
  if (window.location.hash.replace(/^#/, '') === target) {
    applyRoute('studio', sessionId); // hash unchanged — no hashchange will fire
  } else {
    window.location.hash = target; // triggers hashchange -> applyRoute
  }
}


function exitCompare() {
  const wasActive = !!compareState
    || !!(compare && compare.isActive());
  if (wasActive) {
    studioLoadGeneration = studioLoadGeneration + 1;
  }
  compareState = null;
  if (compare) compare.clear();
  for (const artifact of compareArtifacts) artifact.release();
  compareArtifacts = [];
  return wasActive;
}

async function openCompare(aId: string, bId: string) {
  if (compareState && compareState.aId === aId && compareState.bId === bId
    && compare && compare.isActive()) {
    return;
  }
  exitCompare();
  const loadToken = studioLoadGeneration + 1;
  studioLoadGeneration = loadToken;
  currentJobId = null;
  currentSessionId = null;
  audio.pause();
  hideResults();
  if (!await reportRuntimeAgreed(loadToken, () => openCompare(aId, bId))) return;
  compareState = { aId, bId };
  standInForReport(readingSkeleton('the comparison'));

  let a;
  let b;
  try {
    [a, b] = await Promise.all([application.getSession(aId), application.getSession(bId)]);
  } catch (err) {
    if (loadToken !== studioLoadGeneration) return; // superseded
    compareState = null;
    hideResults();
    showLibraryPage(true);
    notices.problem('Couldn\'t open the comparison', errorMessage(err));
    return;
  }
  if (loadToken !== studioLoadGeneration) return; // superseded
  const resolved = await Promise.allSettled([a.has_audio ? application.sessionAudio(aId) : null, b.has_audio ? application.sessionAudio(bId) : null]);
  const failed = resolved.find(result => result.status === 'rejected');
  const artifacts = resolved.map(result => result.status === 'fulfilled' ? result.value : null);
  if (failed) {
    for (const artifact of artifacts) artifact?.release();
    if (loadToken === studioLoadGeneration) {compareState = null; hideResults(); showLibraryPage(true); notices.problem('Couldn\'t load the audio', errorMessage(failed.reason));}
    return;
  }
  if (loadToken !== studioLoadGeneration) {for (const artifact of artifacts) artifact?.release(); return;}
  compareArtifacts = artifacts.filter((artifact): artifact is AudioArtifact => artifact !== null);
  standInForReport(null);
  const targets = b.result.targets || a.result.targets;
  compare.render({
    a: sessionModel(aId, a, artifacts[0]),
    b: sessionModel(bId, b, artifacts[1]),
    targets, margins: b.result.near_margins || a.result.near_margins,
    onClose: () => {
      window.history.replaceState(null, '', '#studio');
      applyRoute('studio', null); // replaceState fires no hashchange
      studioLibrary.focusCompare();
    },
    onReanalyze: id => void rerunSession(id, jobId => {
      if (compare.isActive()) window.location.hash = compareLogic.compareArg(jobId, id === aId ? bId : aId);
    }),
  });
}

export const app = {
  getRealtimeConfig,
  openSession,
  setHomeHandlers(handlers: HomeHandlers) { homeHandlers = handlers; },
};

studio.setHandlers({status: notices.problem, header: shell.setBack, back: closeSession, upload: triggerUpload,
  remove() { if (currentSessionId) deleteSession(currentSessionId); },
  reanalyze: reanalyzeOpen, canReanalyze: transport.canReanalyze});
sketchPanel.setHandlers({
  onPlay() {
    audio.pause();
    transport.setPlaying(false);
  },
  onStatus: notices.problem,
});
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
  playerHost.classList.add('hidden');
  timelineContainer.classList.add('hidden');
  mainContent.classList.add('hidden');
  loadedResultId = null;
  standInForReport(null);
  transport.setReanalyze(false);
  studio.clear();
  sketchPanel.clear();
  phraseCards.clear();
  transcript.clear();
}



if ('serviceWorker' in navigator) void registerPackageWorker().catch(error => console.warn('Service worker registration failed:', error));
