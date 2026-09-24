import {HistorySidebar} from './history';
import {SyncTranscript} from './transcript';
import {AudioController} from './audio';
import {TimelineRenderer} from './timeline';
import {studio} from './studio';
import {studioLibrary} from './studio-library';
import {compare} from './compare';
import type {CompareSide} from './types';
import * as phraseChips from './phrase-consistency';
import * as scrubLogic from './scrub-logic';
import * as compareLogic from './compare-logic';
import * as recFormat from '../recordings-format';
import {prefs} from '../prefs';
import {genderPrefs} from '../gender-prefs';
import {theme} from '../theme';
import {home} from '../home';
import {BenchmarkDashboard} from '../benchmarks';
import {realtimeDashboard as realtimeModule} from '../realtime-dashboard';
import {jobEvents, type JobHandlers} from '../job-events';
import {registerPackageWorker} from '../packages/register';
import {errorMessage, triggerDownload} from '../dom-helpers';
import {readViewState, writeViewState} from '../view-storage';
import {application, applicationMode, device} from '../application/bootstrap';
import {createStudioStatus} from './status-region';
import {confirmRuntimeDownload} from '../runtime-consent';
import {audioPrivacy} from '../audio-privacy';
import {ApplicationError} from '../application/contracts';
import {sessionHeadlines} from '../application/headlines';
import type {AnalysisReport, Contracts} from '../application/contracts';
import type {AudioArtifact} from '../application/operations';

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


const uploadBtn = element<HTMLButtonElement>('upload-btn');
const emptyUploadBtn = element<HTMLButtonElement>('empty-upload-btn');
element<HTMLElement>('audio-privacy').textContent = audioPrivacy();
const fileInput = element<HTMLInputElement>('file-input');
const loadingBar = element<HTMLElement>('loading-bar');
const studioStatusRegion = element<HTMLElement>('studio-status');
const studioStatus = createStudioStatus({
  region: studioStatusRegion,
  text: element<HTMLElement>('status-text'),
  retry: element<HTMLButtonElement>('status-retry-btn'),
  cancel: element<HTMLButtonElement>('cancel-analysis-btn'),
  dismiss: element<HTMLButtonElement>('status-dismiss-btn'),
}, {
  retry: jobId => { void retryErroredJob(jobId); },
  async cancel() {
    if (!currentJobId) return;
    studioStatus.setCancelBusy(true);
    try {await application.cancelJob(currentJobId);}
    catch (error) {setStatus(errorMessage(error), true);}
    finally {studioStatus.setCancelBusy(false);}
  },
});
if (device) {
  void device().then(operations => { studioStatus.followRuntimeDownload(operations); },
    // Surfaces that use the application report a storage or release failure themselves.
    error => console.warn('Runtime download status unavailable', error));
}
const dropOverlay = element<HTMLElement>('drop-overlay');
const playerBar = element<HTMLElement>('player-bar');
const playBtn = element<HTMLButtonElement>('play-btn');
const timeDisplay = element<HTMLElement>('time-display');
const speedBtn = element<HTMLButtonElement>('speed-btn');
const scrubEl = element<HTMLElement>('scrub');
const scrubFill = scrubEl ? scrubEl.querySelector('i') : null;
const scrubHead = scrubEl ? scrubEl.querySelector('b') : null;
const reanalyzeBtn = element<HTMLButtonElement>('reanalyze-btn');
const transportTitle = element<HTMLElement>('transport-title');
const transportMeta = element<HTMLElement>('transport-meta');
const timelineContainer = element<HTMLElement>('timeline-container');
const mainContent = element<HTMLElement>('main-content');
const emptyState = element<HTMLElement>('empty-state');
const dashboard = element<HTMLElement>('dashboard');
// Studio's phone layout, the sm breakpoint in app.css; jsdom has no matchMedia.
const phoneLayout = typeof window.matchMedia === 'function' ? window.matchMedia('(max-width: 639px)') : null;
// The library page's scroll position when a row or Compare opened `arg`'s report, and the one
// Back restores.
let libraryReturn: {arg: string; scrollY: number} | null = null;
let returnScrollY: number | null = null;
const sidebarToggle = element<HTMLButtonElement>('sidebar-toggle');


const SIDEBAR_STORAGE_KEY = 'vocal-analyzer.sidebar.collapsed';

function setSidebarCollapsed(collapsed: boolean) {
  if (!dashboard || !sidebarToggle) return;
  dashboard.classList.toggle('sidebar-collapsed', collapsed);
  sidebarToggle.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
  sidebarToggle.title = collapsed ? 'Expand sidebar' : 'Collapse sidebar';
  writeViewState(SIDEBAR_STORAGE_KEY, collapsed ? '1' : '0');
}

if (sidebarToggle && dashboard) {
  const stored = readViewState(SIDEBAR_STORAGE_KEY);
  if (stored === '1') {
    setSidebarCollapsed(true);
  }
  sidebarToggle.addEventListener('click', () => {
    setSidebarCollapsed(!dashboard.classList.contains('sidebar-collapsed'));
  });
}


const settingsForm = element<HTMLFormElement>('settings-form');
const saveDefaultsBtn = element<HTMLButtonElement>('settings-save-defaults');
let persistedConfig: Contracts["AppConfig"] | null = null;


const modelSelect = element<HTMLSelectElement>('settings-whisper-model');
const backendSelect = element<HTMLSelectElement>('settings-whisper-backend');

function populateSelect(select: HTMLSelectElement | null, values: string[]) {
  if (!select) return;
  select.replaceChildren();
  for (const name of values) {
    const option = document.createElement('option');
    option.value = name;
    option.textContent = name;
    select.appendChild(option);
  }
}

