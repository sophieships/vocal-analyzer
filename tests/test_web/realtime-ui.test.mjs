import assert from 'node:assert/strict';
import test from 'node:test';
import vm from 'node:vm';
import { microphone, moduleCode, tick } from './realtime-ui-fixture.mjs';

test('microphone uses actual source rate, resumes context and flushes final PCM before stop', async () => {
  const h = await microphone();
  const statuses = [];
  let started = false;
  let resolved = false;
  const client = h.api.create({
    onStarted(config) {
      assert.equal(resolved, false);
      assert.equal(config.sample_rate_hz, 48000);
      started = true;
    },
    onStatus: (value) => statuses.push(value),
  });
  await h.start(client);
  resolved = true;
  assert.equal(started, true);
  assert.equal(h.resumed(), 1);
  assert.equal(client.getState(), 'running');
  client.stop();
  assert.equal(client.getState(), 'stopping');
  assert.equal(h.controls.at(-1).type, 'flush');
  assert.equal(h.controls.includes('stop'), false);
  h.worklet().port.onmessage({
    data: {
      type: 'pcm',
      buffer: new Float32Array([0.2, 0.3]).buffer,
      sequence: 1,
      startFrame: 2,
      frameCount: 2,
      sampleRate: 48000,
    },
  });
  h.worklet().port.onmessage({ data: { type: 'flushed', totalFrames: 4 } });
  assert.equal(h.sent.length, 2);
  assert.equal(h.controls.includes('stop'), true);
  assert.equal(statuses.at(-1), 'Final analysis running…');
  h.event({ type: 'stopped', jobId: 'saved' });
  assert.equal(client.getState(), 'idle');
});

test('cancelled startup ignores late acknowledgment and microphone permission resolution', async () => {
  const h = await microphone({ autoStart: false });
  let starts = 0;
  const client = h.api.create({
    onStarted() {
      starts++;
    },
  });
  const starting = client.start();
  const rejected = assert.rejects(starting, /canceled/);
  await tick();
  client.stop();
  await rejected;
  h.event({ type: 'started', config: {} });
  assert.equal(starts, 0);
  assert.equal(client.getState(), 'idle');
  assert.equal(h.worklet(), undefined);
  assert.ok(h.stopped() > 0);
});

test('worker readiness alone does not announce Listening; the first PCM settles start', async () => {
  const h = await microphone();
  let starts = 0;
  let settled = false;
  const client = h.api.create({
    onStarted() {
      starts++;
    },
  });
  const starting = client.start().then(() => {
    settled = true;
  });
  await tick();
  assert.equal(h.context().state, 'running');
  assert.equal(client.getState(), 'starting');
  assert.equal(starts, 0);
  assert.equal(settled, false);
  h.pcm();
  await starting;
  assert.equal(client.getState(), 'running');
  assert.equal(starts, 1);
  assert.equal(h.sent.length, 1);
  h.pcm(1, 2);
  assert.equal(starts, 1);
});

for (const mode of ['suspended', 'no-pcm', 'worker']) {
  test(`startup fails and releases the microphone when ${mode} never becomes ready`, async () => {
    const h = await microphone({
      autoStart: mode !== 'worker',
      resume: mode === 'suspended' ? () => new Promise(() => {}) : undefined,
    });
    let starts = 0;
    const client = h.api.create({
      onStarted() {
        starts++;
      },
    });
    const starting = client.start();
    const rejected = assert.rejects(
      starting,
      mode === 'worker' ? /Live analysis did not start/ : /microphone did not deliver audio/
    );
    await tick();
    [...h.timers.values()]
      .find((timer) => timer.delay === (mode === 'worker' ? 120000 : 10000))
      .fn();
    await rejected;
    assert.equal(starts, 0);
    assert.equal(client.getState(), 'idle');
    assert.ok(h.stopped() > 0);
    assert.equal(h.context().state, 'closed');
    assert.equal(h.controls.includes('stop'), false);
    assert.equal(h.controls.includes('close'), true);
    assert.equal(h.controls.includes('discard'), true);
    assert.equal(h.timers.size, 0);
  });
}

