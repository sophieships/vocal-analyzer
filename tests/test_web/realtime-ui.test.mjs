import assert from 'node:assert/strict';
import test from 'node:test';
import vm from 'node:vm';
import { build } from 'esbuild';

const bundles = new Map();
async function moduleCode(entry, dependencies = {}) {
  const key = entry + Object.keys(dependencies).join();
  if (!bundles.has(key)) bundles.set(key, build({
    entryPoints: [entry], bundle: true, format: 'iife', globalName: 'subject', write: false,
    plugins: [{ name: 'injected-adapters', setup(builder) {
      for (const [path, contents] of Object.entries(dependencies)) {
        builder.onResolve({ filter: new RegExp(path.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '$') }, args => ({ path: args.path, namespace: 'test' }));
        builder.onLoad({ filter: /.*/, namespace: 'test' }, args => {
          if (args.path.endsWith(path)) return { contents, loader: 'js' };
        });
      }
    } }],
  }).then(result => result.outputFiles[0].text));
  return bundles.get(key);
}
const tick = () => new Promise(resolve => setImmediate(resolve));
const listeners = () => {
  const handlers = new Map();
  return { addEventListener(name, fn) { handlers.set(name, fn); }, removeEventListener(name) { handlers.delete(name); }, emit(name) { handlers.get(name)?.(); } };
};
async function microphone({ autoStart = true, resume = async () => {}, isOpen = () => true } = {}) {
  const timers = new Map(); let timerId = 0; let resumeCount = 0; let stopped = 0;
  let event; let worklet; let context; const sent = []; const controls = [];
  const track = { stop() { stopped++; }, getSettings: () => ({ deviceId: 'mic' }), onended: null };
  const stream = { getTracks: () => [track], getAudioTracks: () => [track] };
  class Context {
    constructor() { context = this; this.sampleRate = 48000; this.state = 'suspended'; this.destination = {}; this.audioWorklet = { addModule: async () => {} }; }
    createMediaStreamSource() { return { connect() {}, disconnect() {} }; }
    createGain() { return { gain: { value: 1 }, connect(target) { return target; }, disconnect() {} }; }
    async resume() { resumeCount++; await resume(); this.state = 'running'; this.onstatechange?.(); }
    async close() { this.state = 'closed'; }
  }
  class Worklet {
    constructor() { worklet = this; this.port = { onmessage: null, postMessage(message) { controls.push(message); } }; }
    connect(target) { return target; } disconnect() {}
  }
  const sandbox = {
    console, Error, ArrayBuffer, Float32Array, AudioContext: Context, AudioWorkletNode: Worklet,
    document: { ...listeners(), visibilityState: 'visible' },
    navigator: { mediaDevices: { ...listeners(), getUserMedia: async () => stream, enumerateDevices: async () => [{ kind: 'audioinput', deviceId: 'mic' }] } },
    location: { hostname: 'localhost' }, isSecureContext: true,
    setTimeout(fn, delay) { const id = ++timerId; timers.set(id, { fn, delay }); return id; },
    clearTimeout(id) { timers.delete(id); },
    __application: { startLive(config, callback) { event = callback; if (autoStart) queueMicrotask(() => callback({ type: 'started', config }));
      return { isOpen, sendAudio: buffer => sent.push(buffer), stop() { controls.push('stop'); }, discard() { if (!isOpen()) throw new Error('connection is not open'); controls.push('discard'); callback({ type: 'discarded' }); }, close() { controls.push('close'); } };
    } },
  };
  sandbox.window = sandbox;
  vm.runInNewContext(await moduleCode('web/app/realtime-client.ts', {
    './application/bootstrap': 'export const application = globalThis.__application;',
    './mic-capture-worklet.ts?worker&url': 'export default "worklet.js";',
  }), sandbox);
  const pcm = (sequence = 0, startFrame = 0) => worklet.port.onmessage({ data: { type: 'pcm', buffer: new Float32Array([.1, .2]).buffer, sequence, startFrame, frameCount: 2, sampleRate: 48000 } });
  return { pcm, async start(client) { const starting = client.start(); await tick(); pcm(); await starting; }, api: sandbox.subject, sandbox, controls, sent, timers, track,
    event: data => event(data), worklet: () => worklet, context: () => context,
    resumed: () => resumeCount, stopped: () => stopped,
  };
}