async function initWhisperModelOptions() {
  if (!modelSelect && !backendSelect) return;
  let payload;
  try {
    payload = await application.getConfig();
  } catch (_err) {
    setStatus('Failed to load defaults.', true);
    return;
  }

  const models = Array.isArray(payload.supported_models)
    ? payload.supported_models
    : [];
  const backends = Array.isArray(payload.supported_backends)
    ? payload.supported_backends
    : [];
  const defaultModel = payload.whisper_model || models[0] || '';
  const defaultBackend = payload.whisper_backend || backends[0] || '';
  persistedConfig = payload;

  populateSelect(modelSelect, models);
  populateSelect(backendSelect, backends);

  if (modelSelect && defaultModel) modelSelect.value = defaultModel;
  if (backendSelect && defaultBackend) backendSelect.value = defaultBackend;
  updateSaveDefaultsState();
  if (applicationMode === 'browser') {modelSelect.closest('label')?.setAttribute('hidden', ''); backendSelect.closest('label')?.setAttribute('hidden', ''); saveDefaultsBtn.hidden = true;}
}

initWhisperModelOptions();

function updateSaveDefaultsState() {
  if (!saveDefaultsBtn || !persistedConfig) return;
  const modelUnchanged = !modelSelect
    || modelSelect.value === persistedConfig.whisper_model;
  const backendUnchanged = !backendSelect
    || backendSelect.value === persistedConfig.whisper_backend;
  saveDefaultsBtn.disabled = modelUnchanged && backendUnchanged;
}

if (settingsForm) {
  settingsForm.addEventListener('change', updateSaveDefaultsState);
}

if (saveDefaultsBtn) {
  saveDefaultsBtn.addEventListener('click', async () => {
    if (!modelSelect && !backendSelect) return;
    saveDefaultsBtn.disabled = true;
    const body: Contracts["ConfigUpdate"] = {};
    if (modelSelect) body.whisper_model = modelSelect.value;
    if (backendSelect) body.whisper_backend = backendSelect.value;
    try {
      persistedConfig = await application.updateConfig(body);
      updateSaveDefaultsState();
      setStatus('Defaults saved.');
    } catch (err) {
      setStatus('Failed to save defaults: ' + errorMessage(err), true);
      updateSaveDefaultsState();
    }
  });
}


const speakerRefField = element<HTMLElement>('settings-speaker-reference-field');
const speakerRefSelect = element<HTMLSelectElement>('settings-speaker-reference');
const referenceList = element<HTMLElement>('reference-list');
const referenceForm = element<HTMLFormElement>('reference-form');
const referenceName = element<HTMLInputElement>('reference-name');
const referenceFile = element<HTMLInputElement>('reference-file');
const referenceStatus = element<HTMLElement>('reference-status');

function setReferenceStatus(message: string, isError = false) {
  if (!referenceStatus) return;
  referenceStatus.textContent = message || '';
  referenceStatus.style.color = isError ? 'var(--error)' : 'var(--text-dim)';
}

function renderReferences(references: Contracts["ReferenceList"]["references"]) {
  if (speakerRefSelect) {
    speakerRefSelect.replaceChildren();
    const off = document.createElement('option');
    off.value = '';
    off.textContent = 'Off';
    speakerRefSelect.appendChild(off);
  }
  if (referenceList) referenceList.replaceChildren();

  for (const ref of references) {
    if (!ref || typeof ref.name !== 'string' || !ref.name) continue;
    if (speakerRefSelect) {
      const option = document.createElement('option');
      option.value = ref.name;
      option.textContent = ref.name;
      speakerRefSelect.appendChild(option);
    }
    if (referenceList) {
      const item = document.createElement('li');
      item.className = 'reference-item';
      const name = document.createElement('span');
      name.textContent = ref.name;
      const del = document.createElement('button');
      del.type = 'button';
      del.className = 'history-action-delete';
      del.textContent = 'Delete';
      del.addEventListener('click', () => deleteReference(ref.name));
      item.append(name, del);
      referenceList.appendChild(item);
    }
  }
  if (speakerRefField) speakerRefField.hidden = references.length === 0;
  if (references.length === 0) setReferenceStatus('No references enrolled.');
}

async function refreshReferences() {
  let payload;
  try {
    payload = await application.listReferences();
  } catch (_err) {
    setReferenceStatus('References unavailable.', true);
    return;
  }
  const references = Array.isArray(payload.references)
    ? payload.references
    : [];
  renderReferences(references);
}

async function deleteReference(name: string) {
  try {
    await application.deleteReference(name);
    setReferenceStatus('Reference deleted.');
    await refreshReferences();
  } catch (err) {
    setReferenceStatus(errorMessage(err), true);
  }
}

if (referenceForm) {
  referenceForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!referenceName || !referenceFile || !referenceFile.files?.length) {
      setReferenceStatus('Choose a name and audio file.', true);
      return;
    }
    try {
      await application.createReference(referenceName.value, referenceFile.files[0]);
      referenceForm.reset();
      setReferenceStatus('Reference enrolled.');
      await refreshReferences();
    } catch (err) {
      setReferenceStatus(errorMessage(err), true);
    }
  });
}

refreshReferences();

async function collectSettingsObject() {
  return (await application.getConfig()).analysis_settings;
}


function clockTime(seconds: number | null | undefined) {
  return recFormat.clock(seconds);
}

function metricValue(result: AnalysisReport | null | undefined, key: string) {
  const metrics = (result && result.metrics) || [];
  for (const m of metrics) {
    if (m && m.key === key && m.value != null) return m.value;
  }
  return null;
}

function formatSampleRate(sr: number | null | undefined) {
  if (!sr || isNaN(sr)) return null;
  const khz = sr / 1000;
  return (Number.isInteger(khz) ? String(khz) : khz.toFixed(1)) + ' kHz';
}