test('PCM cannot announce readiness while resume is still pending', async () => {
  let resume;
  const h = await microphone({
    resume: () =>
      new Promise((resolve) => {
        resume = resolve;
      }),
  });
  let starts = 0;
  const client = h.api.create({
    onStarted() {
      starts++;
    },
  });
  const starting = client.start();
  await tick();
  h.pcm();
  await tick();
  assert.equal(starts, 0);
  assert.equal(client.getState(), 'starting');
  resume();
  await starting;
  assert.equal(starts, 1);
  assert.equal(client.getState(), 'running');
});

test('an audio interruption before the ready continuation cannot announce Listening', async () => {
  const h = await microphone();
  let starts = 0;
  const client = h.api.create({
    onStarted() {
      starts++;
    },
  });
  const starting = client.start();
  const rejected = assert.rejects(starting, /interrupted before it started/);
  await tick();
  h.pcm();
  h.context().state = 'suspended';
  h.context().onstatechange();
  await rejected;
  assert.equal(starts, 0);
  assert.equal(client.getState(), 'idle');
  assert.ok(h.stopped() > 0);
});

test('resume rejection reaches the caller and releases capture', async () => {
  const h = await microphone({
    resume: async () => {
      throw new Error('Audio device unavailable');
    },
  });
  const client = h.api.create();
  await assert.rejects(client.start(), /Audio device unavailable/);
  assert.equal(client.getState(), 'idle');
  assert.ok(h.stopped() > 0);
  assert.equal(h.context().state, 'closed');
  assert.equal(h.timers.size, 0);
});

test('stop cancels a pending resume without a late Listening event', async () => {
  let resume;
  const h = await microphone({
    resume: () =>
      new Promise((resolve) => {
        resume = resolve;
      }),
  });
  let starts = 0;
  let discards = 0;
  const client = h.api.create({
    onStarted() {
      starts++;
    },
    onDiscarded() {
      discards++;
    },
  });
  const starting = client.start();
  const rejected = assert.rejects(starting, /canceled/);
  await tick();
  client.stop();
  await rejected;
  resume();
  await tick();
  assert.equal(starts, 0);
  assert.equal(discards, 1);
  assert.equal(client.getState(), 'idle');
  assert.equal(h.worklet().port.onmessage, null);
  assert.equal(h.timers.size, 0);
});

test('cancellation during the permission prompt stops a later granted stream', async () => {
  const h = await microphone();
  let grant;
  const allowed = h.sandbox.navigator.mediaDevices.getUserMedia;
  h.sandbox.navigator.mediaDevices.getUserMedia = () =>
    new Promise((resolve) => {
      grant = resolve;
    });
  const client = h.api.create();
  const starting = client.start();
  const rejected = assert.rejects(starting, /canceled/);
  client.stop();
  await rejected;
  grant(await allowed());
  await tick();
  assert.ok(h.stopped() > 0);
  assert.equal(h.context(), undefined);
  assert.equal(client.getState(), 'idle');
});

test('cancellation between permission delivery and startup continuation releases the stream', async () => {
  const h = await microphone();
  let grant;
  const stream = await h.sandbox.navigator.mediaDevices.getUserMedia();
  h.sandbox.navigator.mediaDevices.getUserMedia = () =>
    new Promise((resolve) => {
      grant = resolve;
    });
  const client = h.api.create();
  const starting = client.start();
  const rejected = assert.rejects(starting, /canceled/);
  grant(stream);
  queueMicrotask(() => queueMicrotask(() => client.stop()));
  await rejected;
  await tick();
  assert.ok(h.stopped() > 0);
  assert.equal(h.context(), undefined);
  assert.equal(client.getState(), 'idle');
});

