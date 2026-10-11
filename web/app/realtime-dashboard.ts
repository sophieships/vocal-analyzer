import { application } from './application/bootstrap';
import { validate } from './application/contracts';
import type { Contracts } from './application/contracts';
import { app } from './studio/app';
import { recordingDownloadButton } from './dom-helpers';
import { confirmRuntimeDownload } from './runtime-consent';
import { realtimeClient } from './realtime-client';
import type { RealtimeController } from './realtime-client';
import * as practiceLogic from './practice-logic';

const LIVE_ERROR_CLASS = 'realtime-panel-error';
const LIVE_ACTIVE_CLASS = 'realtime-panel-active';
const LIVE_WARN_CLASS = 'realtime-panel-warn';

function byId<T extends HTMLElement = HTMLElement>(id: string): T {
  return document.getElementById(id) as T;
}

function formatHz(value: number | null | undefined) {
  if (value === null || value === undefined || Number.isNaN(value)) return '-- Hz';
  return Math.round(value) + ' Hz';
}

function formatDb(value: number | null | undefined) {
  if (value === null || value === undefined || !Number.isFinite(value)) return '-inf dBFS';
  return value.toFixed(1) + ' dBFS';
}

function percent(value: number) {
  return Math.max(0, Math.min(100, value * 100));
}