function analyzedDateLabel(timestamp: string | undefined) {
  const when = recFormat.dateLabel(timestamp);
  return when ? 'analyzed ' + when : null;
}

function buildTransportMeta(payload: Pick<Contracts["Job"], "result" | "timestamp"> & {duration_seconds?: number | null}) {
  const result = payload && payload.result;
  const parts = [];
  const durationSeconds = metricValue(result, 'duration_seconds');
  const duration = clockTime(
    durationSeconds != null ? durationSeconds : payload.duration_seconds
  );
  if (duration) parts.push(duration);
  const sampleRate = formatSampleRate(metricValue(result, 'sample_rate'));
  if (sampleRate) parts.push(sampleRate);
  const when = analyzedDateLabel(payload && payload.timestamp);
  if (when) parts.push(when);
  return parts.length ? parts.join(' · ') : 'analyzed locally';
}

function formatTranscriptionMeta(result: AnalysisReport) {
  const status = result && result.transcript_status;
  if (!status || status.state !== 'available') return '';
  const requested = status.requested_backend || '';
  const resolved = status.backend || '';
  const model = status.model || (result.transcript && result.transcript.model_name) || '';
  const backend = requested && resolved && requested !== resolved
    ? requested + ' -> ' + resolved
    : (resolved || requested);
  const parts = [];
  if (model) parts.push(model);
  if (backend) parts.push(backend);
  return parts.length ? 'Whisper ' + parts.join(' · ') : '';
}

async function getRealtimeConfig(): Promise<Contracts["RealtimeStart"]> {
  const settings = await collectSettingsObject();
  const pitchFloor = Number(settings.pitch_floor || 75);
  const pitchCeiling = Number(settings.pitch_ceiling || 600);
  return {
    ...settings,
    schema_version: 'realtime-config-v1',
    channel_count: 1,
    pitch_floor_hz: Number.isFinite(pitchFloor) ? pitchFloor : 75,
    pitch_ceiling_hz: Number.isFinite(pitchCeiling) ? pitchCeiling : 600,
    enabled_metrics: [
      'levels',
      'pitch',
      'rolling_pitch',
      'sibilants',
      'quality',
      'resonance',
    ],
    rolling_window_s: 2.0,
    packet_duration_s: 0.02,
    profile: settings.goal_profile ?? undefined,
  };
}

const audio = new AudioController();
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

const timelineZoom = element<HTMLElement>('timeline-zoom');
function syncZoomButtons(mode: string) {
  if (!timelineZoom) return;
  timelineZoom.querySelectorAll<HTMLButtonElement>('button[data-zoom]').forEach((b) => {
    b.classList.toggle('on', b.dataset.zoom === mode);
  });
}
if (timelineZoom) {
  timelineZoom.addEventListener('click', (e) => {
    const btn = e.target instanceof Element ? e.target.closest<HTMLButtonElement>('button[data-zoom]') : null;
    if (!btn) return;
    syncZoomButtons(timeline.setZoomMode(btn.dataset.zoom ?? 'phrase'));
  });
}
function applyPreferredZoom() {
  const preferences = prefs.get();
  const zoom = (preferences && preferences.display && preferences.display.default_timeline_zoom) || 'phrase';
  syncZoomButtons(timeline.setZoomMode(zoom));
}
let currentJobId: string | null = null;
let currentSessionId: string | null = null;
let compareState: {aId: string; bId: string} | null = null;
let compareArtifacts: AudioArtifact[] = [];
let loadedResultId: string | null = null;
let eventGeneration = 0;
let realtimeDashboard: ReturnType<typeof realtimeModule.init> | null = null;