for (const action of ['stop', 'error']) {
  test(`startup ${action} closes an HTTP transport that is not open`, async () => {
    const h = await microphone({ autoStart: false, isOpen: () => false });
    const client = h.api.create();
    const starting = client.start();
    const rejected = assert.rejects(
      starting,
      action === 'error' ? /connection failed/ : /canceled/
    );
    await tick();
    if (action === 'error') h.event({ type: 'error', error: { message: 'connection failed' } });
    else client.stop();
    await rejected;
    assert.equal(client.getState(), 'idle');
    assert.ok(h.stopped() > 0);
    assert.equal(h.controls.includes('close'), true);
    assert.equal(h.controls.includes('discard'), false);
    assert.equal(h.timers.size, 0);
  });
}

const interruptions = {
  hidden: [
    (h) => {
      h.sandbox.document.visibilityState = 'hidden';
      h.sandbox.document.emit('visibilitychange');
    },
    { message: 'Recording stopped when the tab became inactive.', cause: 'tab-hidden' },
  ],
  'device-disconnect': [
    (h) => {
      h.sandbox.navigator.mediaDevices.enumerateDevices = async () => [];
      h.sandbox.navigator.mediaDevices.emit('devicechange');
    },
    { message: 'The selected microphone disconnected.', cause: 'failure' },
  ],
  'track-ended': [
    (h) => h.track.onended(),
    { message: 'Microphone access ended.', cause: 'failure' },
  ],
  sequence: [
    (h) =>
      h.worklet().port.onmessage({
        data: { type: 'pcm', buffer: new Float32Array(20).buffer, sequence: 1 },
      }),
    { message: 'Microphone recording lost samples.', cause: 'failure' },
  ],
  'capture-error': [
    (h) => h.worklet().port.onmessage({ data: { type: 'capture-error' } }),
    { message: 'Microphone capture fell behind.', cause: 'failure' },
  ],
  'audio-context': [
    (h) => {
      h.context().state = 'suspended';
      h.context().onstatechange();
    },
    { message: 'Audio capture was interrupted.', cause: 'failure' },
  ],
};
for (const [name, [interrupt, reason]] of Object.entries(interruptions)) {
  test(`a microphone interruption keeps the take recorded so far: ${name}`, async () => {
    const h = await microphone();
    const stops = [];
    const errors = [];
    let discards = 0;
    const client = h.api.create({
      onStopped: (jobId, notice) => stops.push([jobId, notice]),
      onError: (error) => errors.push(error),
      onDiscarded() {
        discards++;
      },
    });
    await h.start(client);
    interrupt(h);
    await tick();
    assert.equal(client.getState(), 'stopping');
    assert.ok(h.stopped() > 0);
    assert.equal(h.context().state, 'closed');
    assert.equal(h.controls.filter((control) => control === 'stop').length, 1);
    assert.equal(h.sent.length, 1);
    h.event({ type: 'stopped', jobId: 'held' });
    assert.equal(client.getState(), 'idle');
    assert.equal(discards, 0);
    assert.deepEqual(errors, []);
    assert.equal(stops.length, 1);
    assert.equal(stops[0][0], 'held');
    assert.deepEqual({ ...stops[0][1] }, reason);
  });
}

test('an interruption before capture runs keeps nothing', async () => {
  const h = await microphone({ autoStart: false });
  const errors = [];
  const client = h.api.create({ onError: (error) => errors.push(error) });
  const starting = client.start();
  await tick();
  h.track.onended();
  await assert.rejects(starting, /canceled/);
  assert.equal(client.getState(), 'idle');
  assert.equal(h.controls.includes('stop'), false);
  assert.match(errors[0], /not saved/);
});

