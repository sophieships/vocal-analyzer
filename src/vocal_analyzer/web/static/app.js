/**
 * Main application — wires upload, analysis, audio playback, timeline,
 * and summary together.
 */

(function() {
  'use strict';

  // ── API error envelope ──────────────────────────────
  // Read `message` first; fall back to `error` so a dashboard
  // talking to an older server still produces a sensible string.
  // `data.detail` is FastAPI's default validation shape — kept as a
  // last-resort fallback in case any 422 path is ever served outside
  // the structured-envelope handler.
  function readApiError(data, fallback) {
    if (!data) return fallback;
    return data.message || data.error || data.detail || fallback;
  }

  // DOM elements
  const uploadBtn = document.getElementById('upload-btn');
  const emptyUploadBtn = document.getElementById('empty-upload-btn');
  const fileInput = document.getElementById('file-input');
  const statusText = document.getElementById('status-text');
  const loadingBar = document.getElementById('loading-bar');
  const dropOverlay = document.getElementById('drop-overlay');
  const playerBar = document.getElementById('player-bar');
  const playBtn = document.getElementById('play-btn');
  const timeDisplay = document.getElementById('time-display');
  const speedBtn = document.getElementById('speed-btn');
  const scrubEl = document.getElementById('scrub');
  const scrubFill = scrubEl ? scrubEl.querySelector('i') : null;
  const scrubHead = scrubEl ? scrubEl.querySelector('b') : null;
  const reanalyzeBtn = document.getElementById('reanalyze-btn');
  const transportTitle = document.getElementById('transport-title');
  const transportMeta = document.getElementById('transport-meta');
  const timelineContainer = document.getElementById('timeline-container');
  const mainContent = document.getElementById('main-content');
  const emptyState = document.getElementById('empty-state');
  const dashboard = document.getElementById('dashboard');
  const sidebarToggle = document.getElementById('sidebar-toggle');

  // ── Sidebar collapse + persistence ─────────────────
  // Persist the collapsed/expanded state across reloads so the user's last
  // choice survives both upload cycles and full refreshes.

  const SIDEBAR_STORAGE_KEY = 'vocal-analyzer.sidebar.collapsed';

  function safeStorageGet(key) {
    try {
      return window.localStorage.getItem(key);
    } catch (_err) {
      return null;
    }
  }

  function safeStorageSet(key, value) {
    try {
      window.localStorage.setItem(key, value);
    } catch (_err) {
      // localStorage may be unavailable (private mode, quota); collapse
      // state is best-effort, never fatal.
    }
  }

  function setSidebarCollapsed(collapsed) {
    if (!dashboard || !sidebarToggle) return;
    dashboard.classList.toggle('sidebar-collapsed', collapsed);
    sidebarToggle.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
    sidebarToggle.title = collapsed ? 'Expand sidebar' : 'Collapse sidebar';
    safeStorageSet(SIDEBAR_STORAGE_KEY, collapsed ? '1' : '0');
  }

  if (sidebarToggle && dashboard) {
    const stored = safeStorageGet(SIDEBAR_STORAGE_KEY);
    if (stored === '1') {
      setSidebarCollapsed(true);
    }
    sidebarToggle.addEventListener('click', () => {
      setSidebarCollapsed(!dashboard.classList.contains('sidebar-collapsed'));
    });
  }

  // ── Settings form ───────────────────────────────────
  // Analysis defaults come from the shared server config. localStorage is
  // reserved for UI-only state such as the sidebar collapse flag.

  const settingsForm = document.getElementById('settings-form');
  const saveDefaultsBtn = document.getElementById('settings-save-defaults');
  let persistedConfig = null;

  // ── Whisper model selector ──────────────────────────
  // Populate the dropdown with the supported model list and the user's
  // saved default from /api/v1/config.

  const modelSelect = document.getElementById('settings-whisper-model');
  const backendSelect = document.getElementById('settings-whisper-backend');

  function populateSelect(select, values) {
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
      // Through the deduper: the gender-prefs resolver reads /config at boot
      // too, a few hundred ms earlier (home.js evaluates first and localhost
      // answers fast), so this read joins it via the short ttl. Every
      // /config PUT site invalidates the entry.
      if (window.vaDedupFetch) {
        payload = await window.vaDedupFetch.json(window.apiClient.getConfig(), { ttlMs: 5000 });
      } else {
        const resp = await fetch(window.apiClient.getConfig());
        if (!resp.ok) throw new Error('config fetch failed (' + resp.status + ')');
        payload = await resp.json();
      }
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
      const body = {};
      if (modelSelect) body.whisper_model = modelSelect.value;
      if (backendSelect) body.whisper_backend = backendSelect.value;
      try {
        const resp = await fetch(window.apiClient.getConfig(), {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        });
        const payload = await resp.json();
        if (!resp.ok) throw new Error(readApiError(payload, 'Failed to save defaults.'));
        persistedConfig = payload;
        // The deduper may hold a ttl'd /config read — drop it so the next
        // reader sees the saved defaults.
        if (window.vaDedupFetch) window.vaDedupFetch.invalidate(window.apiClient.getConfig());
        updateSaveDefaultsState();
        setStatus('Defaults saved.');
      } catch (err) {
        setStatus('Failed to save defaults: ' + err.message, true);
        updateSaveDefaultsState();
      }
    });
  }

  // ── Speaker references ──────────────────────────────

  const speakerRefField = document.getElementById(
    'settings-speaker-reference-field',
  );
  const speakerRefSelect = document.getElementById(
    'settings-speaker-reference',
  );
  const referenceList = document.getElementById('reference-list');
  const referenceForm = document.getElementById('reference-form');
  const referenceName = document.getElementById('reference-name');
  const referenceFile = document.getElementById('reference-file');
  const referenceStatus = document.getElementById('reference-status');

  function setReferenceStatus(message, isError) {
    if (!referenceStatus) return;
    referenceStatus.textContent = message || '';
    referenceStatus.style.color = isError ? 'var(--error)' : 'var(--text-dim)';
  }

  function renderReferences(references) {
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
      const resp = await fetch(window.apiClient.listReferences());
      if (!resp.ok) {
        setReferenceStatus('References unavailable.', true);
        return;
      }
      payload = await resp.json();
    } catch (_err) {
      setReferenceStatus('References unavailable.', true);
      return;
    }
    const references = Array.isArray(payload.references)
      ? payload.references
      : [];
    renderReferences(references);
  }

  async function deleteReference(name) {
    try {
      const resp = await fetch(window.apiClient.deleteReference(name), {
        method: 'DELETE',
      });
      if (!resp.ok) {
        const payload = await resp.json();
        throw new Error(readApiError(payload, 'Failed to delete reference.'));
      }
      setReferenceStatus('Reference deleted.');
      await refreshReferences();
    } catch (err) {
      setReferenceStatus(err.message, true);
    }
  }

  if (referenceForm) {
    referenceForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (!referenceName || !referenceFile || !referenceFile.files.length) {
        setReferenceStatus('Choose a name and audio file.', true);
        return;
      }
      const formData = new FormData();
      formData.append('name', referenceName.value);
      formData.append('file', referenceFile.files[0]);
      try {
        const resp = await fetch(window.apiClient.createReference(), {
          method: 'POST',
          body: formData,
        });
        const payload = await resp.json();
        if (!resp.ok) throw new Error(readApiError(payload, 'Failed to enroll reference.'));
        referenceForm.reset();
        setReferenceStatus('Reference enrolled.');
        await refreshReferences();
      } catch (err) {
        setReferenceStatus(err.message, true);
      }
    });
  }

  refreshReferences();

  // The redesigned Studio no longer mounts the legacy metric-tile container.
  // Keep the old summary renderer isolated until #323 can remove/relocate it,
  // but do not issue its docs-link boot request when its target DOM is absent.
  const legacyMetricTiles = document.getElementById('secondary-metrics');
  if (legacyMetricTiles && typeof window._fetchDocsLinks === 'function') {
    window._fetchDocsLinks();
  }

  function appendSettingsToFormData(formData) {
    if (!settingsForm) return;
    for (const element of settingsForm.elements) {
      if (!element.name) continue;
      if (element.type === 'checkbox') {
        formData.append(element.name, element.checked ? '1' : '0');
      } else if (element.value !== '') {
        formData.append(element.name, element.value);
      }
    }
  }

  function collectSettingsObject() {
    const settings = {};
    if (!settingsForm) return settings;
    for (const element of settingsForm.elements) {
      if (!element.name || element.disabled) continue;
      if (element.type === 'checkbox') {
        settings[element.name] = element.checked;
      } else if (element.value !== '') {
        settings[element.name] = element.value;
      }
    }
    return settings;
  }

  // ── transport meta ("5:12 · 44.1 kHz · analyzed May 28") ────────────────
  // Built from the stored analysis result, so the line is complete even when
  // the audio sidecar is gone (it used to carry only the duration plus a
  // "loaded from history" tag — no sample rate, no analyzed date).

  // Recording-card formatting comes from the shared vaRecFormat module —
  // the Studio header must use the same words as Home's rows and the rail.
  function clockTime(seconds) {
    return window.vaRecFormat.clock(seconds);
  }

  function metricValue(result, key) {
    const metrics = (result && result.metrics) || [];
    for (const m of metrics) {
      if (m && m.key === key && m.value != null) return m.value;
    }
    return null;
  }

  function formatSampleRate(sr) {
    if (!sr || isNaN(sr)) return null;
    const khz = sr / 1000;
    return (Number.isInteger(khz) ? String(khz) : khz.toFixed(1)) + ' kHz';
  }

  // "analyzed May 28" (with the year when it differs) — same date language
  // as the library rail.
  function analyzedDateLabel(timestamp) {
    const when = window.vaRecFormat.dateLabel(timestamp);
    return when ? 'analyzed ' + when : null;
  }

  function buildTransportMeta(payload) {
    const result = payload && payload.result;
    const parts = [];
    const durationSeconds = metricValue(result, 'duration_seconds');
    const duration = clockTime(
      durationSeconds != null ? durationSeconds : payload && payload.duration_seconds
    );
    if (duration) parts.push(duration);
    const sampleRate = formatSampleRate(metricValue(result, 'sample_rate'));
    if (sampleRate) parts.push(sampleRate);
    const when = analyzedDateLabel(payload && payload.timestamp);
    if (when) parts.push(when);
    return parts.length ? parts.join(' · ') : 'analyzed locally';
  }

  function formatTranscriptionMeta(result) {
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

  function getRealtimeConfig() {
    const settings = collectSettingsObject();
    const pitchFloor = Number(settings.pitch_floor || 75);
    const pitchCeiling = Number(settings.pitch_ceiling || 600);
    return {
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
      profile: persistedConfig && persistedConfig.goal_profile
        ? persistedConfig.goal_profile
        : undefined,
    };
  }

  // Controllers
  const audio = new AudioController();
  const timeline = new TimelineRenderer(document.getElementById('timeline-canvas'));
  const transcript = new SyncTranscript(document.getElementById('transcript-card'));

  // Timeline zoom toggle (Phrase default / Full).
  const timelineZoom = document.getElementById('timeline-zoom');
  function syncZoomButtons(mode) {
    if (!timelineZoom) return;
    timelineZoom.querySelectorAll('button[data-zoom]').forEach((b) => {
      b.classList.toggle('on', b.dataset.zoom === mode);
    });
  }
  if (timelineZoom) {
    timelineZoom.addEventListener('click', (e) => {
      const btn = e.target.closest('button[data-zoom]');
      if (!btn) return;
      syncZoomButtons(timeline.setZoomMode(btn.dataset.zoom));
    });
  }
  // Open each rendered timeline at the user's preferred default zoom (decision
  // #11: Phrase unless overridden in Settings → display.default_timeline_zoom).
  function applyPreferredZoom() {
    const prefs = window.vaPrefs && window.vaPrefs.get();
    const zoom = (prefs && prefs.display && prefs.display.default_timeline_zoom) || 'phrase';
    syncZoomButtons(timeline.setZoomMode(zoom));
  }
  let currentJobId = null;
  let currentSessionId = null;
  // { aId, bId } while an A/B compare view is mounted (see openCompare). Declared
  // here — not beside openCompare below — so the boot-time applyRoute (which can
  // reach exitCompare) doesn't touch it in its temporal dead zone.
  let compareState = null;
  // The job/session whose result is on screen — survives stopJobEvents()
  // nulling currentJobId, so Re-analyze knows what to re-run.
  let loadedResultId = null;
  let eventGeneration = 0;
  let realtimeDashboard = null;

  function beginRealtimePreview() {
    eventGeneration += 1;
    currentJobId = null;
    currentSessionId = null;
    showLoading(false);
    hideResults();
    emptyState.style.display = 'none';
  }

  function handleRealtimeFinalJob(jobId) {
    eventGeneration += 1;
    currentJobId = jobId;
    currentSessionId = null;
    setStatus('Final analysis running...');
    showLoading(true);
    subscribeToJob(jobId, { generation: eventGeneration });
  }

  // ── History sidebar + Studio library rail ─────────────────────────────
  //
  // The legacy sidebar (and its history list) is hidden on the redesigned
  // shell (`#analyzer-view .sidebar { display: none }`); the library rail
  // (window.VocalAnalyzerStudioLibrary) is the visible master list. The
  // sidebar instance stays wired (its load/rerun/export callbacks are the
  // eventual migration surface) but is never refreshed: refreshing it
  // paginated the ENTIRE session collection into an invisible list on every
  // boot, delete, and job completion.

  const history = new HistorySidebar(
    document.getElementById('history-list'),
    document.getElementById('history-empty'),
    {
      onLoad: loadSession,
      onRerun: rerunSession,
      onExportJson: exportSessionJson,
      onDownloadAudio: downloadSessionAudio,
      onDelete: deleteSession,
    }
  );

  // The status line last painted for a completed load, so cancelling an
  // in-flight load can restore truthful text instead of a stale "Loading…".
  let lastLoadedStatus = '';

  async function loadSession(sessionId) {
    await loadJob(sessionId, { session: true });
  }

  async function loadJob(jobId, options) {
    // Last click wins: rapid A→B picks race their fetches, and the loser
    // must not paint the pane (the deep-linked URL would say B while the
    // pane shows A). Window-scoped so the node test harnesses, which stub
    // `window`, see an ordinary property rather than a free identifier.
    const loadToken = (window.__studioLoadGeneration || 0) + 1;
    window.__studioLoadGeneration = loadToken;
    let data;
    try {
      setStatus(options && options.session ? 'Loading session...' : 'Loading result...');
      const resp = await fetch(
        options && options.session
          ? window.apiClient.getSession(jobId)
          : window.apiClient.getJob(jobId)
      );
      data = await resp.json();
      if (!resp.ok) throw new Error(readApiError(data, 'Failed to load result.'));
    } catch (err) {
      setStatus('Failed to load result: ' + err.message, true);
      return;
    }
    if (loadToken !== window.__studioLoadGeneration) return; // superseded

    const result = data.result;
    if (!result) {
      setStatus('Analysis is not complete yet.', true);
      return;
    }

    currentJobId = jobId;
    currentSessionId = options && options.session ? jobId : null;
    if (window.VocalAnalyzerStudioLibrary) window.VocalAnalyzerStudioLibrary.setActive(currentSessionId);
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

    if (data.has_audio === false) {
      // The server says there is nothing to play (e.g. a session saved before
      // audio persistence) — skip the doomed request and disable the transport.
      // Re-analyze needs the stored audio too, so it hides rather than
      // offering a re-run that can only fail.
      if (reanalyzeBtn) {
        reanalyzeBtn.disabled = true;
        reanalyzeBtn.style.display = 'none';
      }
      setTransportAudio(false, TRANSPORT_NO_AUDIO_NOTE);
      return;
    }
    try {
      // A session is persisted, but its originating job expires — so load a
      // session's audio from the session endpoint (symmetric with getSession
      // above). The job endpoint 404s once the job has expired, which left the
      // player stuck at "00:00 / 00:00" on history load.
      const audioUrl = options && options.session
        ? window.apiClient.getSessionAudio(jobId)
        : window.apiClient.getJobAudio(jobId);
      await audio.load(audioUrl);
      setTransportAudio(true);
    } catch (err) {
      setTransportAudio(false, TRANSPORT_NO_AUDIO_NOTE);
      setStatus('Failed to load audio: ' + err.message, true);
    }
  }

  function safeDownloadName(value, fallback) {
    const base = String(value || fallback || 'session')
      .replace(/[^a-z0-9._-]+/gi, '-')
      .replace(/^-+|-+$/g, '');
    return base || fallback || 'session';
  }

  function triggerDownload(url, filename) {
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
  }

  async function readResponseJson(resp, fallback) {
    const text = await resp.text();
    if (!text) return resp.ok ? null : { message: fallback };
    try {
      return JSON.parse(text);
    } catch (_err) {
      if (!resp.ok) return { message: fallback };
      throw new Error('Response was not valid JSON.');
    }
  }

  async function exportSessionJson(sessionId, filename) {
    try {
      const resp = await fetch(window.apiClient.getSession(sessionId));
      const payload = await readResponseJson(resp, 'Export request failed.');
      if (!resp.ok) throw new Error(readApiError(payload, 'Export request failed.'));
      if (!payload) throw new Error('Export response was empty.');
      const blob = new Blob([JSON.stringify(payload, null, 2) + '\n'], {
        type: 'application/json',
      });
      const url = URL.createObjectURL(blob);
      triggerDownload(url, safeDownloadName(filename, sessionId) + '.json');
      setTimeout(() => URL.revokeObjectURL(url), 0);
      setStatus('Exported session JSON.');
    } catch (err) {
      console.warn('Session export failed:', err);
      setStatus('Failed to export session JSON: ' + err.message, true);
    }
  }

  async function downloadSessionAudio(sessionId, filename) {
    const url = window.apiClient.getSessionAudio(sessionId);
    try {
      setStatus('Downloading session audio...');
      const probe = await fetch(url, { method: 'HEAD' });
      if (!probe.ok) {
        let payload = { message: 'Audio download failed.' };
        try {
          const errorResp = await fetch(url);
          payload = await readResponseJson(errorResp, 'Audio download failed.') || payload;
        } catch (_err) {
          // Keep the original HEAD failure as the user-facing error.
        }
        throw new Error(readApiError(payload, 'Audio download failed.'));
      }
      triggerDownload(url, safeDownloadName(filename, sessionId));
    } catch (err) {
      console.warn('Session audio download failed:', err);
      setStatus('Failed to download session audio: ' + err.message, true);
    }
  }

  async function rerunSession(sessionId) {
    setStatus('Re-running analysis...');
    showLoading(true);
    hideResults();
    eventGeneration += 1;

    const formData = new FormData();
    appendSettingsToFormData(formData);

    try {
      const resp = await fetch(window.apiClient.rerunSession(sessionId), {
        method: 'POST',
        body: formData,
      });
      const data = await resp.json();
      if (!resp.ok) {
        setStatus(readApiError(data, 'Re-run failed.'), true);
        showLoading(false);
        return;
      }

      currentJobId = data.job_id;
      currentSessionId = null;
      subscribeToJob(data.job_id, { generation: eventGeneration });
    } catch (err) {
      setStatus('Re-run failed: ' + err.message, true);
      showLoading(false);
    }
  }

  // Close the open recording and return Studio to its library default —
  // the transport's back control and deletion of the open session both land
  // here. Stays on the Studio surface: with the library rail always visible,
  // "back" means "put the recording down", not "leave the room".
  function closeSession() {
    // Invalidate any in-flight load so it can't paint the pane after close.
    window.__studioLoadGeneration = (window.__studioLoadGeneration || 0) + 1;
    eventGeneration += 1;
    currentJobId = null;
    currentSessionId = null;
    audio.pause();
    showLoading(false);
    hideResults();
    emptyState.style.display = '';
    if (window.VocalAnalyzerStudioLibrary) window.VocalAnalyzerStudioLibrary.setActive(null);
    // Drop the deep link without adding a history entry.
    if (window.location.hash.replace(/^#/, '').indexOf('analyze/') === 0) {
      window.history.replaceState(null, '', '#analyze');
    }
  }

  const closeSessionBtn = document.getElementById('close-session-btn');
  if (closeSessionBtn) closeSessionBtn.addEventListener('click', closeSession);

  async function deleteSession(sessionId, opts) {
    // Errored takes aren't saved sessions — say what is actually being deleted.
    const confirmCopy = opts && opts.errored
      ? 'Delete this failed analysis? This also removes its audio.'
      : 'Delete this session?';
    if (!window.confirm(confirmCopy)) return;

    try {
      const resp = await fetch(window.apiClient.deleteSession(sessionId), { method: 'DELETE' });
      if (!resp.ok && resp.status !== 404) {
        // Surface the server's structured reason, not a generic shrug. An auth
        // refusal routes to the shared "set your key in Settings" copy (the
        // same path errored-row deletes take).
        const payload = await readResponseJson(resp, 'Failed to delete session.');
        const authMsg = window.vaAuthFetch
          && window.vaAuthFetch.authErrorMessage(resp.status);
        setStatus(authMsg || readApiError(payload, 'Failed to delete session.'), true);
        return;
      }
    } catch (err) {
      console.warn('Session delete failed:', err);
      setStatus('Failed to delete session: network error.', true);
      return;
    }

    if (currentSessionId === sessionId) closeSession();
    // Deleting a session that is half of an open compare must not error the
    // surface: tear the compare view down, return to the library default, and
    // drop the now-dangling compare deep link.
    if (window.VocalAnalyzerStudioCompare && window.VocalAnalyzerStudioCompare.involves(sessionId)) {
      exitCompare();
      hideResults();
      emptyState.style.display = '';
      if (window.location.hash.replace(/^#/, '').indexOf('analyze/') === 0) {
        window.history.replaceState(null, '', '#analyze');
      }
    }
    if (window.VocalAnalyzerStudioLibrary) {
      // Optimistically drop the row now the server confirmed the delete, then
      // reconcile with the fetched list — so a transient refresh failure can't
      // leave a confirmed-gone row on screen (#347).
      window.VocalAnalyzerStudioLibrary.removeLocal(sessionId);
      window.VocalAnalyzerStudioLibrary.refresh();
    }
  }

  // Retry a failed analysis: POST the analyze go-signal (the same endpoint the
  // held-take Save uses — it now accepts errored jobs too), then drop the
  // errored row optimistically and watch the re-queued job run. On completion
  // subscribeToJob refreshes the library, so the retried take reappears as a
  // saved session. #348.
  const retriesInFlight = new Set();
  async function retryErroredJob(jobId) {
    // In-flight guard: a double-click must not send a second POST whose losing
    // 409 would read as a scary failure AFTER the first retry succeeded. The
    // row's controls also disable (setErroredBusy) for the request's duration.
    if (retriesInFlight.has(jobId)) return;
    retriesInFlight.add(jobId);
    if (window.VocalAnalyzerStudioLibrary) {
      window.VocalAnalyzerStudioLibrary.setErroredBusy(jobId, true);
    }
    setStatus('Retrying analysis...');
    try {
      const resp = await fetch(window.apiClient.analyzeHeldJob(jobId), { method: 'POST' });
      if (!resp.ok) {
        const payload = await readResponseJson(resp, 'Retry failed.');
        // A structured 409 saying the job is already on its way (another tab's
        // retry won the transition) is benign: proceed exactly as if this
        // request had queued it. `done` means it already finished — the library
        // refresh below repaints it as a saved session.
        const conflictStatus = resp.status === 409
          && payload && payload.details && payload.details.status;
        const benign = conflictStatus === 'queued'
          || conflictStatus === 'analyzing'
          || conflictStatus === 'transcribing'
          || conflictStatus === 'done';
        if (!benign) {
          // Route auth refusals to the shared "set your key in Settings" copy.
          const authMsg = window.vaAuthFetch
            && window.vaAuthFetch.authErrorMessage(resp.status);
          setStatus(authMsg || readApiError(payload, 'Retry failed.'), true);
          if (window.VocalAnalyzerStudioLibrary) {
            window.VocalAnalyzerStudioLibrary.setErroredBusy(jobId, false);
          }
          return;
        }
        if (conflictStatus === 'done') {
          if (window.VocalAnalyzerStudioLibrary) {
            window.VocalAnalyzerStudioLibrary.removeErrored(jobId);
            window.VocalAnalyzerStudioLibrary.refresh();
          }
          setStatus('Analysis already completed.');
          return;
        }
      }
    } catch (err) {
      console.warn('Retry failed:', err);
      setStatus('Failed to retry analysis: network error.', true);
      if (window.VocalAnalyzerStudioLibrary) {
        window.VocalAnalyzerStudioLibrary.setErroredBusy(jobId, false);
      }
      return;
    } finally {
      retriesInFlight.delete(jobId);
    }
    // The job is queued again — drop the errored row now (this also clears the
    // busy flag), then watch it run.
    if (window.VocalAnalyzerStudioLibrary) {
      window.VocalAnalyzerStudioLibrary.removeErrored(jobId);
    }
    eventGeneration += 1;
    currentJobId = jobId;
    currentSessionId = null;
    showLoading(true);
    subscribeToJob(jobId, { generation: eventGeneration });
  }

  if (window.VocalAnalyzerStudioLibrary) {
    window.VocalAnalyzerStudioLibrary.init({
      onSelect: (sessionId) => openSession(sessionId),
      onDelete: (sessionId, opts) => deleteSession(sessionId, opts),
      onRetry: (jobId) => retryErroredJob(jobId),
      // The rail's Compare affordance opens the A/B deep link (shareable,
      // reload-safe) with the pair the rail suggested via vaCompareLogic.
      onCompare: (aId, bId) => {
        window.location.hash = window.vaCompareLogic.compareArg(aId, bId);
      },
    });
  }

  // ── Upload ──────────────────────────────────────────

  function triggerUpload() { fileInput.click(); }

  uploadBtn.addEventListener('click', triggerUpload);
  emptyUploadBtn.addEventListener('click', triggerUpload);

  fileInput.addEventListener('change', () => {
    if (fileInput.files.length > 0) handleFile(fileInput.files[0]);
  });

  // Drag and drop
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
    if (e.dataTransfer.files.length > 0) handleFile(e.dataTransfer.files[0]);
  });

  async function handleFile(file) {
    // Validate extension
    const ext = file.name.split('.').pop().toLowerCase();
    if (!['wav', 'mp3', 'aiff', 'aif'].includes(ext)) {
      setStatus('Unsupported format. Use WAV, MP3, or AIFF.', true);
      return;
    }

    // Results render on the Analyze surface; route there before processing.
    navigate('analyze');

    setStatus('Uploading...');
    showLoading(true);
    hideResults();
    eventGeneration += 1;

    const formData = new FormData();
    formData.append('file', file);
    appendSettingsToFormData(formData);

    try {
      const resp = await fetch(window.apiClient.uploadAnalysis(), { method: 'POST', body: formData });
      const data = await resp.json();
      if (!resp.ok) {
        setStatus(readApiError(data, 'Upload failed.'), true);
        showLoading(false);
        return;
      }

      currentJobId = data.job_id;
      subscribeToJob(data.job_id, { generation: eventGeneration });
    } catch (err) {
      setStatus('Upload failed: ' + err.message, true);
      showLoading(false);
    }
  }

  // ── Job events ──────────────────────────────────────

  function isEventCurrent(jobId, eventState) {
    return currentJobId === jobId && eventState.generation === eventGeneration;
  }

  function stopJobEvents(message, isError) {
    currentJobId = null;
    setStatus(message, isError);
    showLoading(false);
  }

  // Follow the job's SSE stream through the shared watcher (vaJobEvents):
  // progress frames are parse-guarded there (a keepalive frame used to throw
  // in this file's unguarded JSON.parse and freeze the status line), and
  // native reconnects are capped.
  function subscribeToJob(jobId, eventState) {
    if (!isEventCurrent(jobId, eventState)) return;
    const watcher = window.vaJobEvents.watchJob(jobId, {
      onProgress(data) {
        if (!isEventCurrent(jobId, eventState)) {
          watcher.close();
          return;
        }
        setStatus(data.message || data.phase || 'Analyzing...');
      },
      onDone: async () => {
        // Live-refresh the library on ANY job completion — including
        // background jobs the user isn't currently viewing — before the
        // foreground gate below. Fixes the "no sessions until reload" bug
        // (the gate used to skip the refresh for non-current jobs).
        if (window.VocalAnalyzerStudioLibrary) window.VocalAnalyzerStudioLibrary.refresh();
        if (window.VocalAnalyzerHome && typeof window.VocalAnalyzerHome.reload === 'function') {
          window.VocalAnalyzerHome.reload();
        }
        if (!isEventCurrent(jobId, eventState)) return;
        stopJobEvents('Analysis done', false);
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
        // A job that errors — including a retried job failing AGAIN — must
        // reappear in the library's "Needs attention" group (retry removed its
        // errored row optimistically). Mirror the onDone refresh, before the
        // foreground gate: a background job's failure must repaint the rail too.
        if (window.VocalAnalyzerStudioLibrary) window.VocalAnalyzerStudioLibrary.refresh();
        if (!isEventCurrent(jobId, eventState)) return;
        let message = info.exhausted
          ? 'Lost connection to the analyzer — reload to retry.'
          : info.message || 'Analysis failed';
        if (info.payload) {
          try {
            message = readApiError(info.payload, message);
          } catch (_err) {
            /* keep the watcher's message */
          }
        }
        stopJobEvents(message, true);
        if (realtimeDashboard && realtimeDashboard.markFinalError) {
          realtimeDashboard.markFinalError(message);
        }
      },
    });
  }

  // ── Results loading ─────────────────────────────────

  function setSummaryFallbackState(message) {
    const bays = document.getElementById('studio-bays');
    if (!bays) return;
    bays.replaceChildren();
    const placeholder = document.createElement('p');
    placeholder.textContent = message;
    placeholder.className = 'text-fog2';
    placeholder.style.padding = '1.5rem 0';
    bays.appendChild(placeholder);
  }

  async function renderResultPayload(result) {
    playerBar.classList.remove('hidden');
    timelineContainer.classList.remove('hidden');
    mainContent.classList.remove('hidden');
    emptyState.style.display = 'none';
    // Studio resolves the effective gender-coding flag synchronously from the
    // resolver's cache — make sure it's populated (ready() never rejects and
    // is a no-op after the first load).
    if (window.vaGenderPrefs) await window.vaGenderPrefs.ready();
    await new Promise((resolve) => requestAnimationFrame(resolve));

    const renderWarnings = [];

    let timelineRendered = false;
    try {
      timeline.setData(result.timeline, result.ranges, result.targets);
      timelineRendered = true;
    } catch (err) {
      timelineContainer.classList.add('hidden');
      renderWarnings.push('Timeline unavailable: ' + err.message);
    }
    // Open at the preferred zoom only after a successful render, and outside the
    // try so a zoom hiccup is never misreported as the timeline being unavailable.
    if (timelineRendered) applyPreferredZoom();

    try {
      window.VocalAnalyzerStudio.render(result);
    } catch (err) {
      setSummaryFallbackState('Summary unavailable: ' + err.message);
      renderWarnings.push('Summary unavailable: ' + err.message);
    }

    try {
      if (result.transcript && result.transcript.segments && result.transcript.segments.length) {
        transcript.setData(result.transcript, result.ranges);
      } else {
        transcript.clear();
      }
    } catch (err) {
      transcript.clear();
      renderWarnings.push('Transcript unavailable: ' + err.message);
    }

    // Phrase-consistency chips over the transcript (additive DOM; a no-op when
    // the recording carries no pitch contour or no target band). Degrades
    // without a transcript — the reads render, just without word names.
    try {
      if (window.VocalAnalyzerPhraseChips) window.VocalAnalyzerPhraseChips.render(result);
    } catch (err) {
      if (window.VocalAnalyzerPhraseChips) window.VocalAnalyzerPhraseChips.clear();
      renderWarnings.push('Phrase consistency unavailable: ' + err.message);
    }

    updateTimeDisplay();

    if (result.transcript_status && result.transcript_status.message) {
      renderWarnings.push(result.transcript_status.message);
    }
    if (typeof transportMeta !== 'undefined' && transportMeta) {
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

  async function loadResults(jobId) {
    let data;
    try {
      const resp = await fetch(window.apiClient.getJob(jobId));
      data = await resp.json();
      if (!resp.ok) throw new Error(readApiError(data, 'Failed to fetch analysis results.'));
      if (!data.result) throw new Error('Analysis is not complete yet.');
    } catch (err) {
      setPlayIcon(false);
      setStatus('Failed to fetch analysis results: ' + err.message, true);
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
    // No library refresh here: the only caller is the job watcher's onDone,
    // which already refreshed it — a second pass double-fetched /sessions.

    try {
      await audio.load(window.apiClient.getJobAudio(jobId));
      setTransportAudio(true);
    } catch (err) {
      setTransportAudio(false, TRANSPORT_NO_AUDIO_NOTE);
      setStatus('Failed to load audio: ' + err.message, true);
    }
    return true;
  }

  // ── Player controls ─────────────────────────────────

  // Honest transport state: when a recording has no playable audio (a session
  // saved before audio persistence, or a failed load) the play/speed/scrub
  // controls are disabled and the bar says so, instead of rendering a
  // full-featured player that silently does nothing (UX review F2/N4).
  const TRANSPORT_NO_AUDIO_NOTE = 'playback unavailable for this recording';
  let transportAudioAvailable = false;

  function setPlayIcon(playing) {
    playBtn.textContent = playing ? '❙❙' : '▶';
  }

  function setTransportAudio(available, note) {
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
    // Quiet no-audio state: the time slot says so once, and the disabled
    // play control explains on hover/for AT — the meta line stays clean for
    // the duration · sample rate · analyzed date facts.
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
      setStatus('Playback failed: ' + err.message, true);
    }
  });

  speedBtn.addEventListener('click', () => {
    const next = audio.cycleSpeed();
    speedBtn.textContent = next + 'x';
  });

  // The transport scrubber is a real control, not decoration: click or drag
  // anywhere on the track to seek (pointer capture keeps the drag alive when
  // the cursor leaves the 4px track).
  function seekTo(time) {
    audio.seek(time);
    timeline.setCursorTime(time);
    transcript.update(time);
    updateTimeDisplay();
  }

  if (scrubEl) {
    const seekFromPointer = (clientX) => {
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

    // Keyboard operation of the same slider: arrows nudge ±1 s (±5 s with
    // Shift), Home/End jump to the bounds. seekTo() runs updateScrub(), so
    // aria-valuenow/valuetext stay in sync on a key seek just as they do on a
    // pointer seek. The step/clamp math lives in vaScrubLogic (node-tested);
    // a non-seek key returns null and the event is left alone (Tab still works).
    scrubEl.addEventListener('keydown', (e) => {
      if (!transportAudioAvailable || !audio.duration) return;
      const next = window.vaScrubLogic.seekTimeFromKey(
        e.key, e.shiftKey, audio.currentTime, audio.duration
      );
      if (next === null) return;
      e.preventDefault();
      seekTo(next);
    });
  }

  // "Re-analyze" re-runs the loaded recording with the current sidebar
  // settings — previously a dead, unwired button in the transport.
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

  function formatTime(s) {
    if (!s || isNaN(s)) return '00:00';
    const m = Math.floor(s / 60);
    const sec = Math.floor(s % 60);
    return m.toString().padStart(2, '0') + ':' + sec.toString().padStart(2, '0');
  }

  // ── Surface routing (Home · Analyze · Practice; Benchmarks is dev-only) ──
  //
  // Hash-based SPA routing replaces the old two-tab toggle. Each route maps to
  // one view container; Benchmarks is kept out of the primary nav and reached
  // only via #benchmarks (the footer dev link). Unknown hashes fall back to the
  // default route.

  const ROUTES = {
    home: 'home-view',
    analyze: 'analyzer-view',
    practice: 'practice-view',
    settings: 'settings-view',
    benchmarks: 'benchmark-view',
  };
  const DEFAULT_ROUTE = 'home';
  const analyzerView = document.getElementById('analyzer-view');
  const routeLinks = document.querySelectorAll('[data-route]');
  const headerCustomizeBtn = document.getElementById('header-customize-btn');

  // Hash shape: #<route> or #analyze/<session-id> (a deep link into Studio).
  // The arg segment is opaque to every other surface — their isActive checks
  // compare the full hash against their own bare route name and stay false.
  function parseRoute() {
    const raw = (window.location.hash || '').replace(/^#/, '');
    const slash = raw.indexOf('/');
    const name = slash === -1 ? raw : raw.slice(0, slash);
    const arg = slash === -1 ? null : raw.slice(slash + 1);
    // Own-property check, not ROUTES[name]: a bare object literal would treat
    // inherited keys (#toString, #constructor, ...) as valid routes and blank
    // every view. Unknown hashes fall back to the default route.
    return Object.prototype.hasOwnProperty.call(ROUTES, name)
      ? { route: name, arg: arg || null }
      : { route: DEFAULT_ROUTE, arg: null };
  }

  function currentRoute() {
    return parseRoute().route;
  }

  function applyRoute(route, arg) {
    Object.keys(ROUTES).forEach((name) => {
      const view = document.getElementById(ROUTES[name]);
      if (view) view.classList.toggle('hidden', name !== route);
    });
    routeLinks.forEach((link) => {
      link.classList.toggle('active', link.dataset.route === route);
    });
    if (headerCustomizeBtn) {
      // Customize drives layout editing on Home only — home.js is the sole
      // surface that wires header-customize-btn; studio.js/practice.js never
      // reference it, so on those routes the button did nothing. Show it only
      // where it acts, matching the Home-only Customize the user docs describe
      // (#438). Settings/benchmarks were already excluded by the old check.
      headerCustomizeBtn.classList.toggle('hidden', route !== 'home');
    }
    if (route === 'analyze' && arg) {
      // Deep link: #analyze/<a>/vs/<b> opens A/B compare; #analyze/<id> loads a
      // single session (reload-safe, shareable). parseCompareArg returns null
      // for a plain id, so existing single-session links are unaffected.
      const cmp = window.vaCompareLogic && window.vaCompareLogic.parseCompareArg(arg);
      if (cmp) {
        openCompare(cmp.aId, cmp.bId);
      } else {
        exitCompare();
        if (arg !== currentSessionId) {
          loadSession(arg);
        } else {
          // Re-asserting the already-open session (rail A -> B -> A before
          // B's fetch resolves, or Back) must cancel any in-flight load:
          // without this bump the pane would keep B's late paint under A's
          // hash, and the skip above means nothing re-loads A. The status
          // line gets A's completed-load text back (the cancelled load's
          // "Loading session…" would otherwise linger).
          window.__studioLoadGeneration = (window.__studioLoadGeneration || 0) + 1;
          if (lastLoadedStatus) setStatus(lastLoadedStatus);
        }
      }
    } else {
      // Any bare/other route (including bare #analyze) leaves compare mode.
      // Restore the library default at the teardown moment — even when the
      // destination is another surface (the analyzer view is hidden there, so
      // the reset is invisible, but it keeps a later bare #analyze from
      // landing on a blank pane: openCompare hid the empty state). The guards
      // make this a no-op whenever a session or job is loaded or in flight,
      // so a bare #analyze hashchange can never clobber an uploaded result.
      const toreDown = exitCompare();
      if (toreDown && !currentSessionId && !loadedResultId && !currentJobId) {
        hideResults();
        emptyState.style.display = '';
      }
    }
    if (route === 'benchmarks' && typeof BenchmarkDashboard !== 'undefined') {
      BenchmarkDashboard.activate();
    }
  }

  function navigate(route) {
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
  const bootRoute = parseRoute();
  applyRoute(bootRoute.route, bootRoute.arg);

  // Theme toggle (initial theme already set pre-paint by theme.js).
  const themeToggleBtn = document.getElementById('theme-toggle');
  if (themeToggleBtn && window.vaTheme) {
    themeToggleBtn.addEventListener('click', () => window.vaTheme.toggle());
  }

  // Live mic renders on the Analyze surface, so route there first. Upload just
  // opens the file picker; routing happens in handleFile once a file is chosen
  // (so cancelling the picker doesn't navigate away).
  const liveModeBtn = document.getElementById('live-mode-btn');
  if (liveModeBtn) liveModeBtn.addEventListener('click', () => navigate('analyze'));

  // Load the shared preferences store once at boot so later surfaces and the
  // Settings page read from a warm cache. Failure is non-fatal here.
  if (window.vaPrefs && typeof window.vaPrefs.load === 'function') {
    window.vaPrefs.load().catch((err) => {
      console.warn('Failed to load preferences at boot', err);
    });
  }

  // Open a saved session on the Analyze surface (Home's "Open in Studio"
  // rows and the Studio library rail) via its deep link, so the selection
  // survives reloads and the URL is shareable.
  function openSession(sessionId) {
    const target = 'analyze/' + sessionId;
    if (window.location.hash.replace(/^#/, '') === target) {
      applyRoute('analyze', sessionId); // hash unchanged — no hashchange will fire
    } else {
      window.location.hash = target; // triggers hashchange -> applyRoute
    }
  }

  // ── A/B compare mode ──────────────────────────────────────────────────────
  //
  // A separate Studio mode reached only via the #analyze/<a>/vs/<b> deep link.
  // The compare view is additive DOM (compare.js owns its own section); this
  // coordinator hides the single-session detail panes while it's up and
  // restores them on exit, so the single-session render — and its golden
  // snapshot — is untouched. (`compareState` is declared with the other Studio
  // state vars above to keep it out of the boot-time applyRoute's dead zone.)

  // Build the model compare.js renders from a getSession payload. Headlines are
  // derived from the stored result's metrics (the same scalars GET /sessions
  // denormalizes) so the compare view needs no second round trip.
  function sessionModel(id, payload) {
    const result = (payload && payload.result) || {};
    return {
      id,
      title: (payload && (payload.filename || payload.label)) || 'Recording',
      dateLabel: window.vaRecFormat.dateLabel(payload && payload.timestamp),
      durationSeconds: metricValue(result, 'duration_seconds'),
      headlines: {
        f0: metricValue(result, 'f0'),
        formant_dispersion: metricValue(result, 'formant_dispersion'),
        pitch_expressiveness: metricValue(result, 'pitch_expressiveness'),
      },
      metrics: result.metrics || [],
      timeline: result.timeline || null,
      ranges: result.ranges || null,
      hasAudio: payload && payload.has_audio !== false,
      audioUrl: window.apiClient.getSessionAudio(id),
    };
  }

  // Tear down an open compare view. Returns true when something was actually
  // torn down, so callers can restore the Studio's library default only then.
  function exitCompare() {
    const wasActive = !!compareState
      || !!(window.VocalAnalyzerStudioCompare && window.VocalAnalyzerStudioCompare.isActive());
    // Only a real compare teardown invalidates the shared generation:
    // compareState is set synchronously before openCompare's first await, so
    // an in-flight compare fetch always implies wasActive. Bumping
    // unconditionally would also cancel an unrelated in-flight single-session
    // or job load on every bare route change, stranding the pane on
    // "Loading…" with nothing left to paint it.
    if (wasActive) {
      window.__studioLoadGeneration = (window.__studioLoadGeneration || 0) + 1;
    }
    compareState = null;
    if (window.VocalAnalyzerStudioCompare) window.VocalAnalyzerStudioCompare.clear();
    return wasActive;
  }

  async function openCompare(aId, bId) {
    // Re-entering the same compare is a no-op — don't re-fetch on a redundant
    // hashchange (e.g. applyRoute firing for an unchanged hash).
    if (compareState && compareState.aId === aId && compareState.bId === bId
      && window.VocalAnalyzerStudioCompare && window.VocalAnalyzerStudioCompare.isActive()) {
      return;
    }
    // Clear any prior compare, then claim a fresh generation so this request
    // supersedes any in-flight single-session/job load as well.
    exitCompare();
    const loadToken = (window.__studioLoadGeneration || 0) + 1;
    window.__studioLoadGeneration = loadToken;
    currentJobId = null;
    currentSessionId = null;
    audio.pause();
    hideResults();
    compareState = { aId, bId };
    emptyState.style.display = 'none';
    if (window.VocalAnalyzerStudioLibrary) window.VocalAnalyzerStudioLibrary.setActive(null);
    setStatus('Loading compare…');

    async function fetchSession(id, which) {
      const resp = await fetch(window.apiClient.getSession(id));
      const data = await resp.json();
      if (!resp.ok) throw new Error(readApiError(data, 'Failed to load ' + which + '.'));
      if (!data.result) throw new Error(which + ' is not analyzed yet.');
      return data;
    }

    let a;
    let b;
    try {
      [a, b] = await Promise.all([fetchSession(aId, 'take A'), fetchSession(bId, 'take B')]);
    } catch (err) {
      if (loadToken !== window.__studioLoadGeneration) return; // superseded
      compareState = null;
      emptyState.style.display = '';
      setStatus('Failed to open compare: ' + err.message, true);
      return;
    }
    if (loadToken !== window.__studioLoadGeneration) return; // superseded

    if (!window.VocalAnalyzerStudioCompare) {
      // compare.js failed to load — restore the library default under the
      // error, like the fetch-failure path, so the pane isn't left blank.
      compareState = null;
      emptyState.style.display = '';
      setStatus('Compare view unavailable.', true);
      return;
    }
    const targets = (b.result && b.result.targets) || (a.result && a.result.targets) || null;
    window.VocalAnalyzerStudioCompare.render({
      a: sessionModel(aId, a),
      b: sessionModel(bId, b),
      targets,
      // Drop the compare deep link in place (like closeSession) — Back should
      // not re-enter the compare the user just closed.
      onClose: () => {
        window.history.replaceState(null, '', '#analyze');
        applyRoute('analyze', null); // replaceState fires no hashchange
      },
    });
    setStatus('Comparing takes.');
  }

  window.VocalAnalyzerApp = {
    beginRealtimePreview,
    getRealtimeConfig,
    handleRealtimeFinalJob,
    openSession,
    readApiError,
    setStatus,
  };

  if (window.RealtimeDashboard && typeof window.RealtimeDashboard.init === 'function') {
    realtimeDashboard = window.RealtimeDashboard.init();
  }

  // ── Keyboard shortcuts ──────────────────────────────

  function isAnalyzerActive() {
    return !analyzerView || !analyzerView.classList.contains('hidden');
  }

  document.addEventListener('keydown', (e) => {
    if (e.target.tagName === 'INPUT' || e.target.tagName === 'SELECT') return;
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

  // ── Helpers ─────────────────────────────────────────

  function setStatus(msg, isError) {
    statusText.textContent = msg;
    statusText.style.color = isError ? 'var(--error)' : 'var(--text-2)';
  }

  function showLoading(show) {
    loadingBar.classList.toggle('hidden', !show);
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
    if (window.VocalAnalyzerStudio) window.VocalAnalyzerStudio.clear();
    if (window.VocalAnalyzerPhraseChips) window.VocalAnalyzerPhraseChips.clear();
    transcript.clear();
  }

  window._renderResultPayload = renderResultPayload;

  // Register the app-shell service worker (feature-detected, non-fatal). It
  // caches the shell + static assets so the installed PWA opens to an offline
  // card instead of a browser error page when the host (Mac / tailscale) is
  // unreachable. It never caches /api, the SSE streams, or the realtime
  // WebSocket — see sw.js. Registered from the shell's root path so its scope
  // is the whole app.
  if ('serviceWorker' in navigator) {
    window.addEventListener('load', function () {
      navigator.serviceWorker.register('sw.js').catch(function (err) {
        console.warn('Service worker registration failed:', err);
      });
    });
  }

})();