test('microphone uses actual source rate, resumes context, flushes final PCM before stop and retains finalization hint', async () => {
  const h = await microphone(); const statuses = []; let started = false; let resolved = false;
  const client = h.api.create({ onStarted(config) { assert.equal(resolved, false); assert.equal(config.sample_rate_hz, 48000); started = true; }, onStatus: value => statuses.push(value) });
  await h.start(client); resolved = true;
  assert.equal(started, true); assert.equal(h.resumed(), 1); assert.equal(client.getState(), 'running');
  client.stop(); assert.equal(client.getState(), 'stopping');
  assert.equal(h.controls.at(-1).type, 'flush'); assert.equal(h.controls.includes('stop'), false);
  h.worklet().port.onmessage({ data: { type: 'pcm', buffer: new Float32Array([.2,.3]).buffer, sequence: 1, startFrame: 2, frameCount: 2, sampleRate: 48000 } });
  h.worklet().port.onmessage({ data: { type: 'flushed', totalFrames: 4 } });
  assert.equal(h.sent.length, 2); assert.equal(h.controls.includes('stop'), true);
  [...h.timers.values()].find(timer => timer.delay === 30000).fn();
  assert.match(statuses.at(-1), /still running/);
  assert.ok([...h.timers.values()].some(timer => timer.delay === 120000));
  h.event({ type: 'stopped', jobId: 'saved' }); assert.equal(client.getState(), 'idle');
});

test('cancelled startup ignores late acknowledgement and microphone permission resolution', async () => {
  const h = await microphone({ autoStart: false }); let starts = 0;
  const client = h.api.create({ onStarted() { starts++; } });
  const starting = client.start(); const rejected = assert.rejects(starting, /cancelled/);
  await tick(); client.discard(); await rejected;
  h.event({ type: 'started', config: {} });
  assert.equal(starts, 0); assert.equal(client.getState(), 'idle'); assert.equal(h.worklet(), undefined);
  assert.ok(h.stopped() > 0);
});

test('worker readiness alone does not announce Listening; the first PCM settles start', async () => {
  const h = await microphone(); let starts = 0; let settled = false;
  const client = h.api.create({ onStarted() { starts++; } });
  const starting = client.start().then(() => { settled = true; });
  await tick();
  assert.equal(h.context().state, 'running');
  assert.equal(client.getState(), 'starting'); assert.equal(starts, 0); assert.equal(settled, false);
  h.pcm(); await starting;
  assert.equal(client.getState(), 'running'); assert.equal(starts, 1); assert.equal(h.sent.length, 1);
  h.pcm(1, 2); assert.equal(starts, 1);
  client.discard();
});

for (const mode of ['suspended', 'no-pcm', 'worker']) {
  test(`startup fails and releases the microphone when ${mode} never becomes ready`, async () => {
    const h = await microphone({ autoStart: mode !== 'worker', resume: mode === 'suspended' ? () => new Promise(() => {}) : undefined });
    let starts = 0;
    const client = h.api.create({ onStarted() { starts++; } });
    const starting = client.start();
    const rejected = assert.rejects(starting, mode === 'worker' ? /Live analysis did not start/ : /microphone did not deliver audio/);
    await tick();
    [...h.timers.values()].find(timer => timer.delay === (mode === 'worker' ? 120000 : 10000)).fn();
    await rejected;
    assert.equal(starts, 0); assert.equal(client.getState(), 'idle');
    assert.ok(h.stopped() > 0); assert.equal(h.context().state, 'closed');
    assert.equal(h.controls.includes('stop'), false); assert.equal(h.controls.includes('close'), true);
    assert.equal(h.controls.includes('discard'), true);
    assert.equal(h.timers.size, 0);
  });
}

test('PCM cannot announce readiness while resume is still pending', async () => {
  let resume;
  const h = await microphone({ resume: () => new Promise(resolve => { resume = resolve; }) });
  let starts = 0;
  const client = h.api.create({ onStarted() { starts++; } });
  const starting = client.start(); await tick(); h.pcm(); await tick();
  assert.equal(starts, 0); assert.equal(client.getState(), 'starting');
  resume(); await starting;
  assert.equal(starts, 1); assert.equal(client.getState(), 'running');
  client.discard();
});