test('Stop is ignored while an interrupted take is being saved', async () => {
  const h = await microphone();
  let saving = 0;
  let discards = 0;
  const errors = [];
  const client = h.api.create({
    onSaving() {
      saving++;
    },
    onDiscarded() {
      discards++;
    },
    onError: (message, recording) => errors.push([message, recording]),
  });
  await h.start(client);
  h.sandbox.document.visibilityState = 'hidden';
  h.sandbox.document.emit('visibilitychange');
  assert.equal(saving, 1);
  client.stop();
  assert.equal(client.getState(), 'stopping');
  assert.equal(discards, 0);
  assert.equal(saving, 1);
  assert.equal(h.controls.filter((control) => control === 'stop').length, 1);
  assert.equal(h.controls.includes('close'), false);
  const recording = { name: 'realtime-session.wav' };
  h.event({
    type: 'error',
    error: { code: 'STORAGE_QUOTA', message: 'The recording could not be saved.' },
    recording,
  });
  assert.deepEqual(errors, [
    [
      'Recording stopped when the tab became inactive. The recording could not be saved.',
      recording,
    ],
  ]);
});

test('an interrupted take releases the microphone, waits for the save and reports why it ended', async () => {
  const h = await microphone();
  const stops = [];
  const statuses = [];
  const client = h.api.create({
    onStopped: (jobId, notice) => stops.push([jobId, notice]),
    onStatus: (value) => statuses.push(value),
  });
  await h.start(client);
  h.event({
    type: 'interrupted',
    error: { code: 'RESOURCE_EXHAUSTED', message: 'Recording reached the 10-minute limit.' },
  });
  assert.equal(client.getState(), 'stopping');
  assert.ok(h.stopped() > 0);
  assert.equal(h.context().state, 'closed');
  assert.equal(h.worklet().port.onmessage, null);
  assert.match(statuses.at(-1), /Saving the recorded take/);
  assert.equal(h.controls.includes('close'), false);
  client.stop();
  assert.equal(h.controls.includes('stop'), false);
  h.event({ type: 'stopped', jobId: 'held' });
  assert.equal(client.getState(), 'idle');
  assert.deepEqual(
    stops.map(([id, why]) => [id, { ...why }]),
    [['held', { message: 'Recording reached the 10-minute limit.', cause: 'failure' }]]
  );
});

test('a take that could not be saved reaches the surface with its audio', async () => {
  const h = await microphone();
  const errors = [];
  const client = h.api.create({
    onError: (message, recording) => errors.push([message, recording]),
  });
  await h.start(client);
  client.stop();
  const recording = { name: 'realtime-session.wav' };
  h.event({
    type: 'error',
    error: { code: 'STORAGE_QUOTA', message: 'The recording could not be saved.' },
    recording,
  });
  assert.equal(client.getState(), 'idle');
  assert.deepEqual(errors, [['The recording could not be saved.', recording]]);
});

test('worklet downmixes original PCM, transfers packet data and flushes partial frames with exact source counters', async () => {
  let Processor;
  const packets = [];
  class Base {
    constructor() {
      this.port = {
        postMessage(message, transfer) {
          packets.push(structuredClone(message, { transfer }));
        },
      };
    }
  }
  vm.runInNewContext(await moduleCode('web/app/mic-capture-worklet.ts'), {
    AudioWorkletProcessor: Base,
    sampleRate: 1000,
    registerProcessor(name, value) {
      Processor = value;
    },
    Float32Array,
  });
  const processor = new Processor({ processorOptions: { packetDurationMs: 20 } });
  processor.process([[new Float32Array(25).fill(0.4), new Float32Array(25).fill(0.2)]]);
  assert.equal(packets[0].frameCount, 20);
  assert.equal(packets[0].startFrame, 0);
  assert.equal(packets[0].buffer.byteLength, 80);
  assert.equal(new Float32Array(packets[0].buffer)[0], Math.fround(0.3));
  processor.port.onmessage({ data: { type: 'flush' } });
  assert.equal(packets[1].frameCount, 5);
  assert.equal(packets[1].startFrame, 20);
  assert.equal(packets[1].sequence, 1);
  assert.equal(packets[2].totalFrames, 25);
  const blocked = new Processor({ processorOptions: { packetDurationMs: 1 } });
  packets.length = 0;
  blocked.process([[new Float32Array(40)]]);
  assert.equal(packets.filter((packet) => packet.type === 'pcm').length, 32);
  assert.equal(packets.at(-1).type, 'capture-error');
});

