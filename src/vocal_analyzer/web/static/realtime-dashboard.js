/* Live microphone preview panel. */

(function () {
  'use strict';

  const LIVE_ERROR_CLASS = 'realtime-panel-error';
  const LIVE_ACTIVE_CLASS = 'realtime-panel-active';
  const LIVE_WARN_CLASS = 'realtime-panel-warn';
  const MAX_EXERCISE_SCORE_FRAMES = 3000;

  function byId(id) {
    return document.getElementById(id);
  }

  function formatHz(value) {
    if (value === null || value === undefined || Number.isNaN(value)) return '-- Hz';
    return Math.round(value) + ' Hz';
  }

  function formatDb(value) {
    if (value === null || value === undefined || !Number.isFinite(value)) return '-inf dBFS';
    return value.toFixed(1) + ' dBFS';
  }

  function percent(value) {
    return Math.max(0, Math.min(100, value * 100));
  }

  function createDashboard() {
    const panel = byId('realtime-panel');
    if (!panel || !window.RealtimeClient) return null;

    const elements = {
      liveModeBtn: byId('live-mode-btn'),
      startBtn: byId('realtime-start-btn'),
      stopBtn: byId('realtime-stop-btn'),
      discardBtn: byId('realtime-discard-btn'),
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
      exerciseSelect: byId('realtime-exercise-select'),
      exerciseScore: byId('realtime-exercise-score'),
      exerciseDetail: byId('realtime-exercise-detail'),
    };
    let client = null;
    let latestPacket = null;
    let renderPending = false;
    let sessionToken = 0;
    // The rolling-window length the "warming up" detail reports. Every session
    // echoes its real value (RealtimeConfig.rolling_window_s on `started`, and
    // each packet's rolling.window_duration_s), so read it instead of hardcoding
    // 2.0 s — a session started with a different window used to lie here.
    let rollingWindowS = 2.0;
    let exercisesById = new Map();
    let exerciseScores = [];
    let activeExercise = null;
    let exerciseLoadFailed = false;
    let sessionRunning = false;

    function isCurrent(token) {
      return token === sessionToken;
    }

    function windowLabel() {
      return rollingWindowS.toFixed(1) + ' s window';
    }

    function setVisible(visible) {
      panel.classList.toggle('hidden', !visible);
      if (visible && exerciseLoadFailed) {
        showExerciseLoadFailure();
      }
    }

    function setRunning(running) {
      sessionRunning = running;
      panel.classList.toggle(LIVE_ACTIVE_CLASS, running);
      elements.startBtn.disabled = running;
      elements.stopBtn.disabled = !running;
      elements.discardBtn.disabled = !running;
      if (elements.exerciseSelect) {
        elements.exerciseSelect.disabled = running;
      }
    }

    function setStatus(message, isError, options) {
      elements.status.textContent = message;
      panel.classList.toggle(LIVE_ERROR_CLASS, Boolean(isError));
      if (
        (!options || options.syncApp !== false)
        && window.VocalAnalyzerApp
        && window.VocalAnalyzerApp.setStatus
      ) {
        window.VocalAnalyzerApp.setStatus(message, isError);
      }
    }

    // What the exercise slot says when no score frame is on screen: with an
    // exercise armed we are waiting on data; with none the label must track
    // the transport — a running take is a recording, not a "live preview".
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
      exerciseScores = [];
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
      if (!elements.exerciseSelect || !window.apiClient || !window.apiClient.listExercises) {
        return;
      }
      try {
        const response = await fetch(window.apiClient.listExercises());
        const payload = await response.json();
        if (!response.ok || !Array.isArray(payload.items)) {
          markExerciseLoadFailed();
          return;
        }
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

    function scheduleRender(packet) {
      latestPacket = packet;
      if (renderPending) return;
      renderPending = true;
      requestAnimationFrame(() => {
        renderPending = false;
        renderPacket(latestPacket);
      });
    }

    function renderPacket(packet) {
      if (!packet) return;
      const input = packet.input || {};
      const frame = packet.frame || {};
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

      // The packet echoes the real window length; keep the label honest with it.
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

    function renderExerciseScore(exercise) {
      if (!elements.exerciseScore || !elements.exerciseDetail) return;
      if (!exercise) {
        elements.exerciseScore.textContent = '--';
        elements.exerciseDetail.textContent = exerciseIdleDetail();
        return;
      }
      exerciseScores.push(exercise);
      if (exerciseScores.length > MAX_EXERCISE_SCORE_FRAMES) {
        exerciseScores.splice(0, exerciseScores.length - MAX_EXERCISE_SCORE_FRAMES);
      }
      if (exercise.observed_value === null || exercise.observed_value === undefined) {
        elements.exerciseScore.textContent = '--';
        elements.exerciseDetail.textContent = (exercise.reasons || []).join(', ');
        return;
      }
      elements.exerciseScore.textContent = Math.round((exercise.score || 0) * 100) + '%';
      elements.exerciseDetail.textContent = (
        Math.round(exercise.observed_value) + ' / ' + Math.round(exercise.target_value)
      );
    }

    function renderExerciseSessionSummary() {
      if (!elements.exerciseScore || !elements.exerciseDetail || !exerciseScores.length) {
        return;
      }
      const scored = exerciseScores.filter((score) => (
        score.observed_value !== null && score.observed_value !== undefined
      ));
      if (!scored.length) return;
      const hits = scored.filter((score) => score.within_target).length;
      const errors = scored
        .filter((score) => Number.isFinite(score.error))
        .map((score) => Math.abs(score.error));
      const adherence = hits / scored.length;
      const meanError = errors.length
        ? errors.reduce((sum, value) => sum + value, 0) / errors.length
        : null;
      elements.exerciseScore.textContent = Math.round(adherence * 100) + '%';
      elements.exerciseDetail.textContent = meanError === null
        ? scored.length + ' frames'
        : scored.length + ' frames · mean error ' + meanError.toFixed(1);
    }

    async function start() {
      if (client) return;
      setVisible(true);
      const support = window.RealtimeClient.isSupported();
      if (!support.ok) {
        setStatus(support.reason, true);
        return;
      }
      if (window.VocalAnalyzerApp && window.VocalAnalyzerApp.beginRealtimePreview) {
        window.VocalAnalyzerApp.beginRealtimePreview();
      }
      activeExercise = selectedExercise();
      // Running state first: resetReadouts derives the exercise-slot label
      // from it, and this take starts now.
      setRunning(true);
      resetReadouts();
      setStatus('Starting live preview...');
      const token = sessionToken + 1;
      sessionToken = token;
      client = window.RealtimeClient.create({
        onStatus: (message) => {
          if (!isCurrent(token)) return;
          setStatus(message);
        },
        onStarted: (config) => {
          if (!isCurrent(token)) return;
          // Read the effective rolling window from the server-confirmed config
          // so the "warming up" detail reports the real value before any packet.
          if (config && config.rolling_window_s) rollingWindowS = config.rolling_window_s;
        },
        onPacket: (packet) => {
          if (!isCurrent(token)) return;
          scheduleRender(packet);
        },
        onError: (message) => {
          if (!isCurrent(token)) return;
          client = null;
          setRunning(false);
          activeExercise = null;
          resetReadouts();
          setStatus(message, true);
        },
        onDiscarded: () => {
          if (!isCurrent(token)) return;
          client = null;
          setRunning(false);
          activeExercise = null;
          resetReadouts();
          setStatus('Live preview discarded.');
        },
        onStopped: (jobId) => {
          if (!isCurrent(token)) return;
          client = null;
          setRunning(false);
          renderExerciseSessionSummary();
          if (jobId && window.VocalAnalyzerApp && window.VocalAnalyzerApp.handleRealtimeFinalJob) {
            window.VocalAnalyzerApp.handleRealtimeFinalJob(jobId);
          } else {
            setStatus(jobId ? 'Final analysis running...' : 'Live preview stopped.');
          }
        },
      });
      try {
        const config = window.VocalAnalyzerApp && window.VocalAnalyzerApp.getRealtimeConfig
          ? await window.VocalAnalyzerApp.getRealtimeConfig()
          : {};
        if (activeExercise) config.exercise = activeExercise;
        if (!isCurrent(token)) return;
        await client.start({ config });
      } catch (error) {
        if (!isCurrent(token)) return;
        if (error.realtimeCancelled) return;
        client = null;
        setRunning(false);
        activeExercise = null;
        resetReadouts();
        setStatus(error.message, true);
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
      // Same order as onDiscarded/onError: running state first, then the
      // readouts (whose idle labels are derived from it).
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
    loadExercises();

    return {
      show: () => setVisible(true),
      start,
      stop,
      discard,
      renderPacket,
      markFinalComplete: () => setStatus('Final report ready.', false, { syncApp: false }),
      markFinalError: (message) => setStatus(message, true, { syncApp: false }),
      resetReadouts,
    };
  }

  window.RealtimeDashboard = {
    init: createDashboard,
  };
}());