test('an audio interruption before the ready continuation cannot announce Listening', async () => {
  const h = await microphone(); let starts = 0;
  const client = h.api.create({ onStarted() { starts++; } });
  const starting = client.start();
  const rejected = assert.rejects(starting, /interrupted before it started/);
  await tick(); h.pcm(); h.context().state = 'suspended'; h.context().onstatechange();
  await rejected;
  assert.equal(starts, 0); assert.equal(client.getState(), 'idle'); assert.ok(h.stopped() > 0);
});

test('resume rejection reaches the caller and releases capture', async () => {
  const h = await microphone({ resume: async () => { throw new Error('Audio device unavailable'); } });
  const client = h.api.create();
  await assert.rejects(client.start(), /Audio device unavailable/);
  assert.equal(client.getState(), 'idle'); assert.ok(h.stopped() > 0);
  assert.equal(h.context().state, 'closed'); assert.equal(h.timers.size, 0);
});

for (const action of ['stop', 'discard']) {
  test(`${action} cancels a pending resume without a late Listening event`, async () => {
    let resume;
    const h = await microphone({ resume: () => new Promise(resolve => { resume = resolve; }) });
    let starts = 0; let discards = 0;
    const client = h.api.create({ onStarted() { starts++; }, onDiscarded() { discards++; } });
    const starting = client.start(); const rejected = assert.rejects(starting, /cancelled/);
    await tick(); client[action](); await rejected;
    resume(); await tick();
    assert.equal(starts, 0); assert.equal(discards, 1); assert.equal(client.getState(), 'idle');
    assert.equal(h.worklet().port.onmessage, null); assert.equal(h.timers.size, 0);
  });
}

test('cancellation during the permission prompt stops a later granted stream', async () => {
  const h = await microphone(); let grant;
  const allowed = h.sandbox.navigator.mediaDevices.getUserMedia;
  h.sandbox.navigator.mediaDevices.getUserMedia = () => new Promise(resolve => { grant = resolve; });
  const client = h.api.create(); const starting = client.start();
  const rejected = assert.rejects(starting, /cancelled/);
  client.stop(); await rejected;
  grant(await allowed()); await tick();
  assert.ok(h.stopped() > 0); assert.equal(h.context(), undefined); assert.equal(client.getState(), 'idle');
});

test('cancellation between permission delivery and startup continuation releases the stream', async () => {
  const h = await microphone(); let grant;
  const stream = await h.sandbox.navigator.mediaDevices.getUserMedia();
  h.sandbox.navigator.mediaDevices.getUserMedia = () => new Promise(resolve => { grant = resolve; });
  const client = h.api.create(); const starting = client.start();
  const rejected = assert.rejects(starting, /cancelled/);
  grant(stream);
  queueMicrotask(() => queueMicrotask(() => client.stop()));
  await rejected; await tick();
  assert.ok(h.stopped() > 0); assert.equal(h.context(), undefined); assert.equal(client.getState(), 'idle');
});

for (const action of ['stop', 'discard', 'error']) {
  test(`startup ${action} closes an HTTP transport that is not open`, async () => {
    const h = await microphone({ autoStart: false, isOpen: () => false });
    const client = h.api.create(); const starting = client.start();
    const rejected = assert.rejects(starting, action === 'error' ? /connection failed/ : /cancelled/);
    await tick();
    if (action === 'error') h.event({ type: 'error', error: { message: 'connection failed' } });
    else client[action]();
    await rejected;
    assert.equal(client.getState(), 'idle'); assert.ok(h.stopped() > 0);
    assert.equal(h.controls.includes('close'), true); assert.equal(h.controls.includes('discard'), false);
    assert.equal(h.timers.size, 0);
  });
}

