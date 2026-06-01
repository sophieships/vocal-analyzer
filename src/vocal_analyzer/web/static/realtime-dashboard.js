/* Live microphone preview panel. */

(function () {
  'use strict';

  const LIVE_ERROR_CLASS = 'realtime-panel-error';
  const LIVE_ACTIVE_CLASS = 'realtime-panel-active';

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
    };
    let client = null;
    let latestPacket = null;
    let renderPending = false;

    function setVisible(visible) {
      panel.classList.toggle('hidden', !visible);
    }

    function setRunning(running) {
      panel.classList.toggle(LIVE_ACTIVE_CLASS, running);
      elements.startBtn.disabled = running;
      elements.stopBtn.disabled = !running;
      elements.discardBtn.disabled = !running;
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
      elements.voicingValue.textContent = frame.voiced
        ? (frame.confidence || 'voiced')
        : 'unvoiced';

      if (rolling && rolling.median_f0_hz) {
        elements.rollingValue.textContent = formatHz(rolling.median_f0_hz);
        elements.rollingDetail.textContent = Math.round((rolling.percentage_voiced || 0) * 100)
          + '% voiced';
      } else {
        elements.rollingValue.textContent = 'warming up';
        elements.rollingDetail.textContent = '2.0 s window';
      }

      elements.backpressureValue.textContent = 'queue ' + (status.queue_depth || 0);
      if (status.dropped_packets) {
        elements.backpressureValue.textContent += ' / dropped ' + status.dropped_packets;
      }
      elements.clippingValue.textContent = input.clipping_fraction > 0
        ? 'clipping ' + (input.clipping_fraction * 100).toFixed(1) + '%'
        : 'no clipping';

      if (resonance) {
        elements.f1Value.textContent = formatHz(resonance.f1_median_hz);
        elements.f2Value.textContent = formatHz(resonance.f2_median_hz);
        elements.dispersionValue.textContent = formatHz(resonance.formant_dispersion_hz);
      }
    }

    async function start() {
      setVisible(true);
      const support = window.RealtimeClient.isSupported();
      if (!support.ok) {
        setStatus(support.reason, true);
        return;
      }
      if (window.VocalAnalyzerApp && window.VocalAnalyzerApp.beginRealtimePreview) {
        window.VocalAnalyzerApp.beginRealtimePreview();
      }
      setRunning(true);
      setStatus('Starting live preview...');
      client = window.RealtimeClient.create({
        onStatus: (message) => setStatus(message),
        onPacket: scheduleRender,
        onError: (message) => {
          setRunning(false);
          setStatus(message, true);
        },
        onDiscarded: () => {
          setRunning(false);
          setStatus('Live preview discarded.');
        },
        onStopped: (jobId) => {
          setRunning(false);
          if (jobId && window.VocalAnalyzerApp && window.VocalAnalyzerApp.handleRealtimeFinalJob) {
            window.VocalAnalyzerApp.handleRealtimeFinalJob(jobId);
          } else {
            setStatus(jobId ? 'Final analysis running...' : 'Live preview stopped.');
          }
        },
      });
      const config = window.VocalAnalyzerApp && window.VocalAnalyzerApp.getRealtimeConfig
        ? window.VocalAnalyzerApp.getRealtimeConfig()
        : {};
      try {
        await client.start({ config });
      } catch (error) {
        setRunning(false);
        setStatus(error.message, true);
      }
    }

    function stop() {
      if (client) client.stop();
      setStatus('Final analysis running...');
    }

    function discard() {
      if (client) client.discard();
      client = null;
      setRunning(false);
    }

    if (elements.liveModeBtn) {
      elements.liveModeBtn.addEventListener('click', () => setVisible(true));
    }
    elements.startBtn.addEventListener('click', start);
    elements.stopBtn.addEventListener('click', stop);
    elements.discardBtn.addEventListener('click', discard);

    return {
      show: () => setVisible(true),
      start,
      stop,
      discard,
      renderPacket,
      markFinalComplete: () => setStatus('Final report ready.', false, { syncApp: false }),
      markFinalError: (message) => setStatus(message, true, { syncApp: false }),
    };
  }

  window.RealtimeDashboard = {
    init: createDashboard,
  };
}());
