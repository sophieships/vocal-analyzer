/* Browser microphone capture and realtime WebSocket client. */

(function () {
  'use strict';

  const DEFAULT_PACKET_MS = 20;
  const DEFAULT_METRICS = ['levels', 'pitch', 'rolling_pitch', 'sibilants', 'quality'];
  const LOCAL_HOSTS = new Set(['localhost', '127.0.0.1', '::1']);

  function detectSupport() {
    if (!window.isSecureContext && !LOCAL_HOSTS.has(window.location.hostname)) {
      return { ok: false, reason: 'Microphone capture requires a secure context.' };
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      return { ok: false, reason: 'This browser does not expose microphone capture.' };
    }
    const AudioCtor = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtor) {
      return { ok: false, reason: 'This browser does not support AudioContext.' };
    }
    if (!window.AudioWorkletNode) {
      return { ok: false, reason: 'This browser does not support AudioWorklet.' };
    }
    if (!window.WebSocket) {
      return { ok: false, reason: 'This browser does not support WebSocket.' };
    }
    return { ok: true };
  }

  function normalizeError(error, fallback) {
    if (!error) return fallback;
    if (error.name === 'NotAllowedError' || error.name === 'PermissionDeniedError') {
      return 'Microphone permission was denied.';
    }
    if (error.name === 'NotFoundError' || error.name === 'DevicesNotFoundError') {
      return 'No microphone was found.';
    }
    return error.message || fallback;
  }

  function create(callbacks) {
    callbacks = callbacks || {};
    let state = 'idle';
    let stream = null;
    let audioContext = null;
    let sourceNode = null;
    let workletNode = null;
    let muteNode = null;
    let socket = null;
    let stopRequested = false;

    function emit(name, payload) {
      if (typeof callbacks[name] === 'function') callbacks[name](payload);
    }

    function cleanup() {
      if (workletNode) {
        workletNode.port.onmessage = null;
        workletNode.disconnect();
        workletNode = null;
      }
      if (sourceNode) {
        sourceNode.disconnect();
        sourceNode = null;
      }
      if (muteNode) {
        muteNode.disconnect();
        muteNode = null;
      }
      if (stream) {
        stream.getTracks().forEach((track) => track.stop());
        stream = null;
      }
      if (audioContext) {
        audioContext.close();
        audioContext = null;
      }
      socket = null;
      state = 'idle';
      stopRequested = false;
    }

    function sendControl(type) {
      if (socket && socket.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ type }));
      }
    }

    function openSocket(startConfig) {
      return new Promise((resolve, reject) => {
        const ws = new WebSocket(window.apiClient.realtimeWebSocket());
        socket = ws;
        ws.binaryType = 'arraybuffer';
        ws.onopen = () => {
          ws.send(JSON.stringify({ type: 'start', config: startConfig }));
          resolve(ws);
        };
        ws.onerror = () => reject(new Error('Realtime connection failed.'));
        ws.onmessage = (event) => {
          let message;
          try {
            message = JSON.parse(event.data);
          } catch (_err) {
            emit('onError', 'Realtime server sent an invalid message.');
            return;
          }
          if (message.type === 'packet') {
            emit('onPacket', message.packet);
          } else if (message.type === 'started') {
            emit('onStatus', 'Live preview running.');
          } else if (message.type === 'stopped') {
            const jobId = message.job_id || null;
            cleanup();
            emit('onStopped', jobId);
          } else if (message.type === 'discarded') {
            cleanup();
            emit('onDiscarded');
          } else if (message.type === 'error') {
            const error = message.error || {};
            cleanup();
            emit('onError', error.message || error.error || 'Realtime session failed.');
          }
        };
        ws.onclose = () => {
          if (state !== 'idle' && !stopRequested) {
            cleanup();
            emit('onError', 'Realtime connection closed.');
          }
        };
      });
    }

    async function start(options) {
      if (state !== 'idle') throw new Error('Realtime capture is already running.');
      const support = detectSupport();
      if (!support.ok) throw new Error(support.reason);
      state = 'starting';
      emit('onStatus', 'Requesting microphone...');

      try {
        stream = await navigator.mediaDevices.getUserMedia({
          audio: {
            echoCancellation: false,
            noiseSuppression: false,
            autoGainControl: false,
          },
        });
        const AudioCtor = window.AudioContext || window.webkitAudioContext;
        audioContext = new AudioCtor();
        if (!audioContext.audioWorklet || !audioContext.audioWorklet.addModule) {
          throw new Error('This browser does not support AudioWorklet.');
        }
        await audioContext.audioWorklet.addModule('mic-capture-worklet.js');
        const packetDurationMs = (options && options.packetDurationMs) || DEFAULT_PACKET_MS;
        const config = Object.assign(
          {
            schema_version: 'realtime-config-v1',
            sample_rate_hz: Math.round(audioContext.sampleRate),
            channel_count: 1,
            pitch_floor_hz: 75,
            pitch_ceiling_hz: 600,
            enabled_metrics: DEFAULT_METRICS,
            rolling_window_s: 2.0,
            packet_duration_s: packetDurationMs / 1000,
          },
          options && options.config ? options.config : {}
        );
        config.sample_rate_hz = Math.round(audioContext.sampleRate);
        config.channel_count = 1;

        await openSocket(config);
        sourceNode = audioContext.createMediaStreamSource(stream);
        workletNode = new AudioWorkletNode(
          audioContext,
          'mic-capture-processor',
          { processorOptions: { packetDurationMs } }
        );
        muteNode = audioContext.createGain();
        muteNode.gain.value = 0;
        workletNode.port.onmessage = (event) => {
          if (!socket || socket.readyState !== WebSocket.OPEN) return;
          if (!event.data || event.data.type !== 'pcm') return;
          socket.send(event.data.buffer);
        };
        sourceNode.connect(workletNode);
        workletNode.connect(muteNode).connect(audioContext.destination);
        state = 'running';
        emit('onStatus', 'Live preview running.');
      } catch (error) {
        cleanup();
        throw new Error(normalizeError(error, 'Failed to start microphone capture.'));
      }
    }

    function stop() {
      if (state === 'idle') return;
      stopRequested = true;
      sendControl('stop');
      if (stream) stream.getTracks().forEach((track) => track.stop());
      emit('onStatus', 'Final analysis running...');
    }

    function discard() {
      if (state === 'idle') return;
      stopRequested = true;
      sendControl('discard');
      cleanup();
      emit('onDiscarded');
    }

    return {
      start,
      stop,
      discard,
      getState: () => state,
    };
  }

  window.RealtimeClient = {
    isSupported: detectSupport,
    create,
  };
}());
