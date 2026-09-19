/* Browser microphone capture and realtime WebSocket client. */

(function () {
  'use strict';

  const DEFAULT_PACKET_MS = 20;
  const DEFAULT_METRICS = ['levels', 'pitch', 'rolling_pitch', 'sibilants', 'quality'];
  const LOCAL_HOSTS = new Set(['localhost', '127.0.0.1', '::1']);
  const STOP_HINT_MS = 30000;
  const STOP_TIMEOUT_MS = 120000;
  const DISCARD_TIMEOUT_MS = 5000;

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
    let controlTimer = null;
    let stopHintTimer = null;
    let lifecycleToken = 0;
    let pendingStartReject = null;

    function emit(name, payload) {
      if (typeof callbacks[name] === 'function') callbacks[name](payload);
    }

    function clearControlTimer() {
      if (controlTimer) {
        window.clearTimeout(controlTimer);
        controlTimer = null;
      }
      if (stopHintTimer) {
        window.clearTimeout(stopHintTimer);
        stopHintTimer = null;
      }
    }

    function armControlTimeout(timeoutMs, onTimeout) {
      clearControlTimer();
      controlTimer = window.setTimeout(() => {
        controlTimer = null;
        onTimeout();
      }, timeoutMs);
    }

    function cleanup() {
      lifecycleToken += 1;
      clearControlTimer();
      if (pendingStartReject) {
        const rejectStart = pendingStartReject;
        pendingStartReject = null;
        rejectStart(createCancellationError());
      }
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
        const closePromise = audioContext.close();
        if (closePromise && closePromise.catch) {
          closePromise.catch((error) => {
            console.warn('Failed to close realtime AudioContext:', error);
          });
        }
        audioContext = null;
      }
      if (socket) {
        const ws = socket;
        socket = null;
        ws.onopen = null;
        ws.onerror = null;
        ws.onmessage = null;
        ws.onclose = null;
        if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) {
          ws.close();
        }
      }
      state = 'idle';
      stopRequested = false;
    }

    function sendControl(type) {
      if (!socket || socket.readyState !== WebSocket.OPEN) return false;
      try {
        socket.send(JSON.stringify({ type }));
        return true;
      } catch (_err) {
        return false;
      }
    }

    function createCancellationError() {
      const error = new Error('Realtime capture was cancelled.');
      error.realtimeCancelled = true;
      return error;
    }

    function sendPacket(buffer) {
      if (!socket || socket.readyState !== WebSocket.OPEN) return false;
      try {
        socket.send(buffer);
        return true;
      } catch (_err) {
        return false;
      }
    }

    function openSocket(startConfig, finalize) {
      return new Promise((resolve, reject) => {
        const key = window.vaAuthFetch.getKey(window);
        const protocols = key ? ['vocal-realtime', 'vocal-auth.' + btoa(
          Array.from(new TextEncoder().encode(key), byte => String.fromCharCode(byte)).join('')
        ).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')] : [];
        const ws = new WebSocket(window.apiClient.realtimeWebSocket(), protocols);
        let settled = false;
        socket = ws;
        ws.binaryType = 'arraybuffer';
        function rejectStart(error) {
          if (settled) return;
          settled = true;
          if (pendingStartReject === rejectStart) pendingStartReject = null;
          reject(error);
        }
        pendingStartReject = rejectStart;
        ws.onopen = () => {
          try {
            // finalize {mode: 'hold', label} defers analysis on every server
            // finalize path (stop AND the caps) until an explicit go-signal —
            // Practice's Save decision. Absent for the live-preview dashboard.
            const startMessage = { type: 'start', config: startConfig };
            if (finalize) startMessage.finalize = finalize;
            ws.send(JSON.stringify(startMessage));
          } catch (_err) {
            rejectStart(new Error('Realtime start failed before the session was ready.'));
          }
        };
        ws.onerror = () => rejectStart(new Error('Realtime connection failed.'));
        ws.onmessage = (event) => {
          let message;
          try {
            message = JSON.parse(event.data);
          } catch (_err) {
            const error = new Error('Realtime server sent an invalid message.');
            if (!settled) {
              rejectStart(error);
              cleanup();
            } else {
              cleanup();
              emit('onError', error.message);
            }
            return;
          }
          if (message.type === 'packet') {
            emit('onPacket', message.packet);
          } else if (message.type === 'packet_batch') {
            // The server coalesces a drain's packets into one frame. Fan them
            // back out one onPacket at a time so consumers (practice.js) keep
            // their per-packet semantics — order within the batch is preserved.
            var batch = Array.isArray(message.packets) ? message.packets : [];
            for (var i = 0; i < batch.length; i += 1) {
              emit('onPacket', batch[i]);
            }
          } else if (message.type === 'started') {
            if (!settled) {
              settled = true;
              if (pendingStartReject === rejectStart) pendingStartReject = null;
              // Consumers (practice.js) key their transport state off this
              // event — resolving the start() promise alone is not observable
              // from a callbacks-only caller. EXCEPT when a stop() raced the
              // ack (the server answers start before it reads the stop):
              // the consumer already tore its transport intent down, and
              // arming it now would flip it live on a session that is
              // already stopping — the stop's own terminal drives from here.
              if (!stopRequested) emit('onStarted', message.config || null);
              resolve(ws);
            }
          } else if (message.type === 'stopped') {
            const jobId = message.job_id || null;
            cleanup();
            emit('onStopped', jobId);
          } else if (message.type === 'discarded') {
            cleanup();
            emit('onDiscarded');
          } else if (message.type === 'error') {
            const error = message.error || {};
            const messageText = error.message || error.error || 'Realtime session failed.';
            if (!settled) {
              rejectStart(new Error(messageText));
              cleanup();
              return;
            }
            cleanup();
            emit('onError', messageText);
          } else if (typeof console !== 'undefined' && console.warn) {
            // Version-skew guard: an unrecognized type is most likely a newer
            // server talking to a cached client. Ignoring it is correct (the
            // session stays healthy), but say so instead of going dark.
            console.warn('RealtimeClient: ignoring unknown message type', message.type);
          }
        };
        ws.onclose = (event) => {
          // 1008 (policy violation) before start is the server's origin
          // allowlist refusing the handshake — name the policy and the likely
          // proxy cause instead of a generic "connection failed", so a
          // Host/Origin mismatch behind a proxy is diagnosable from the UI.
          // (Post-error 1008 closes never reach here: the error message
          // handler runs cleanup(), which nulls onclose.)
          const originRefused = !!(event && event.code === 1008);
          if (!settled) {
            rejectStart(new Error(originRefused
              ? 'The server refused this connection (origin policy). Open the app '
                + 'from the server\'s own address; if a proxy sits in between, it '
                + 'must pass the Host or X-Forwarded-Host header through.'
              : 'Realtime connection closed before preview started.'));
          } else if (state === 'stopping') {
            cleanup();
            emit('onError', 'Realtime connection closed before finalization completed.');
          } else if (state === 'discarding') {
            cleanup();
            emit('onDiscarded');
          } else if (state !== 'idle' && !stopRequested) {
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
      const token = lifecycleToken + 1;
      lifecycleToken = token;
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
        if (token !== lifecycleToken) throw new Error('Realtime capture was cancelled.');
        const AudioCtor = window.AudioContext || window.webkitAudioContext;
        audioContext = new AudioCtor();
        if (!audioContext.audioWorklet || !audioContext.audioWorklet.addModule) {
          throw new Error('This browser does not support AudioWorklet.');
        }
        try {
          await audioContext.audioWorklet.addModule('mic-capture-worklet.js');
        } catch (_err) {
          throw new Error('Unable to load the microphone capture worklet. Refresh and try again.');
        }
        if (token !== lifecycleToken) throw new Error('Realtime capture was cancelled.');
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

        await openSocket(config, (options && options.finalize) || null);
        if (token !== lifecycleToken) throw new Error('Realtime capture was cancelled.');
        // A stop() that raced the started ack owns the session now: stay in
        // 'stopping' (its give-up timers are armed and its terminal will
        // cleanup) instead of wiring the mic and clobbering the state back
        // to 'running' — which silenced the stop timeout and briefly armed
        // a session the consumer had already cancelled.
        if (stopRequested) return;
        sourceNode = audioContext.createMediaStreamSource(stream);
        workletNode = new AudioWorkletNode(
          audioContext,
          'mic-capture-processor',
          { processorOptions: { packetDurationMs } }
        );
        muteNode = audioContext.createGain();
        muteNode.gain.value = 0;
        workletNode.port.onmessage = (event) => {
          if (state !== 'running') return;
          if (!socket || socket.readyState !== WebSocket.OPEN) return;
          if (!event.data || event.data.type !== 'pcm') return;
          // Guard against ever passing a non-ArrayBuffer to socket.send(), which
          // would be coerced to a text frame the server rejects as a protocol error.
          if (!(event.data.buffer instanceof ArrayBuffer)) return;
          if (!sendPacket(event.data.buffer)) {
            cleanup();
            emit('onError', 'Realtime connection was lost while streaming audio.');
          }
        };
        state = 'running';
        sourceNode.connect(workletNode);
        workletNode.connect(muteNode).connect(audioContext.destination);
        // The AudioContext is created after the getUserMedia await, so browsers
        // (esp. with strict autoplay policies) start it suspended — the worklet's
        // process() never runs and no audio is captured. Resume it explicitly.
        if (audioContext.state === 'suspended') {
          await audioContext.resume();
          if (token !== lifecycleToken) throw new Error('Realtime capture was cancelled.');
        }
        emit('onStatus', 'Live preview running.');
      } catch (error) {
        cleanup();
        throw new Error(normalizeError(error, 'Failed to start microphone capture.'));
      }
    }

    function stop() {
      if (state === 'idle') return;
      const wasStarting = state === 'starting';
      stopRequested = true;
      state = 'stopping';
      if (!sendControl('stop')) {
        cleanup();
        emit(
          'onError',
          wasStarting
            ? 'Realtime startup was cancelled before the connection was ready.'
            : 'Realtime connection was not ready to finalize.'
        );
        return;
      }
      // Arm the give-up timeout first: armControlTimeout() clears any pending
      // control timers, so the reassurance hint must be scheduled afterwards or
      // it would be cancelled the instant it is set.
      armControlTimeout(STOP_TIMEOUT_MS, () => {
        if (state === 'stopping') {
          cleanup();
          emit('onError', 'Final analysis did not finish. Check History before recording again.');
        }
      });
      stopHintTimer = window.setTimeout(() => {
        if (state === 'stopping') {
          emit('onStatus', 'Final analysis is still running. Keep this tab open or check History.');
        }
      }, STOP_HINT_MS);
      if (stream) stream.getTracks().forEach((track) => track.stop());
      emit('onStatus', 'Final analysis running...');
    }

    function discard() {
      if (state === 'idle') return;
      if (state === 'discarding') return;
      stopRequested = true;
      state = 'discarding';
      if (stream) stream.getTracks().forEach((track) => track.stop());
      if (!sendControl('discard')) {
        cleanup();
        emit('onDiscarded');
        return;
      }
      armControlTimeout(DISCARD_TIMEOUT_MS, () => {
        cleanup();
        emit('onDiscarded');
      });
      emit('onStatus', 'Discarding live preview...');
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