test('a missing microphone rejects the start as missing, by the error name the browser gives', async () => {
  const h = await microphone();
  h.sandbox.navigator.mediaDevices.getUserMedia = async () => {
    throw Object.assign(new Error('none'), { name: 'NotFoundError' });
  };
  const client = h.api.create();
  await assert.rejects(
    client.start(),
    (error) => error.problem === 'missing' && error.message === 'No microphone was found.'
  );
  assert.equal(client.getState(), 'idle');
});

test('permission denial leaves capture idle and a later start can recover', async () => {
  const h = await microphone();
  const allowed = h.sandbox.navigator.mediaDevices.getUserMedia;
  h.sandbox.navigator.mediaDevices.getUserMedia = async () => {
    throw Object.assign(new Error('denied'), { name: 'NotAllowedError' });
  };
  const client = h.api.create();
  await assert.rejects(
    client.start(),
    (error) => error.problem === 'denied' && error.message === 'Microphone permission was denied.'
  );
  assert.equal(client.getState(), 'idle');
  h.sandbox.navigator.mediaDevices.getUserMedia = allowed;
  await h.start(client);
  assert.equal(client.getState(), 'running');
});

test('injected take writer receives metadata; failed stopped write reports status and preserves the job callback', async () => {
  const h = await microphone();
  const updates = [],
    statuses = [],
    stops = [];
  const writer = {
    id: 'injected-log',
    append() {},
    async flush() {},
    async update(patch) {
      updates.push(patch);
      if (patch.jobId) throw new Error('take storage failed');
    },
  };
  const client = h.api.create({
    onStatus: (value) => statuses.push(value),
    onStopped: (id, notice) => stops.push([id, notice]),
  });
  const starting = client.start({ take: writer });
  await tick();
  h.pcm();
  await starting;
  assert.equal(updates[0].sampleRate, 48000);
  h.event({ type: 'stopped', jobId: 'known-job' });
  await tick();
  assert.equal(updates[1].jobId, 'known-job');
  assert.ok(statuses.includes('take storage failed'));
  assert.deepEqual(stops, [['known-job', undefined]]);
  assert.equal(client.getState(), 'idle');
});

test('a take log that cannot be written ends a running take and keeps what was recorded', async () => {
  const h = await microphone();
  const stops = [];
  const errors = [];
  const writer = { id: 'practice-log', append() {}, async flush() {}, async update() {} };
  const client = h.api.create({
    onStopped: (jobId, notice) => stops.push([jobId, notice]),
    onError: (error) => errors.push(error),
  });
  const starting = client.start({ take: writer });
  await tick();
  h.pcm();
  await starting;
  client.interrupt(new Error('QuotaExceededError'));
  assert.equal(client.getState(), 'stopping');
  assert.equal(h.context().state, 'closed');
  assert.equal(h.controls.filter((control) => control === 'stop').length, 1);
  h.event({ type: 'stopped', jobId: 'held' });
  await tick();
  assert.deepEqual(
    stops.map(([id, why]) => [id, { ...why }]),
    [
      [
        'held',
        {
          message: 'The recording could not be written to browser storage. QuotaExceededError',
          cause: 'failure',
        },
      ],
    ]
  );
  assert.deepEqual(errors, []);
});

test('a take log that cannot be written during startup cancels the take', async () => {
  const h = await microphone({ autoStart: false });
  const errors = [];
  const client = h.api.create({ onError: (error) => errors.push(error) });
  const starting = client.start();
  await tick();
  client.interrupt(new Error('QuotaExceededError'));
  await assert.rejects(starting, /canceled/);
  assert.equal(client.getState(), 'idle');
  assert.deepEqual(errors, [
    'The recording could not be written to browser storage. QuotaExceededError The interrupted recording was not saved.',
  ]);
});