const interruptions = {
  hidden: [h => { h.sandbox.document.visibilityState = 'hidden'; h.sandbox.document.emit('visibilitychange'); }, /tab became inactive/],
  'device-disconnect': [h => { h.sandbox.navigator.mediaDevices.enumerateDevices = async () => []; h.sandbox.navigator.mediaDevices.emit('devicechange'); }, /microphone disconnected/],
  'track-ended': [h => h.track.onended(), /Microphone access ended/],
  sequence: [h => h.worklet().port.onmessage({ data: { type: 'pcm', buffer: new Float32Array(20).buffer, sequence: 1 } }), /lost samples/],
  'capture-error': [h => h.worklet().port.onmessage({ data: { type: 'capture-error' } }), /fell behind/],
  'audio-context': [h => { h.context().state = 'suspended'; h.context().onstatechange(); }, /Audio capture was interrupted/],
};
for (const [name, [interrupt, reason]] of Object.entries(interruptions)) {
  test(`a microphone interruption keeps the take recorded so far: ${name}`, async () => {
    const h = await microphone(); const stops = []; const errors = []; let discards = 0;
    const client = h.api.create({ onStopped: (jobId, notice) => stops.push([jobId, notice]), onError: error => errors.push(error), onDiscarded() { discards++; } });
    await h.start(client);
    interrupt(h); await tick();
    assert.equal(client.getState(), 'stopping'); assert.ok(h.stopped() > 0); assert.equal(h.context().state, 'closed');
    assert.equal(h.controls.filter(control => control === 'stop').length, 1);
    assert.equal(h.sent.length, 1);
    h.event({ type: 'stopped', jobId: 'held' });
    assert.equal(client.getState(), 'idle'); assert.equal(discards, 0); assert.deepEqual(errors, []);
    assert.equal(stops.length, 1); assert.equal(stops[0][0], 'held'); assert.match(stops[0][1], reason);
  });
}

test('an interruption before capture runs keeps nothing', async () => {
  const h = await microphone({ autoStart: false }); const errors = [];
  const client = h.api.create({ onError: error => errors.push(error) });
  const starting = client.start(); await tick();
  h.track.onended(); await assert.rejects(starting, /cancelled/);
  assert.equal(client.getState(), 'idle'); assert.equal(h.controls.includes('stop'), false);
  assert.match(errors[0], /not saved/);
});

test('discard is ignored while an interrupted take is being saved', async () => {
  const h = await microphone(); let saving = 0; let discards = 0; const errors = [];
  const client = h.api.create({ onSaving() { saving++; }, onDiscarded() { discards++; }, onError: (message, recording) => errors.push([message, recording]) });
  await h.start(client);
  h.sandbox.document.visibilityState = 'hidden'; h.sandbox.document.emit('visibilitychange');
  assert.equal(saving, 1);
  client.discard();
  assert.equal(client.getState(), 'stopping'); assert.equal(discards, 0); assert.equal(h.controls.includes('close'), false);
  const recording = { name: 'realtime-session.wav' };
  h.event({ type: 'error', error: { code: 'STORAGE_QUOTA', message: 'The recording could not be saved.' }, recording });
  assert.deepEqual(errors, [['Recording stopped when the tab became inactive. The recording could not be saved.', recording]]);
});

test('an interrupted take releases the microphone, waits for the save and reports why it ended', async () => {
  const h = await microphone(); const stops = []; const statuses = [];
  const client = h.api.create({ onStopped: (jobId, notice) => stops.push([jobId, notice]), onStatus: value => statuses.push(value) });
  await h.start(client);
  h.event({ type: 'interrupted', error: { code: 'RESOURCE_EXHAUSTED', message: 'Recording reached the 10-minute limit.' } });
  assert.equal(client.getState(), 'stopping'); assert.ok(h.stopped() > 0);
  assert.equal(h.context().state, 'closed'); assert.equal(h.worklet().port.onmessage, null);
  assert.match(statuses.at(-1), /Saving the recorded take/);
  assert.equal(h.controls.includes('close'), false);
  client.stop(); assert.equal(h.controls.includes('stop'), false);
  h.event({ type: 'stopped', jobId: 'held' });
  assert.equal(client.getState(), 'idle');
  assert.deepEqual(stops, [['held', 'Recording reached the 10-minute limit.']]);
});

test('a take that could not be saved reaches the surface with its audio', async () => {
  const h = await microphone(); const errors = [];
  const client = h.api.create({ onError: (message, recording) => errors.push([message, recording]) });
  await h.start(client); client.stop();
  const recording = { name: 'realtime-session.wav' };
  h.event({ type: 'error', error: { code: 'STORAGE_QUOTA', message: 'The recording could not be saved.' }, recording });
  assert.equal(client.getState(), 'idle');
  assert.deepEqual(errors, [['The recording could not be saved.', recording]]);
});