function createDashboard() {
  const panel = byId('realtime-panel');
  if (!panel) return null;

  const elements = {
    liveModeBtn: byId<HTMLButtonElement>('live-mode-btn'),
    startBtn: byId<HTMLButtonElement>('realtime-start-btn'),
    stopBtn: byId<HTMLButtonElement>('realtime-stop-btn'),
    discardBtn: byId<HTMLButtonElement>('realtime-discard-btn'),
    status: byId('realtime-status'),
    levelFill: byId('realtime-level-fill'),
    levelValue: byId('realtime-level-value'),
    pitchValue: byId('realtime-pitch-value'),
    voicingValue: byId('realtime-voicing-value'),
    rollingValue: byId('realtime-rolling-value'),
    rollingDetail: byId('realtime-rolling-detail'),
    backpressureValue: byId('realtime-backpressure-value'),
    clippingValue: byId('realtime-clipping-value'),
    resonancePanel: byId('realtime-resonance-panel'),
    f1Value: byId('realtime-f1-value'),
    f2Value: byId('realtime-f2-value'),
    dispersionValue: byId('realtime-dispersion-value'),
    exerciseSelect: byId<HTMLSelectElement>('realtime-exercise-select'),
    exerciseScore: byId('realtime-exercise-score'),
    exerciseDetail: byId('realtime-exercise-detail'),
  };
  let client: RealtimeController | null = null;
  let latestPacket: Contracts['RealtimePacket'] | null = null;
  let renderPending = false;
  let sessionToken = 0;
  let rollingWindowS = 2.0;
  let exercisesById = new Map<string, Contracts['ExerciseLibrary']['items'][number]>();
  let exerciseTally: practiceLogic.ScoreTally = { scored: 0, within: 0 };
  const exerciseGate = practiceLogic.createVoicingGate(2);
  let activeExercise: Contracts['ExerciseLibrary']['items'][number] | null = null;
  let exerciseLoadFailed = false;
  let exercisesRequested = false;
  let sessionRunning = false;

  function isCurrent(token: number) {
    return token === sessionToken;
  }

  function windowLabel() {
    return rollingWindowS.toFixed(1) + ' s window';
  }

  function setVisible(visible: boolean) {
    panel.classList.toggle('hidden', !visible);
    // The exercise library comes from the analysis runtime, which the browser build downloads
    // for it, so it is read when the panel first opens rather than on every page load.
    if (visible && !exercisesRequested) {
      exercisesRequested = true;
      void loadExercises();
    }
    if (visible && exerciseLoadFailed) {
      showExerciseLoadFailure();
    }
  }

  function setRunning(running: boolean) {
    sessionRunning = running;
    panel.classList.toggle(LIVE_ACTIVE_CLASS, running);
    elements.startBtn.disabled = running;
    elements.stopBtn.disabled = !running;
    elements.discardBtn.disabled = !running;
    if (elements.exerciseSelect) {
      elements.exerciseSelect.disabled = running;
    }
  }

  function setStatus(message: string, isError = false, options?: { syncApp?: boolean }) {
    elements.status.textContent = message;
    panel.classList.toggle(LIVE_ERROR_CLASS, Boolean(isError));
    if (
      (!options || options.syncApp !== false)
      && app
      && app.setStatus
    ) {
      app.setStatus(message, isError);
    }
  }
  function exerciseIdleDetail() {
    if (activeExercise || selectedExercise()) return 'waiting for frames';
    return sessionRunning ? 'recording' : 'live preview';
  }

  function resetReadouts() {
    latestPacket = null;
    elements.levelFill.style.width = '0%';
    elements.levelValue.textContent = '-inf dBFS';
    elements.pitchValue.textContent = '-- Hz';
    elements.voicingValue.textContent = 'idle';
    elements.voicingValue.title = '';
    elements.rollingValue.textContent = 'warming up';
    elements.rollingDetail.textContent = windowLabel();
    elements.backpressureValue.textContent = 'queue 0';
    elements.clippingValue.textContent = 'no clipping';
    elements.f1Value.textContent = '-- Hz';
    elements.f2Value.textContent = '-- Hz';
    elements.dispersionValue.textContent = '-- Hz';
    exerciseTally = { scored: 0, within: 0 };
    exerciseGate.reset();
    if (elements.exerciseScore) elements.exerciseScore.textContent = '--';
    if (elements.exerciseDetail) {
      elements.exerciseDetail.textContent = exerciseIdleDetail();
    }
    panel.classList.remove(LIVE_WARN_CLASS);
  }

  function showExerciseLoadFailure() {
    if (elements.exerciseDetail) {
      elements.exerciseDetail.textContent = 'exercise library unavailable';
    }
    setStatus('Exercise library unavailable; live preview only.', false, { syncApp: false });
  }

  function markExerciseLoadFailed() {
    exerciseLoadFailed = true;
    if (!panel.classList.contains('hidden')) {
      showExerciseLoadFailure();
    }
  }

  async function loadExercises() {
    if (!elements.exerciseSelect) {
      return;
    }
    try {
      const payload = await application.getExercises(() => confirmRuntimeDownload('live', (notice) => { panel.prepend(notice); }, 'continue'));
      exerciseLoadFailed = false;
      exercisesById = new Map(payload.items.map((exercise) => [exercise.id, exercise]));
      while (elements.exerciseSelect.options.length > 1) {
        elements.exerciseSelect.remove(1);
      }
      for (const exercise of payload.items) {
        const option = document.createElement('option');
        option.value = exercise.id;
        option.textContent = exercise.title;
        elements.exerciseSelect.appendChild(option);
      }
    } catch (_err) {
      exercisesById = new Map();
      markExerciseLoadFailed();
    }
  }

  function selectedExercise() {
    if (!elements.exerciseSelect) return null;
    const id = elements.exerciseSelect.value;
    return id ? exercisesById.get(id) || null : null;
  }

  function scheduleRender(packet: Contracts['RealtimePacket']) {
    const frame = packet.frame;
    const voiced = exerciseGate.accept(!!frame.voiced) && frame.f0_hz != null
      && !practiceLogic.pitchAmbiguous(frame);
    practiceLogic.accumulateExerciseScore(exerciseTally, packet.exercise, voiced);
    latestPacket = packet;
    if (renderPending) return;
    renderPending = true;
    requestAnimationFrame(() => {
      renderPending = false;
      renderPacket(latestPacket);
    });
  }

  function renderPacket(packet: Contracts['RealtimePacket'] | null) {
    if (!packet) return;
    const input = packet.input;
    const frame = packet.frame;
    const rolling = packet.rolling || null;
    const status = packet.status || {};
    const resonance = packet.resonance || null;

    const level = percent(input.peak || input.rms || 0);
    elements.levelFill.style.width = level + '%';
    elements.levelValue.textContent = formatDb(frame.peak_dbfs);
    elements.pitchValue.textContent = frame.voiced ? formatHz(frame.f0_hz) : '-- Hz';
    elements.voicingValue.textContent = frame.voiced ? 'voiced' : 'unvoiced';
    elements.voicingValue.title = frame.confidence
      ? frame.confidence + ' confidence'
      : '';
    if (rolling && rolling.window_duration_s) rollingWindowS = rolling.window_duration_s;
    if (rolling && rolling.median_f0_hz) {
      elements.rollingValue.textContent = formatHz(rolling.median_f0_hz);
      elements.rollingDetail.textContent = Math.round((rolling.percentage_voiced || 0) * 100)
        + '% voiced';
    } else {
      elements.rollingValue.textContent = 'warming up';
      elements.rollingDetail.textContent = windowLabel();
    }

    const droppedPackets = status.dropped_packets || 0;
    const droppedSamples = status.dropped_samples || 0;
    panel.classList.toggle(LIVE_WARN_CLASS, droppedPackets > 0);
    if (droppedPackets) {
      elements.backpressureValue.textContent = 'dropping stale audio ('
        + droppedPackets + ' packets, '
        + droppedSamples + ' samples dropped)';
    } else {
      elements.backpressureValue.textContent = 'queue ' + (status.queue_depth || 0);
    }
    elements.clippingValue.textContent = input.clipping_fraction > 0
      ? 'clipping ' + (input.clipping_fraction * 100).toFixed(1) + '%'
      : 'no clipping';

    if (resonance) {
      elements.f1Value.textContent = formatHz(resonance.f1_median_hz);
      elements.f2Value.textContent = formatHz(resonance.f2_median_hz);
      elements.dispersionValue.textContent = formatHz(resonance.formant_dispersion_hz);
    }
    renderExerciseScore(packet.exercise || null);
  }

  function renderExerciseScore(exercise: Contracts['RealtimePacket']['exercise']) {
    if (!elements.exerciseScore || !elements.exerciseDetail) return;
    if (!exercise) {
      elements.exerciseScore.textContent = '--';
      elements.exerciseDetail.textContent = exerciseIdleDetail();
      return;
    }

    if (exercise.observed_value === null || exercise.observed_value === undefined) {
      elements.exerciseScore.textContent = '--';
      elements.exerciseDetail.textContent = (exercise.reasons || []).join(', ');
      return;
    }
    elements.exerciseScore.textContent = Math.round((exercise.score || 0) * 100) + '%';
    elements.exerciseDetail.textContent = (
      Math.round(exercise.observed_value) + ' / ' + Math.round(exercise.target_value ?? 0)
    );
  }

  function renderExerciseSessionSummary() {
    if (!elements.exerciseScore || !elements.exerciseDetail || !exerciseTally.scored) return;
    const meanError = exerciseTally.errorCount ? exerciseTally.errorSum! / exerciseTally.errorCount : null;
    elements.exerciseScore.textContent = practiceLogic.onContourPercent(exerciseTally.within, exerciseTally.scored) + '%';
    elements.exerciseDetail.textContent = exerciseTally.scored + ' frames'
      + (meanError == null ? '' : ' · mean error ' + meanError.toFixed(1));
  }

  async function start() {
    if (client) return;
    setVisible(true);
    const support = realtimeClient.isSupported();
    if (!support.ok) {
      setStatus(support.reason || "Microphone is unavailable.", true);
      return;
    }
    if (app && app.beginRealtimePreview) {
      app.beginRealtimePreview();
    }
    activeExercise = selectedExercise();
    setRunning(true);
    resetReadouts();
    setStatus('Starting live preview...');
    const token = sessionToken + 1;
    sessionToken = token;
    client = realtimeClient.create({
      onStatus: (message) => {
        if (!isCurrent(token)) return;
        setStatus(message);
      },
      onStarted: (config) => {
        if (!isCurrent(token)) return;
        if (config && config.rolling_window_s) rollingWindowS = config.rolling_window_s;
      },
      onPacket: (packet) => {
        if (!isCurrent(token)) return;
        scheduleRender(packet);
      },
      // A take that is being saved cannot be discarded, so it is never left
      // half-removed.
      onSaving: () => {
        if (!isCurrent(token)) return;
        elements.stopBtn.disabled = true;
        elements.discardBtn.disabled = true;
      },
      onError: (message, recording) => {
        if (!isCurrent(token)) return;
        client = null;
        setRunning(false);
        activeExercise = null;
        resetReadouts();
        setStatus(message, true);
        if (recording) elements.status.append(' ', recordingDownloadButton(recording, 'btn-ghost rounded-lg px-3 h-8 text-xs'));
      },
      onDiscarded: () => {
        if (!isCurrent(token)) return;
        client = null;
        setRunning(false);
        activeExercise = null;
        resetReadouts();
        setStatus('Live preview discarded.');
      },
      onStopped: (jobId, notice) => {
        if (!isCurrent(token)) return;
        client = null;
        setRunning(false);
        renderExerciseSessionSummary();
        if (jobId && app && app.handleRealtimeFinalJob) {
          app.handleRealtimeFinalJob(jobId);
        } else {
          setStatus(jobId ? 'Final analysis running...' : 'Live preview stopped.');
        }
        if (notice) setStatus(notice + ' The take up to that point was saved and its final analysis is running.', true);
      },
    });
    try {
      const config = app && app.getRealtimeConfig
        ? await app.getRealtimeConfig()
        : {};
      if (activeExercise) config.exercise = validate('RealtimeStart', { exercise: activeExercise }).exercise;
      if (!isCurrent(token)) return;
      await client.start({ config });
    } catch (error) {
      if (!isCurrent(token)) return;
      if (error && typeof error === 'object' && 'realtimeCancelled' in error && error.realtimeCancelled) return;
      client = null;
      setRunning(false);
      activeExercise = null;
      resetReadouts();
      setStatus(error instanceof Error ? error.message : String(error), true);
    }
  }

  function stop() {
    if (client) client.stop();
  }

  function discard() {
    const currentClient = client;
    sessionToken += 1;
    client = null;
    activeExercise = null;
    setRunning(false);
    resetReadouts();
    setStatus('Live preview discarded.');
    if (currentClient) currentClient.discard();
  }

  if (elements.liveModeBtn) {
    elements.liveModeBtn.addEventListener('click', () => setVisible(true));
  }
  elements.startBtn.addEventListener('click', start);
  elements.stopBtn.addEventListener('click', stop);
  elements.discardBtn.addEventListener('click', discard);
  if (elements.exerciseSelect) {
    elements.exerciseSelect.addEventListener('change', () => {
      activeExercise = null;
      resetReadouts();
    });
  }

  return {
    show: () => setVisible(true),
    start,
    stop,
    discard,
    renderPacket,
    markFinalComplete: () => setStatus('Final report ready.', false, { syncApp: false }),
    markFinalError: (message: string) => setStatus(message, true, { syncApp: false }),
    resetReadouts,
  };
}

export const realtimeDashboard = { init: createDashboard };
