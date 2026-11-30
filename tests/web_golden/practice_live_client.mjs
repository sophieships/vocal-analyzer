// The real realtime client inside the Practice harness, for a case whose race lives in the client
// (#1410): practice_flow_fixture.mjs swaps the client for a fake, so a case boots with
// `liveBoot(live)` instead, and drives the browser's capture the way the worklet and the live
// analysis would. `live.timers` keeps every pending timer of 30 s or more, unfired; `live.emit(event)`
// delivers a live analysis event; `live.pcm(frames)` posts the worklet's next packet. Practice
// modules in `live.modules` are registered before Practice is built.

import { boot, drain } from './practice_flow_fixture.mjs';

function installCapture(window, live) {
  Object.defineProperty(window, 'isSecureContext', { configurable: true, value: true });
  Object.defineProperty(window.document, 'visibilityState', {
    configurable: true,
    get: () => 'visible',
  });
  const track = { stop() {}, getSettings: () => ({ deviceId: 'mic' }), onended: null };
  Object.defineProperty(window.navigator, 'mediaDevices', {
    configurable: true,
    value: {
      getUserMedia: async () => ({ getTracks: () => [track], getAudioTracks: () => [track] }),
      enumerateDevices: async () => [
        { kind: 'audioinput', deviceId: 'mic', label: 'Built-in Microphone' },
      ],
      addEventListener() {},
      removeEventListener() {},
    },
  });
  Object.defineProperty(window.navigator, 'permissions', {
    configurable: true,
    value: { query: async () => ({ state: 'granted' }) },
  });
  window.AudioContext = class {
    constructor() {
      this.sampleRate = 48000;
      this.state = 'running';
      this.destination = {};
      this.audioWorklet = { addModule: async () => {} };
    }
    createAnalyser() {
      return { fftSize: 0, getFloatTimeDomainData: (samples) => samples.fill(0.1) };
    }
    createMediaStreamSource() {
      return { connect() {}, disconnect() {} };
    }
    createGain() {
      return { gain: { value: 1 }, connect: (target) => target, disconnect() {} };
    }
    async resume() {}
    async close() {
      this.state = 'closed';
    }
  };
  window.AudioWorkletNode = class {
    constructor() {
      live.worklet = this;
      this.port = { onmessage: null, postMessage: (message) => live.controls.push(message) };
    }
    connect(target) {
      return target;
    }
    disconnect() {}
  };
  window.requestAnimationFrame = () => 0;
  window.cancelAnimationFrame = () => {};
  // The fixture keeps window.setTimeout as its own fallback, so the long timers are caught under it.
  const setTimer = window.setTimeout.bind(window);
  const clearTimer = window.clearTimeout.bind(window);
  let held = 1e9;
  window.setTimeout = (callback, delay, ...args) => {
    if (delay < 30000) return setTimer(callback, delay, ...args);
    held += 1;
    live.timers.set(held, { delay, fire: () => callback(...args) });
    return held;
  };
  window.clearTimeout = (id) => (live.timers.delete(id) ? undefined : clearTimer(id));
}

export async function liveBoot(live = {}) {
  Object.assign(live, { timers: new Map(), controls: [], frames: 0, worklet: null, emit: null });
  let realCreate;
  const ctx = await boot({
    beforeParse: (window) => installCapture(window, live),
    // Practice modules register before its surface is built, so `live.modules` go in here.
    application: (M) => {
      realCreate = M.realtimeClient.create;
      for (const module of live.modules ?? [])
        M.practiceTestHooks.registry.registerPracticeModule(module);
      return M.application;
    },
    ops: {
      // As in the fixture, the fake server lists a take's newest analysis as its record's session:
      // here the held job the live analysis stopped into.
      createPracticeRecord: (body) =>
        Promise.resolve({ ...body, id: body.record_id, session_id: live.analysis ?? null }),
      startLive: (config, onEvent) => {
        live.emit = (event) => {
          if (event.type === 'stopped' && event.jobId) live.analysis = event.jobId;
          onEvent(event);
        };
        queueMicrotask(() => onEvent({ type: 'started', config }));
        return {
          isOpen: () => true,
          sendAudio() {},
          stop: () => live.controls.push('stop'),
          discard() {},
          close() {},
        };
      },
    },
  });
  ctx.M.realtimeClient.create = (callbacks) => {
    const client = realCreate(callbacks);
    client.starts = [];
    const start = client.start;
    client.start = (options) => {
      client.starts.push(options);
      return start(options);
    };
    ctx.clients.push(client);
    return client;
  };
  live.pcm = (frames) => {
    // The client checks the buffer against its own realm's ArrayBuffer.
    live.worklet.port.onmessage({
      data: {
        type: 'pcm',
        buffer: new ctx.window.Float32Array(frames).buffer,
        sequence: live.controls.filter((c) => c.type === 'ack').length,
        startFrame: live.frames,
        frameCount: frames,
        sampleRate: 48000,
      },
    });
    live.frames += frames;
  };
  // Start pressed, the live analysis started and the worklet's first packet arrived.
  live.startTake = async () => {
    await ctx.click(ctx.ui.transportBtn);
    await drain();
    live.pcm(960);
    await drain();
  };
  return ctx;
}