test('worklet downmixes original PCM, transfers packet data and flushes partial frames with exact source counters', async () => {
  let Processor; const packets = [];
  class Base { constructor() { this.port = { postMessage(message, transfer) { packets.push(structuredClone(message, { transfer })); } }; } }
  vm.runInNewContext(await moduleCode('web/app/mic-capture-worklet.ts'), {
    AudioWorkletProcessor: Base, sampleRate: 1000, registerProcessor(name, value) { Processor = value; }, Float32Array,
  });
  const processor = new Processor({ processorOptions: { packetDurationMs: 20 } });
  processor.process([[new Float32Array(25).fill(.4), new Float32Array(25).fill(.2)]]);
  assert.equal(packets[0].frameCount, 20); assert.equal(packets[0].startFrame, 0); assert.equal(packets[0].buffer.byteLength, 80);
  assert.equal(new Float32Array(packets[0].buffer)[0], Math.fround(.3));
  processor.port.onmessage({ data: { type: 'flush' } });
  assert.equal(packets[1].frameCount, 5); assert.equal(packets[1].startFrame, 20); assert.equal(packets[1].sequence, 1);
  assert.equal(packets[2].totalFrames, 25);
  const blocked = new Processor({ processorOptions: { packetDurationMs: 1 } });
  packets.length = 0; blocked.process([[new Float32Array(40)]]);
  assert.equal(packets.filter(packet => packet.type === 'pcm').length, 32);
  assert.equal(packets.at(-1).type, 'capture-error');
});

async function dashboardHarness(exercise) {
  const elements = new Map(); const downloads = []; const harness = { callbacks: undefined, startConfig: undefined, discardCalls: 0, exerciseReads: 0 };
  const element = id => {
    if (!elements.has(id)) {
      const classes = new Set();
      elements.set(id, { id, disabled: false, value: '', textContent: '', title: '', style: {}, children: [],
        options: [{ value: '' }], appendChild(child) { this.options.push(child); }, remove(index) { this.options.splice(index, 1); },
        append(...nodes) { this.children.push(...nodes); },
        classList: { toggle(name, on) { if (on) classes.add(name); else classes.delete(name); }, remove(name) { classes.delete(name); }, contains(name) { return classes.has(name); } },
        addEventListener() {},
      });
    }
    return elements.get(id);
  };
  const createElement = tag => ({ tagName: tag, listeners: {}, attributes: {}, setAttribute(name, value) { this.attributes[name] = value; },
    addEventListener(name, fn) { this.listeners[name] = fn; }, click() { downloads.push({ href: this.href, download: this.download }); }, remove() {} });
  const sandbox = { console, setTimeout: fn => fn(),
    URL: { createObjectURL: file => 'blob:' + file.name, revokeObjectURL() {} },
    document: { getElementById: element, createElement, body: { appendChild() {} } },
    requestAnimationFrame: callback => callback(),
    __application: { getExercises: async () => { harness.exerciseReads++; return { items: [exercise] }; } },
    __app: { getRealtimeConfig: async () => ({}), setStatus() {}, beginRealtimePreview() {}, handleRealtimeFinalJob() {} },
    __client: { isSupported: () => ({ ok: true }), create(handlers) { harness.callbacks = handlers; return {
      start: async options => { harness.startConfig = options.config; harness.callbacks.onStarted({ rolling_window_s: 4 }); },
      stop() { harness.callbacks.onStopped('job'); }, discard() { harness.discardCalls++; harness.callbacks.onPacket({}); harness.callbacks.onDiscarded(); },
    }; } },
  };
  vm.runInNewContext(await moduleCode('web/app/realtime-dashboard.ts', {
    './application/bootstrap': 'export const application = globalThis.__application; export const applicationMode = "http"; export const device = null;',
    './studio/app': 'export const app = globalThis.__app;',
    './realtime-client': 'export const realtimeClient = globalThis.__client;',
  }), sandbox);
  return Object.assign(harness, { element, downloads, dashboard: sandbox.subject.realtimeDashboard.init() });
}