function beginRealtimePreview() {
  eventGeneration += 1;
  currentJobId = null;
  currentSessionId = null;
  showLoading(false);
  hideResults();
  // The live panel replaces the open recording but is not a report: the phone layout stays on
  // the library page, and the route drops the session so Back does not close the live take.
  emptyState.style.display = 'none';
  setStudioPage('library');
  shownArg = null;
  if (window.location.hash.replace(/^#/, '').indexOf('analyze/') === 0) {
    window.history.replaceState(null, '', '#analyze');
  }
}

function handleRealtimeFinalJob(jobId: string) {
  eventGeneration += 1;
  currentJobId = jobId;
  currentSessionId = null;
  setStatus('Final analysis running...');
  showLoading(true);
  subscribeToJob(jobId, { generation: eventGeneration });
}


const history = new HistorySidebar(
  element<HTMLElement>('history-list'),
  element<HTMLElement>('history-empty'),
  {
    onLoad: loadSession,
    onRerun: rerunSession,
    onExportJson: exportSessionJson,
    onDownloadAudio: downloadSessionAudio,
    onDelete: deleteSession,
  }
);

let lastLoadedStatus = '';

async function loadSession(sessionId: string) {
  await loadJob(sessionId, { session: true });
}

async function loadJob(jobId: string, options?: {session?: boolean}) {
  const loadToken = (studioLoadGeneration || 0) + 1;
  studioLoadGeneration = loadToken;
  let data;
  try {
    setStatus(options && options.session ? 'Loading session...' : 'Loading result...');
    data = options && options.session
      ? await application.getSession(jobId)
      : await application.getJob(jobId);
  } catch (err) {
    setStatus('Failed to load result: ' + errorMessage(err), true);
    return;
  }
  if (loadToken !== studioLoadGeneration) return; // superseded

  const result = data.result;
  if (!result) {
    setStatus('Analysis is not complete yet.', true);
    return;
  }

  currentJobId = jobId;
  currentSessionId = options && options.session ? jobId : null;
  if (studioLibrary) studioLibrary.setActive(currentSessionId);
  eventGeneration += 1;
  lastLoadedStatus = (data.filename || 'Result')
    + (options && options.session ? ' - loaded from history' : ' - loaded');
  setStatus(lastLoadedStatus);
  if (typeof transportTitle !== 'undefined' && transportTitle) {
    transportTitle.textContent = data.filename || data.label || 'Current recording';
  }
  if (typeof transportMeta !== 'undefined' && transportMeta) {
    transportMeta.textContent = buildTransportMeta(data);
  }
  await renderResultPayload(result);
  loadedResultId = jobId;
  if (reanalyzeBtn) {
    reanalyzeBtn.disabled = false;
    reanalyzeBtn.style.display = '';
  }

  if ("has_audio" in data && data.has_audio === false) {
    audio.pause();
    currentAudioArtifact?.release();
    currentAudioArtifact = null;
    if (reanalyzeBtn) {
      reanalyzeBtn.disabled = true;
      reanalyzeBtn.style.display = 'none';
    }
    setTransportAudio(false, TRANSPORT_NO_AUDIO_NOTE);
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
    setTransportAudio(true);
  } catch (err) {
    setTransportAudio(false, TRANSPORT_NO_AUDIO_NOTE);
    audio.pause();
    currentAudioArtifact?.release();
    currentAudioArtifact = null;
    setStatus('Failed to load audio: ' + errorMessage(err), true);
  }
}

function safeDownloadName(value: string | null | undefined, fallback?: string) {
  const base = String(value || fallback || 'session')
    .replace(/[^a-z0-9._-]+/gi, '-')
    .replace(/^-+|-+$/g, '');
  return base || fallback || 'session';
}

async function exportSessionJson(sessionId: string, filename?: string) {
  try {
    const blob = await application.exportSession(sessionId);
    const url = URL.createObjectURL(blob);
    triggerDownload(url, safeDownloadName(filename, sessionId) + '.json');
    setTimeout(() => URL.revokeObjectURL(url), 0);
    setStatus('Exported session JSON.');
  } catch (err) {
    console.warn('Session export failed:', err);
    setStatus('Failed to export session JSON: ' + errorMessage(err), true);
  }
}

async function downloadSessionAudio(sessionId: string, filename?: string) {
  try {
    setStatus('Downloading session audio...');
    const artifact = await application.sessionAudio(sessionId);
    triggerDownload(artifact.url, safeDownloadName(filename, sessionId));
    setTimeout(() => artifact.release(), 0);
  } catch (err) {
    console.warn('Session audio download failed:', err);
    setStatus('Failed to download session audio: ' + errorMessage(err), true);
  }
}

async function rerunSession(sessionId: string) {
  if (!await runtimeAgreed('re-run')) return;
  setStatus('Re-running analysis...');
  showLoading(true);
  hideResults();
  eventGeneration += 1;

  try {
    const data = await application.rerunSession(sessionId, await collectSettingsObject());

    currentJobId = data.job_id;
    currentSessionId = null;
    subscribeToJob(data.job_id, { generation: eventGeneration });
  } catch (err) {
    setStatus('Re-run failed: ' + errorMessage(err), true);
    showLoading(false);
  }
}

function closeSession() {
  const openId = currentSessionId;
  shownArg = null;
  studioLoadGeneration = (studioLoadGeneration || 0) + 1;
  eventGeneration += 1;
  currentJobId = null;
  currentSessionId = null;
  audio.pause();
  currentAudioArtifact?.release();
  currentAudioArtifact = null;
  showLoading(false);
  hideResults();
  showEmptyState(true, openId);
  if (studioLibrary) studioLibrary.setActive(null);
  if (window.location.hash.replace(/^#/, '').indexOf('analyze/') === 0) {
    window.history.replaceState(null, '', '#analyze');
  }
}

const closeSessionBtn = element<HTMLButtonElement>('close-session-btn');
if (closeSessionBtn) closeSessionBtn.addEventListener('click', closeSession);

async function deleteSession(sessionId: string, opts?: {errored?: boolean}) {
  const confirmCopy = opts && opts.errored
    ? 'Delete this failed analysis? This also removes its audio.'
    : 'Delete this session?';
  if (!window.confirm(confirmCopy)) return;

  try {
    await application.deleteSession(sessionId);
  } catch (err) {
    console.warn('Session delete failed:', err);
    setStatus('Failed to delete session: network error.', true);
    return;
  }

  if (currentSessionId === sessionId) closeSession();
  if (compare && compare.involves(sessionId)) {
    exitCompare();
    closeSession();
  }
  if (studioLibrary) {
    studioLibrary.removeLocal(sessionId);
    studioLibrary.refresh();
  }
}

const retriesInFlight = new Set();
async function retryErroredJob(jobId: string) {
  if (retriesInFlight.has(jobId)) return;
  retriesInFlight.add(jobId);
  if (!await runtimeAgreed('retry')) { retriesInFlight.delete(jobId); return; }
  if (studioLibrary) {
    studioLibrary.setErroredBusy(jobId, true);
  }
  setStatus('Retrying analysis...');
  try {
    await application.submitHeldJob(jobId);
  } catch (error) {
    const status = error instanceof ApplicationError ? error.details?.status : undefined;
    if (!['queued', 'analyzing', 'transcribing', 'done'].includes(String(status))) {
      setStatus('Failed to retry analysis: ' + errorMessage(error), true);
      studioLibrary.setErroredBusy(jobId, false);
      return;
    }
    if (status === 'done') {
      studioLibrary.removeErrored(jobId);
      void studioLibrary.refresh();
      setStatus('Analysis already completed.');
      return;
    }
  } finally {
    retriesInFlight.delete(jobId);
  }
  if (studioLibrary) {
    studioLibrary.removeErrored(jobId);
  }
  eventGeneration += 1;
  currentJobId = jobId;
  currentSessionId = null;
  showLoading(true);
  subscribeToJob(jobId, { generation: eventGeneration });
}

if (studioLibrary) {
  studioLibrary.init({
    onSelect: (sessionId) => {
      libraryReturn = {arg: sessionId, scrollY: window.scrollY};
      openSession(sessionId);
    },
    onDelete: (sessionId, opts) => deleteSession(sessionId, opts),
    onRetry: (jobId) => retryErroredJob(jobId),
    onCompare: (aId, bId) => {
      const target = compareLogic.compareArg(aId, bId);
      libraryReturn = {arg: target.slice('analyze/'.length), scrollY: window.scrollY};
      window.location.hash = target;
    },
  });
}


function triggerUpload() { fileInput.click(); }

uploadBtn.addEventListener('click', triggerUpload);
emptyUploadBtn.addEventListener('click', triggerUpload);

fileInput.addEventListener('change', () => {
  if (fileInput.files?.length) handleFile(fileInput.files[0]);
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
  if (e.dataTransfer?.files.length) handleFile(e.dataTransfer.files[0]);
});

// The first analysis on a device downloads the analysis runtime, so an upload,
// a re-run or a retry asks first. False when the user declined or the check failed.
async function runtimeAgreed(verb: string) {
  try {
    return await confirmRuntimeDownload('studio', notice => { studioStatusRegion.after(notice); }, verb);
  } catch (err) {
    setStatus('The analysis runtime could not be checked: ' + errorMessage(err), true);
    return false;
  }
}

async function handleFile(file: File) {
  const ext = file.name.split('.').pop()!.toLowerCase();
  if (!['wav', 'mp3', 'aiff', 'aif'].includes(ext)) {
    setStatus('Unsupported format. Use WAV, MP3, or AIFF.', true);
    return;
  }

  // A file dropped on another page asks in Studio. Opening Studio keeps the open recording.
  if (shownRoute !== 'analyze') navigate('analyze');
  if (!await runtimeAgreed('analyze')) return;

  // An upload replaces the open recording, so the route drops its session first.
  closeSession();
  navigate('analyze');

  setStatus('Saving the recording…');
  showLoading(true);
  hideResults();
  eventGeneration += 1;

  try {
    const data = await application.startAnalysis(file, await collectSettingsObject());

    currentJobId = data.job_id;
    setStatus('Recording saved. Waiting for the analyzer to start…');
    subscribeToJob(data.job_id, { generation: eventGeneration });
  } catch (err) {
    setStatus('Upload failed: ' + errorMessage(err), true);
    showLoading(false);
  }
}


function isEventCurrent(jobId: string, eventState: {generation: number}) {
  return currentJobId === jobId && eventState.generation === eventGeneration;
}

function stopJobEvents() {
  currentJobId = null;
  showLoading(false);
}

function subscribeToJob(jobId: string, eventState: {generation: number}) {
  studioStatus.setCancellable(applicationMode === 'browser');
  if (!isEventCurrent(jobId, eventState)) return;
  const handlers: JobHandlers = {
    onProgress(data) {
      if (!isEventCurrent(jobId, eventState)) {
        watcher?.close();
        return;
      }
      studioStatus.jobProgress(data);
    },
    onDone: async () => {
      watcher?.close();
      if (studioLibrary) studioLibrary.refresh();
      if (home && typeof home.reload === 'function') {
        home.reload();
      }
      if (!isEventCurrent(jobId, eventState)) return;
      stopJobEvents();
      setStatus('Analysis finished.');
      const loaded = await loadResults(jobId);
      if (realtimeDashboard && realtimeDashboard.markFinalComplete && loaded) {
        realtimeDashboard.markFinalComplete();
      }
    },
    onError(info) {
      if (info.transient) {
        if (isEventCurrent(jobId, eventState)) setStatus('Connection interrupted. Reconnecting...');
        return;
      }
      watcher?.close();
      if (studioLibrary) studioLibrary.refresh();
      if (!isEventCurrent(jobId, eventState)) return;
      stopJobEvents();
      const message = studioStatus.jobFailed(jobId, info.exhausted ? {code: 'CONNECTION_LOST'} : info.payload);
      if (realtimeDashboard && realtimeDashboard.markFinalError) {
        realtimeDashboard.markFinalError(message);
      }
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
  playerBar.classList.remove('hidden');
  timelineContainer.classList.remove('hidden');
  mainContent.classList.remove('hidden');
  showEmptyState(false);
  if (genderPrefs) await genderPrefs.ready();
  await new Promise((resolve) => requestAnimationFrame(resolve));

  const renderWarnings = [];

  let timelineRendered = false;
  try {
    if (!result.timeline) throw new Error('No timeline data.');
    timeline.setData(result.timeline, result.ranges ?? {}, result.targets ?? {});
    timelineRendered = true;
  } catch (err) {
    timelineContainer.classList.add('hidden');
    renderWarnings.push('Timeline unavailable: ' + errorMessage(err));
  }
  if (timelineRendered) applyPreferredZoom();

  try {
    studio.render(result);
  } catch (err) {
    setSummaryFallbackState('Summary unavailable: ' + errorMessage(err));
    renderWarnings.push('Summary unavailable: ' + errorMessage(err));
  }

  try {
    if (result.transcript && result.transcript.segments && result.transcript.segments.length) {
      transcript.setData(result.transcript, result.ranges);
    } else {
      transcript.clear();
    }
  } catch (err) {
    transcript.clear();
    renderWarnings.push('Transcript unavailable: ' + errorMessage(err));
  }

  try {
    if (phraseChips) phraseChips.render(result);
  } catch (err) {
    if (phraseChips) phraseChips.clear();
    renderWarnings.push('Phrase consistency unavailable: ' + errorMessage(err));
  }

  updateTimeDisplay();

  if (result.transcript_status && result.transcript_status.message) {
    renderWarnings.push(result.transcript_status.message);
  }
  if (typeof transportMeta !== 'undefined' && transportMeta) {
    transportMeta.title = result.analysis_settings
      ? 'Analysis settings used: ' + Object.entries(result.analysis_settings)
        .map(([key, value]) => key + ': ' + (value == null ? 'none' : value)).join('; ')
      : 'Analysis settings were not recorded for this result.';
    const transcriptionMeta = formatTranscriptionMeta(result);
    if (transcriptionMeta && !transportMeta.textContent.includes(transcriptionMeta)) {
      transportMeta.textContent = transportMeta.textContent
        ? transportMeta.textContent + ' · ' + transcriptionMeta
        : transcriptionMeta;
    }
  }

  if (renderWarnings.length) {
    setStatus('Results loaded with warnings. ' + renderWarnings.join(' '), true);
  }
}

async function loadResults(jobId: string) {
  let data;
  try {
    data = await application.getJob(jobId);
    if (!data.result) throw new Error('Analysis is not complete yet.');
  } catch (err) {
    setPlayIcon(false);
    setStatus('Failed to fetch analysis results: ' + errorMessage(err), true);
    return false;
  }

  if (typeof transportTitle !== 'undefined' && transportTitle) {
    transportTitle.textContent = data.filename || data.label || 'Current recording';
  }
  if (
    typeof transportMeta !== 'undefined' && transportMeta
    && typeof buildTransportMeta === 'function'
  ) {
    transportMeta.textContent = buildTransportMeta(data);
  }
  await renderResultPayload(data.result);
  loadedResultId = jobId;
  if (reanalyzeBtn) reanalyzeBtn.disabled = false;

  try {
    const artifact = await application.jobAudio(jobId);
    audio.pause();
    currentAudioArtifact?.release();
    currentAudioArtifact = artifact;
    await audio.load(artifact.url);
    setTransportAudio(true);
  } catch (err) {
    setTransportAudio(false, TRANSPORT_NO_AUDIO_NOTE);
    audio.pause();
    currentAudioArtifact?.release();
    currentAudioArtifact = null;
    setStatus('Failed to load audio: ' + errorMessage(err), true);
  }
  return true;
}


const TRANSPORT_NO_AUDIO_NOTE = 'playback unavailable for this recording';
let transportAudioAvailable = false;

function setPlayIcon(playing: boolean) {
  playBtn.textContent = playing ? '❙❙' : '▶';
}

function setTransportAudio(available: boolean, note?: string) {
  transportAudioAvailable = available;
  playBtn.disabled = !available;
  speedBtn.disabled = !available;
  if (scrubEl) {
    scrubEl.classList.toggle('disabled', !available);
    scrubEl.setAttribute('aria-disabled', available ? 'false' : 'true');
  }
  if (available) {
    playBtn.title = 'Play/Pause';
    playBtn.setAttribute('aria-label', 'Play or pause');
    updateTimeDisplay();
    return;
  }
  setPlayIcon(false);
  timeDisplay.textContent = 'no audio';
  if (note) {
    playBtn.title = note;
    playBtn.setAttribute('aria-label', note);
  }
}

playBtn.addEventListener('click', async () => {
  if (!transportAudioAvailable) return;
  try {
    const playing = await audio.toggle();
    setPlayIcon(playing);
  } catch (err) {
    setPlayIcon(false);
    setStatus('Playback failed: ' + errorMessage(err), true);
  }
});

speedBtn.addEventListener('click', () => {
  const next = audio.cycleSpeed();
  speedBtn.textContent = next + 'x';
});

function seekTo(time: number) {
  audio.seek(time);
  timeline.setCursorTime(time);
  transcript.update(time);
  updateTimeDisplay();
}

if (scrubEl) {
  const seekFromPointer = (clientX: number) => {
    const rect = scrubEl.getBoundingClientRect();
    if (rect.width <= 0 || !audio.duration) return;
    const frac = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
    seekTo(frac * audio.duration);
  };
  let scrubbing = false;
  scrubEl.addEventListener('pointerdown', (e) => {
    if (!transportAudioAvailable) return;
    scrubbing = true;
    if (scrubEl.setPointerCapture && e.pointerId != null) {
      scrubEl.setPointerCapture(e.pointerId);
    }
    seekFromPointer(e.clientX);
  });
  scrubEl.addEventListener('pointermove', (e) => {
    if (scrubbing) seekFromPointer(e.clientX);
  });
  const endScrub = () => { scrubbing = false; };
  scrubEl.addEventListener('pointerup', endScrub);
  scrubEl.addEventListener('pointercancel', endScrub);

  scrubEl.addEventListener('keydown', (e) => {
    if (!transportAudioAvailable || !audio.duration) return;
    const next = scrubLogic.seekTimeFromKey(
      e.key, e.shiftKey, audio.currentTime, audio.duration
    );
    if (next === null) return;
    e.preventDefault();
    seekTo(next);
  });
}

if (reanalyzeBtn) {
  reanalyzeBtn.addEventListener('click', () => {
    const sourceId = currentSessionId || loadedResultId;
    if (sourceId) rerunSession(sourceId);
  });
}

audio.onTimeUpdate((time) => {
  timeline.setCursorTime(time);
  transcript.update(time);
  updateTimeDisplay();
});

audio.onEnded(() => {
  setPlayIcon(false);
  updateTimeDisplay();
});

timeline.onSeek((time) => {
  audio.seek(time);
  timeline.setCursorTime(time);
  transcript.update(time);
  updateTimeDisplay();
});

transcript.onSeek((time) => {
  audio.seek(time);
  timeline.setCursorTime(time);
  transcript.update(time);
  updateTimeDisplay();
});

function updateTimeDisplay() {
  timeDisplay.textContent = formatTime(audio.currentTime) + ' / ' + formatTime(audio.duration);
  updateScrub();
}

function updateScrub() {
  if (!scrubEl) return;
  const duration = audio.duration || 0;
  const frac = duration > 0 ? Math.max(0, Math.min(1, audio.currentTime / duration)) : 0;
  const pct = (frac * 100).toFixed(2) + '%';
  if (scrubFill) scrubFill.style.width = pct;
  if (scrubHead) scrubHead.style.left = pct;
  scrubEl.setAttribute('aria-valuemax', String(Math.round(duration)));
  scrubEl.setAttribute('aria-valuenow', String(Math.round(audio.currentTime || 0)));
  scrubEl.setAttribute(
    'aria-valuetext',
    formatTime(audio.currentTime) + ' of ' + formatTime(duration)
  );
}

function formatTime(s: number) {
  if (!s || isNaN(s)) return '00:00';
  const m = Math.floor(s / 60);
  const sec = Math.floor(s % 60);
  return m.toString().padStart(2, '0') + ':' + sec.toString().padStart(2, '0');
}


const ROUTES: Record<string, string> = {
  home: 'home-view',
  analyze: 'analyzer-view',
  practice: 'practice-view',
  settings: 'settings-view',
  benchmarks: 'benchmark-view',
};
const DEFAULT_ROUTE = 'home';
const analyzerView = element<HTMLElement>('analyzer-view');
const routeLinks = document.querySelectorAll<HTMLElement>('[data-route]');
const headerCustomizeBtn = element<HTMLButtonElement>('header-customize-btn');

function parseRoute() {
  const raw = (window.location.hash || '').replace(/^#/, '');
  const slash = raw.indexOf('/');
  const name = slash === -1 ? raw : raw.slice(0, slash);
  const arg = slash === -1 ? null : raw.slice(slash + 1);
  return Object.prototype.hasOwnProperty.call(ROUTES, name)
    ? { route: name, arg: arg || null }
    : { route: DEFAULT_ROUTE, arg: null };
}

function currentRoute() {
  return parseRoute().route;
}

// The route applyRoute last showed; null until the boot route is applied.
let shownRoute: string | null = null;
// The argument of the Studio route last shown: the open session, or the compare pair.
let shownArg: string | null = null;

function applyRoute(route: string, arg: string | null = null) {
  // Leaving #analyze/<arg> for #analyze (Back) closes the report the argument opened.
  const leavingReport = route === 'analyze' && !arg && shownRoute === 'analyze' && shownArg !== null;
  shownArg = route === 'analyze' ? arg : null;
  // The library loads at boot. Returning to Studio from another surface
  // reloads it, so sessions added there in this tab (a backup import in
  // Settings, a Practice save, a Home upload) appear without a page reload.
  if (route === 'analyze' && shownRoute !== null && shownRoute !== 'analyze' && studioLibrary) {
    void studioLibrary.refresh();
  }
  shownRoute = route;
  Object.keys(ROUTES).forEach((name) => {
    const view = document.getElementById(ROUTES[name]);
    if (view) view.classList.toggle('hidden', name !== route);
  });
  routeLinks.forEach((link) => {
    link.classList.toggle('active', link.dataset.route === route);
  });
  if (headerCustomizeBtn) {
    headerCustomizeBtn.classList.toggle('hidden', route !== 'home');
  }
  if (route === 'analyze' && arg) {
    const cmp = compareLogic && compareLogic.parseCompareArg(arg);
    if (cmp) {
      openCompare(cmp.aId, cmp.bId);
    } else {
      exitCompare();
      if (arg !== currentSessionId) {
        loadSession(arg);
      } else {
        studioLoadGeneration = (studioLoadGeneration || 0) + 1;
        if (lastLoadedStatus) setStatus(lastLoadedStatus);
      }
    }
  } else {
    const toreDown = exitCompare();
    if (leavingReport) {
      closeSession();
    } else if (toreDown && !currentSessionId && !loadedResultId && !currentJobId) {
      hideResults();
      showEmptyState(true);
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

const themeToggleBtn = element<HTMLButtonElement>('theme-toggle');
if (themeToggleBtn && theme) {
  themeToggleBtn.addEventListener('click', () => theme.toggle());
}

const liveModeBtn = element<HTMLButtonElement>('live-mode-btn');
if (liveModeBtn) liveModeBtn.addEventListener('click', () => navigate('analyze'));

if (prefs && typeof prefs.load === 'function') {
  prefs.load().catch((err) => {
    console.warn('Failed to load preferences at boot', err);
  });
}

function openSession(sessionId: string) {
  const target = 'analyze/' + sessionId;
  if (window.location.hash.replace(/^#/, '') === target) {
    applyRoute('analyze', sessionId); // hash unchanged — no hashchange will fire
  } else {
    window.location.hash = target; // triggers hashchange -> applyRoute
  }
}


function sessionModel(id: string, payload: Contracts["Session"], artifact: AudioArtifact | null): CompareSide {
  const result = payload.result;
  return {
    id,
    title: (payload && (payload.filename || payload.label)) || 'Recording',
    dateLabel: recFormat.dateLabel(payload && payload.timestamp),
    method_versions: result.method_versions,
    durationSeconds: metricValue(result, 'duration_seconds'),
    headlines: sessionHeadlines(result),
    metrics: result.metrics || [],
    timeline: result.timeline || null,
    ranges: result.ranges || null,
    hasAudio: payload && payload.has_audio !== false,
    audioUrl: artifact?.url,
  };
}

function exitCompare() {
  const wasActive = !!compareState
    || !!(compare && compare.isActive());
  if (wasActive) {
    studioLoadGeneration = (studioLoadGeneration || 0) + 1;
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
  const loadToken = (studioLoadGeneration || 0) + 1;
  studioLoadGeneration = loadToken;
  currentJobId = null;
  currentSessionId = null;
  audio.pause();
  hideResults();
  compareState = { aId, bId };
  showEmptyState(false);
  if (studioLibrary) studioLibrary.setActive(null);
  setStatus('Loading compare…');


  let a;
  let b;
  try {
    [a, b] = await Promise.all([application.getSession(aId), application.getSession(bId)]);
  } catch (err) {
    if (loadToken !== studioLoadGeneration) return; // superseded
    compareState = null;
    showEmptyState(true);
    setStatus('Failed to open compare: ' + errorMessage(err), true);
    return;
  }
  if (loadToken !== studioLoadGeneration) return; // superseded

  if (!compare) {
    compareState = null;
    showEmptyState(true);
    setStatus('Compare view unavailable.', true);
    return;
  }
  const resolved = await Promise.allSettled([a.has_audio ? application.sessionAudio(aId) : null, b.has_audio ? application.sessionAudio(bId) : null]);
  const failed = resolved.find(result => result.status === 'rejected');
  const artifacts = resolved.map(result => result.status === 'fulfilled' ? result.value : null);
  if (failed) {
    for (const artifact of artifacts) artifact?.release();
    if (loadToken === studioLoadGeneration) {compareState = null; showEmptyState(true); setStatus('Failed to load compare audio: ' + errorMessage(failed.reason), true);}
    return;
  }
  if (loadToken !== studioLoadGeneration) {for (const artifact of artifacts) artifact?.release(); return;}
  compareArtifacts = artifacts.filter((artifact): artifact is AudioArtifact => artifact !== null);
  const targets = b.result.targets || a.result.targets;
  compare.render({
    a: sessionModel(aId, a, artifacts[0]),
    b: sessionModel(bId, b, artifacts[1]),
    targets,
    onClose: () => {
      window.history.replaceState(null, '', '#analyze');
      applyRoute('analyze', null); // replaceState fires no hashchange
    },
  });
  // On phones the library page, and the Compare button with it, is hidden now.
  if (phoneLayout?.matches && document.activeElement === document.body) {
    element<HTMLElement>('studio-compare').querySelector('button')?.focus();
  }
  setStatus('Comparing takes.');
}

export const app = {
  beginRealtimePreview,
  getRealtimeConfig,
  handleRealtimeFinalJob,
  openSession,
  setStatus,
};

queueMicrotask(() => {realtimeDashboard = realtimeModule.init();});
studio.setStatusHandler(setStatus);


function isAnalyzerActive() {
  return !analyzerView || !analyzerView.classList.contains('hidden');
}

document.addEventListener('keydown', (e) => {
  if (e.target instanceof Element && (e.target.tagName === 'INPUT' || e.target.tagName === 'SELECT')) return;
  if (!isAnalyzerActive()) return;

  if (e.code === 'Space') {
    e.preventDefault();
    playBtn.click();
  } else if (e.code === 'ArrowLeft') {
    e.preventDefault();
    audio.seek(audio.currentTime - 5);
  } else if (e.code === 'ArrowRight') {
    e.preventDefault();
    audio.seek(audio.currentTime + 5);
  }
});


function setStatus(msg: string, isError = false) {
  studioStatus.show(msg, {error: isError});
}

function showLoading(show: boolean) {
  if (!show) studioStatus.setCancellable(false);
  loadingBar.classList.toggle('hidden', !show);
}

/** Shows or hides the detail pane's empty state; a hidden empty state means a report shows. */
function showEmptyState(visible: boolean, sessionId: string | null = null) {
  emptyState.style.display = visible ? '' : 'none';
  setStudioPage(visible ? 'library' : 'report', sessionId);
}

/**
 * Below the sm breakpoint Studio is two pages (#677), and app.css hides the one not shown.
 * Returning to the library restores its scroll position from before the row was opened and
 * focuses `sessionId`'s row.
 */
function setStudioPage(page: 'library' | 'report', sessionId: string | null = null) {
  if (dashboard.dataset.studioPage === page) return;
  dashboard.dataset.studioPage = page;
  const opened = page === 'report' && libraryReturn?.arg === shownArg ? libraryReturn : null;
  libraryReturn = null;
  if (!phoneLayout?.matches || !isAnalyzerActive()) {
    returnScrollY = null;
    return;
  }
  if (page === 'report') {
    returnScrollY = opened ? opened.scrollY : null;
    window.scrollTo(0, 0);
    // The opened row is hidden now; move focus to Back.
    if (opened && !playerBar.classList.contains('hidden')) closeSessionBtn.focus();
    return;
  }
  window.scrollTo(0, returnScrollY ?? 0);
  if (sessionId && studioLibrary) studioLibrary.focusRow(sessionId, {preventScroll: returnScrollY !== null});
  returnScrollY = null;
}

function hideResults() {
  playerBar.classList.add('hidden');
  timelineContainer.classList.add('hidden');
  mainContent.classList.add('hidden');
  loadedResultId = null;
  if (reanalyzeBtn) {
    reanalyzeBtn.disabled = true;
    reanalyzeBtn.style.display = '';
  }
  if (studio) studio.clear();
  if (phraseChips) phraseChips.clear();
  transcript.clear();
}



if ('serviceWorker' in navigator) void registerPackageWorker().catch(error => console.warn('Service worker registration failed:', error));