test('dashboard preserves exercise selection, gated scores, source window labels and discard state', async () => {
  const exercise = { id: 'constant-pitch', title: 'Constant Pitch', schema_version: 'exercise-definition-v1', kind: 'constant_pitch', metric: 'pitch_hz', duration_s: 8, tolerance: 12, targets: [{ time_s: 0, value: 180 }, { time_s: 8, value: 180 }], summary: '', cue: '', stage_kind: 'drill' };
  const h = await dashboardHarness(exercise); const { dashboard, element } = h;
  // The browser build downloads the analysis runtime to read exercises, so a page load does not (#643).
  await tick(); assert.equal(h.exerciseReads, 0);
  dashboard.show(); dashboard.show();
  await tick(); assert.equal(h.exerciseReads, 1); assert.equal(element('realtime-exercise-select').options.length, 2);
  await dashboard.start();
  assert.equal(element('realtime-exercise-detail').textContent, 'recording');
  assert.equal(element('realtime-exercise-select').disabled, true);
  dashboard.discard();
  assert.equal(h.discardCalls, 1); assert.equal(element('realtime-exercise-detail').textContent, 'live preview');
  assert.equal(element('realtime-exercise-select').disabled, false);
  assert.equal(element('realtime-pitch-value').textContent, '-- Hz');
  element('realtime-exercise-select').value = exercise.id;
  await dashboard.start(); assert.equal(h.startConfig.exercise.id, exercise.id);
  function packet(within_target) { return { input: { peak: .4, clipping_fraction: 0 }, frame: { voiced: true, f0_hz: 180, peak_dbfs: -9, confidence: 'moderate' }, rolling: null,
    exercise: { metric: 'pitch_hz', observed_value: 180, target_value: 180, score: within_target ? 1 : 0, within_target, error: within_target ? 0 : 19 }, status: {} }; }
  h.callbacks.onPacket(packet(true)); h.callbacks.onPacket(packet(false));
  assert.equal(element('realtime-rolling-detail').textContent, '4.0 s window');
  dashboard.stop();
  assert.equal(element('realtime-exercise-score').textContent, '0%');
  assert.match(element('realtime-exercise-detail').textContent, /mean error 19.0/);
  dashboard.renderPacket({ ...packet(false), exercise: { observed_value: null, reasons: ['unvoiced'] } });
  assert.equal(element('realtime-exercise-score').textContent, '--');
  assert.equal(element('realtime-exercise-detail').textContent, 'unvoiced');
});

test('dashboard blocks discard while a take is saved, explains an interrupted take and offers an unsaved take for download', async () => {
  const h = await dashboardHarness({ id: 'none', title: 'None' });
  await h.dashboard.start();
  assert.equal(h.element('realtime-discard-btn').disabled, false);
  h.callbacks.onSaving();
  assert.equal(h.element('realtime-discard-btn').disabled, true);
  assert.equal(h.element('realtime-stop-btn').disabled, true);
  h.callbacks.onStopped('held', 'Live analysis stopped responding.');
  assert.match(h.element('realtime-status').textContent, /stopped responding\. The take up to that point was saved/);
  await h.dashboard.start();
  h.callbacks.onError('The recording could not be saved. Browser storage is full. Download the take to keep it.', { name: 'realtime-session.wav' });
  assert.match(h.element('realtime-status').textContent, /could not be saved/);
  const button = h.element('realtime-status').children.find(child => child.tagName === 'button');
  assert.equal(button.textContent, 'Download the take');
  button.listeners.click();
  assert.deepEqual(h.downloads, [{ href: 'blob:realtime-session.wav', download: 'realtime-session.wav' }]);
});

test('permission denial leaves capture idle and a later start can recover', async () => {
  const h = await microphone(); const allowed = h.sandbox.navigator.mediaDevices.getUserMedia;
  h.sandbox.navigator.mediaDevices.getUserMedia = async () => { throw Object.assign(new Error('denied'), { name: 'NotAllowedError' }); };
  const client = h.api.create();
  await assert.rejects(client.start(), /permission was denied/);
  assert.equal(client.getState(), 'idle');
  h.sandbox.navigator.mediaDevices.getUserMedia = allowed;
  await h.start(client); assert.equal(client.getState(), 'running');
  client.discard(); assert.equal(client.getState(), 'idle');
});
