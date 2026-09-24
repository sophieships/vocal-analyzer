import assert from 'node:assert/strict';
import test, { mock } from 'node:test';
import { ApplicationError } from '../../web/app/application/contracts';
import { ARCHIVE_LIMITS } from '../../web/app/storage/interchange';
import { createBrowserLiveRuntime, MAX_PREVIEW_CHUNKS, maxRecordingSamples } from '../../web/app/worker/live-capture';
import { ANALYSIS_MAX_SECONDS } from '../../web/app/application/audio-length';
import { createTakeRecovery } from '../../web/app/worker/live-capture';
import type { BrowserLiveOptions } from '../../web/app/worker/live-capture';
import { IDBFactory, IDBKeyRange } from 'fake-indexeddb';
import { memoryLocks } from './web-locks-fixture';
import { openTakeLog } from '../../web/app/storage/takes';
import { openBrowserStore } from '../../web/app/storage/store';
import { request, transaction } from '../../web/app/storage/database';
import { createBrowserApplication } from '../../web/app/application/browser';
import { validate } from '../../web/app/application/contracts';
import catalog from '../../web/app/application/catalog.json';
import { LIVE_PROTOCOL, parseLiveRequest } from '../../web/app/worker/live-protocol';
import type { LiveRequest } from '../../web/app/worker/live-protocol';
import { BrowserAnalysisRuntime } from '../../web/app/worker/scheduler';
import type { WorkerPort } from '../../web/app/worker/scheduler';
import { WORKER_PROTOCOL_VERSION } from '../../web/app/application/worker-protocol';
import type { LiveEvent } from '../../web/app/application/operations';

const flush = () => new Promise<void>(resolve => setImmediate(resolve));
class FakeWorker implements WorkerPort {
  onmessage: WorkerPort['onmessage'] = null;
  onerror: WorkerPort['onerror'] = null;
  onmessageerror: WorkerPort['onmessageerror'] = null;
  messages: LiveRequest[] = [];
  /** Answers `close` with `closed` unless set to false. */
  closes = true;
  postMessage(message: unknown, transfer?: Transferable[]) {
    const request = parseLiveRequest(structuredClone(message, { transfer }));
    this.messages.push(request);
    if (request.type === 'close' && this.closes) this.reply({ type: 'closed' });
  }
  terminate() {}
  reply(event: object) { this.onmessage?.({ data: { kind: 'live', version: LIVE_PROTOCOL, id: this.messages[0].id, ...event } } as MessageEvent); }
}
const config = { schema_version: 'realtime-config-v1', sample_rate_hz: 16000, channel_count: 1 };

test('droppable bounded previews retain complete original recording at source rate', async () => {
  const worker = new FakeWorker(); const events: LiveEvent[] = [];
  let saved: File | undefined;
  const runtime = createBrowserLiveRuntime({ manifestUrl: 'https://example.test/manifest.json',
    runtime: { reserveLive: async () => ({ worker, release() {} }) },
    finalize: async file => { saved = file; return { job_id: 'saved' }; },
  });
  const capture = runtime.startLive(config, event => events.push(event));
  await flush(); worker.reply({ type: 'started', config });
  for (let i = 0; i < 10; i++) capture.sendAudio(new Float32Array(1600).fill(i / 10).buffer);
  assert.equal(worker.messages.length, 2);
  const feed = worker.messages[1]; assert.equal(feed.type, 'feed');
  worker.reply({ type: 'packets', sequence: 0, packets: [] });
  const next = worker.messages[2]; assert.equal(next.type, 'feed');
  if (next.type !== 'feed') throw new Error('missing feed');
  assert.equal(next.droppedPackets, 9 - MAX_PREVIEW_CHUNKS);
  assert.equal(next.timestamp, 0.6);
  capture.stop(); await flush();
  assert.equal(saved?.size, 44 + 16000 * 2);
  const bytes = await saved!.arrayBuffer();
  assert.equal(new DataView(bytes).getUint32(24, true), 16000);
  const samples = new Int16Array(bytes.slice(44));
  assert.equal(samples[0], 0); assert.equal(samples[15999], 29490);
  assert.deepEqual(events.at(-1), { type: 'stopped', jobId: 'saved' });
});

test('an interruption before one second of audio keeps nothing and aborts the reservation', async () => {
  const worker = new FakeWorker(); const events: LiveEvent[] = [];
  let signal: AbortSignal | undefined; let finalized = false;
  const runtime = createBrowserLiveRuntime({ manifestUrl: '/manifest.json',
    runtime: { reserveLive: async input => { signal = input; return { worker, release() {} }; } },
    finalize: async () => { finalized = true; return { job_id: 'bad' }; },
  });
  const capture = runtime.startLive(config, event => events.push(event));
  await flush(); worker.reply({ type: 'started', config });
  capture.sendAudio(new Float32Array(1600).buffer); worker.onerror!({} as ErrorEvent);
  assert.equal(capture.isOpen(), false); assert.equal(signal?.aborted, true);
  assert.equal(finalized, false); assert.equal(events.at(-1)?.type, 'error');
});

async function recording(options: { sampleRate?: number; save?: () => Promise<{ job_id: string }>; takes?: BrowserLiveOptions['takes'] } = {}) {
  const worker = new FakeWorker(); const events: LiveEvent[] = [];
  const saves: { file: File; mode: string; label?: string }[] = [];
  const liveConfig = { ...config, sample_rate_hz: options.sampleRate ?? 16000 };
  const runtime = createBrowserLiveRuntime({ manifestUrl: '/manifest.json',
    runtime: { reserveLive: async () => ({ worker, release() {} }) },
    finalize: async (file, _settings, mode, label) => { saves.push({ file, mode, label }); return (options.save ?? (async () => ({ job_id: 'held' })))(); },
    takes: options.takes,
  });
  const capture = runtime.startLive(liveConfig, event => events.push(event), { mode: 'hold', label: 'Practice' });
  await flush(); worker.reply({ type: 'started', config: liveConfig });
  return { worker, events, saves, capture };
}
const twoSeconds = (capture: { sendAudio(samples: ArrayBuffer): void }) => {
  for (let i = 0; i < 20; i++) capture.sendAudio(new Float32Array(1600).fill(0.25).buffer);
};

const previewFailures: [string, (worker: FakeWorker) => void][] = [
  ['worker crash', worker => worker.onerror!({} as ErrorEvent)],
  ['unreadable worker message', worker => worker.onmessageerror!({} as MessageEvent)],
  ['worker error response', worker => worker.reply({ type: 'error', error: { code: 'LIVE_FAILED', message: 'Preview failed.' } })],
  ['malformed packet', worker => worker.reply({ type: 'packets', sequence: 7, packets: [] })],
];
for (const [name, breakPreview] of previewFailures) {
  test(`a preview failure keeps the recorded take: ${name}`, async () => {
    const { worker, events, saves, capture } = await recording();
    twoSeconds(capture); breakPreview(worker); await flush();
    assert.equal(capture.isOpen(), false);
    assert.deepEqual(events.slice(1).map(event => event.type), ['interrupted', 'stopped']);
    assert.deepEqual(events.at(-1), { type: 'stopped', jobId: 'held' });
    assert.equal(saves.length, 1); assert.equal(saves[0].mode, 'hold'); assert.equal(saves[0].label, 'Practice');
    assert.equal(saves[0].file.size, 44 + 32000 * 2);
  });
}

test('a live worker that stops responding keeps the recorded take', async () => {
  mock.timers.enable({ apis: ['setTimeout'] });
  try {
    const { events, saves, capture } = await recording();
    twoSeconds(capture); mock.timers.tick(30000); await flush();
    const interrupted = events.find(event => event.type === 'interrupted');
    assert.match(interrupted?.type === 'interrupted' ? interrupted.error.message : '', /stopped responding/);
    assert.deepEqual(events.at(-1), { type: 'stopped', jobId: 'held' });
    assert.equal(saves[0].file.size, 44 + 32000 * 2);
  } finally { mock.timers.reset(); }
});

test('the duration limit keeps audio up to the limit and saves it', async () => {
  const sampleRate = 8000; const chunk = 700000;
  const { events, saves, capture } = await recording({ sampleRate });
  while (capture.isOpen()) capture.sendAudio(new Float32Array(chunk).fill(0.5).buffer);
  await flush();
  const interrupted = events.find(event => event.type === 'interrupted');
  assert.ok(interrupted?.type === 'interrupted');
  assert.equal(interrupted.error.code, 'RESOURCE_EXHAUSTED');
  assert.match(interrupted.error.message, /limit of 2 minutes/);
  assert.equal(saves[0].file.size, 44 + ANALYSIS_MAX_SECONDS * sampleRate * 2);
  assert.deepEqual(events.at(-1), { type: 'stopped', jobId: 'held' });
});

test('the recording limit is the stated duration at 48 kHz and fits a backup artifact at any rate', () => {
  assert.equal(maxRecordingSamples(48000) / 48000, ANALYSIS_MAX_SECONDS);
  assert.ok(44 + maxRecordingSamples(192000) * 2 <= ARCHIVE_LIMITS.artifactBytes);
});

test('a save failure on stop hands the take back for download', async () => {
  const { events, capture } = await recording({ save: async () => { throw new ApplicationError('STORAGE_QUOTA', 'Browser storage is full.'); } });
  twoSeconds(capture); capture.stop(); await flush();
  const last = events.at(-1);
  assert.ok(last?.type === 'error');
  assert.equal(last.error.code, 'STORAGE_QUOTA');
  assert.match(last.error.message, /could not be saved\. Browser storage is full\. Download the take/);
  assert.equal(last.recording?.size, 44 + 32000 * 2);
  const samples = new Int16Array((await last.recording!.arrayBuffer()).slice(44));
  assert.equal(samples[31999], 8192);
});

test('a save failure after a preview failure hands the take back for download', async () => {
  const { worker, events, capture } = await recording({ save: async () => { throw new ApplicationError('STORAGE_QUOTA', 'Browser storage is full.'); } });
  twoSeconds(capture); worker.onerror!({} as ErrorEvent); await flush();
  assert.deepEqual(events.slice(1).map(event => event.type), ['interrupted', 'error']);
  const last = events.at(-1);
  assert.equal(last?.type === 'error' ? last.recording?.size : 0, 44 + 32000 * 2);
});

/**
 * Answers both acoustic-worker protocols as the worker does: a live session per `start`,
 * one packets reply per feed, `closed` for `close`, and a report for each analysis.
 */
class ProtocolWorker implements WorkerPort {
  onmessage: WorkerPort['onmessage'] = null;
  onerror: WorkerPort['onerror'] = null;
  onmessageerror: WorkerPort['onmessageerror'] = null;
  terminated = false;
  session?: string;
  analyses = 0;
  /** WebAssembly memory reported after each analysis; the measured size after a 10 s take. */
  heapBytes = 286e6;
  /** The answer to the next `close`; undefined answers `closed`. */
  closeError?: { code: string; message: string };
  postMessage(message: unknown, transfer?: Transferable[]) {
    const data = structuredClone(message, { transfer }) as Record<string, unknown>;
    queueMicrotask(() => this.onmessage?.({ data: this.answer(data) } as MessageEvent));
  }
  terminate() { this.terminated = true; }
  send(data: object) { this.onmessage?.({ data } as MessageEvent); }
  private answer(data: Record<string, unknown>): object {
    if (data.kind === 'live') {
      const request = parseLiveRequest(data);
      const identity = { kind: 'live', version: LIVE_PROTOCOL, id: request.id };
      if (request.type === 'start') {
        if (this.session) return { ...identity, type: 'error', error: { code: 'JOB_CONFLICT', message: 'Live analysis is already active.' } };
        this.session = request.id;
        return { ...identity, type: 'started', config: request.config };
      }
      if (request.type === 'feed') return { ...identity, type: 'packets', sequence: request.sequence, packets: [] };
      this.session = undefined;
      const error = this.closeError;
      this.closeError = undefined;
      return error ? { ...identity, type: 'error', error } : { ...identity, type: 'closed' };
    }
    const { request, bytes } = data as { request: { jobId: string; requestId: string; generation: number }; bytes: ArrayBuffer };
    this.analyses += 1;
    return { version: WORKER_PROTOCOL_VERSION, jobId: request.jobId, requestId: request.requestId,
      generation: request.generation, type: 'result', result: wavReport(bytes), artifacts: [], heapBytes: this.heapBytes };
  }
}
const appConfig = { analysis_settings: {}, capabilities: {}, goal_profile: 'feminine_reference', show_classification: true,
  supported_models: ['tiny'], supported_backends: ['auto'], whisper_model: 'tiny', whisper_backend: 'auto' };
/** Live capture on the real scheduler, with Save queueing the take's analysis as the application does. */
function practice() {
  const workers: ProtocolWorker[] = [];
  const scheduler = new BrowserAnalysisRuntime({ manifestUrl: '/manifest.json', createWorker: () => {
    const worker = new ProtocolWorker(); workers.push(worker); return worker;
  } });
  const analyses: Promise<unknown>[] = [];
  const live = createBrowserLiveRuntime({ manifestUrl: '/manifest.json', runtime: scheduler,
    finalize: async file => {
      const jobId = crypto.randomUUID();
      analyses.push(scheduler.analyze({ jobId, requestId: jobId, generation: 1, file, settings: {},
        preferences: { schema_version: 2 }, config: appConfig }));
      return { job_id: jobId };
    } });
  async function take(end: 'stop' | 'discard') {
    const events: LiveEvent[] = [];
    const capture = live.startLive(config, event => events.push(event));
    await waitFor(() => capture.isOpen());
    twoSeconds(capture);
    capture[end]();
    await waitFor(() => events.some(event => event.type === (end === 'stop' ? 'stopped' : 'discarded')));
    return events;
  }
  return { workers, scheduler, analyses, live, take };
}
const waitFor = async (done: () => boolean) => {
  for (let i = 0; i < 500; i++) { if (done()) return; await flush(); }
  throw new Error('The expected state was not reached.');
};

test('one worker serves repeated takes through Stop, Save and Discard without restarting', async () => {
  const { workers, scheduler, analyses, take } = practice();
  for (let i = 0; i < 10; i++) {
    await take('stop');
    await take('discard');
  }
  await Promise.all(analyses);
  assert.equal(analyses.length, 10);
  assert.equal(workers.length, 1);
  assert.equal(workers[0].terminated, false);
  assert.equal(workers[0].analyses, 10);
  scheduler.dispose();
});

test('an analysis that leaves a large heap retires the worker, and the next take starts a new one', async () => {
  const { workers, scheduler, analyses, take } = practice();
  await take('stop');
  await Promise.all(analyses);
  workers[0].heapBytes = 690e6; // measured after analyzing 60 s of audio
  await take('stop');
  await Promise.all(analyses);
  assert.equal(workers[0].analyses, 2, 'the saved take is analyzed on the worker that recorded it');
  assert.equal(workers[0].terminated, true);
  assert.equal(workers.length, 1, 'no worker starts before the next operation');
  const events = await take('stop');
  assert.equal(events[0].type, 'started');
  await Promise.all(analyses);
  assert.equal(workers.length, 2);
  assert.equal(workers[1].analyses, 1);
  assert.equal(workers[1].terminated, false);
  scheduler.dispose();
});

test('a packet from an earlier take is dropped by the next take on the same worker', async () => {
  const { workers, scheduler, live, take } = practice();
  await take('discard');
  const events: LiveEvent[] = [];
  const capture = live.startLive(config, event => events.push(event));
  await waitFor(() => capture.isOpen());
  const worker = workers[0];
  const earlier = { kind: 'live', version: LIVE_PROTOCOL, id: crypto.randomUUID() };
  worker.send({ ...earlier, type: 'packets', sequence: 0, packets: [] });
  worker.send({ ...earlier, type: 'error', error: { code: 'CANCELLED', message: 'Live session is no longer current.' } });
  twoSeconds(capture);
  await flush();
  capture.discard();
  await take('stop');
  assert.deepEqual(events.map(event => event.type), ['started', 'discarded']);
  assert.equal(workers.length, 1);
  scheduler.dispose();
});

test('a failed close terminates the worker and the next take starts on a new one', async () => {
  const { workers, scheduler, analyses, take } = practice();
  await take('discard');
  workers[0].closeError = { code: 'ENGINE_ERROR', message: 'Session cleanup failed.' };
  await take('stop');
  await Promise.all(analyses);
  assert.equal(workers[0].terminated, true);
  assert.equal(workers.length, 2, 'the saved take is analyzed on a new worker');
  const events = await take('stop');
  assert.equal(events[0].type, 'started');
  await Promise.all(analyses);
  assert.equal(workers.length, 2);
  assert.equal(workers[1].terminated, false);
  scheduler.dispose();
});

test('a worker that does not answer close is terminated', async () => {
  const { workers, scheduler, live } = practice();
  const events: LiveEvent[] = [];
  const capture = live.startLive(config, event => events.push(event));
  await waitFor(() => capture.isOpen());
  mock.timers.enable({ apis: ['setTimeout'] });
  try {
    workers[0].postMessage = () => {};
    capture.discard();
    assert.equal(workers[0].terminated, false);
    mock.timers.tick(30000);
    assert.equal(workers[0].terminated, true);
  } finally { mock.timers.reset(); }
  scheduler.dispose();
});

test('a live start that fails to load the runtime package reports the package failure', async () => {
  const worker = new FakeWorker(); const events: LiveEvent[] = [];
  let failures = 0; const releases: (boolean | undefined)[] = [];
  const runtime = createBrowserLiveRuntime({ manifestUrl: '/manifest.json',
    runtime: { reserveLive: async () => ({ worker, release(reusable) { releases.push(reusable); } }) },
    finalize: async () => ({ job_id: 'unused' }), onPackageFailure: () => { failures += 1; } });
  runtime.startLive(config, event => events.push(event));
  await flush();
  worker.reply({ type: 'error', error: { code: 'PACKAGE_FAILURE', message: 'Package integrity check failed: pyodide.asm.wasm' } });
  assert.equal(failures, 1);
  assert.deepEqual(releases, [undefined], 'the worker is released for termination');
  const last = events.at(-1);
  assert.equal(last?.type === 'error' ? last.error.code : undefined, 'PACKAGE_FAILURE');
});

// Recovery of takes whose tab closed before Stop saved them.
// The take log reads key ranges through the global IDBKeyRange, as a browser provides it.
globalThis.IDBKeyRange = IDBKeyRange;

const settle = async (done: () => Promise<boolean>) => {
  for (let i = 0; i < 500; i++) { if (await done()) return; await flush(); }
  throw new Error('The take log did not settle.');
};
/** Waits until the logs in the database hold `samples` samples (ascending), read without locks as another tab would. */
const logged = (factory: IDBFactory, samples: number[]) => settle(async () => {
  const observer = await openTakeLog({ indexedDB: factory, locks: null });
  const takes = await observer.list();
  observer.close();
  return JSON.stringify(takes.map(take => take.record?.sampleCount).sort((a, b) => a! - b!)) === JSON.stringify(samples);
});
function wavReport(file: ArrayBuffer) {
  const view = new DataView(file);
  const sampleRate = view.getUint32(24, true);
  const duration = view.getUint32(40, true) / 2 / sampleRate;
  return validate('AnalysisReport', {
    analysis: { audio_info: { duration_seconds: duration, sample_rate: sampleRate, num_channels: 1, file_path: 'take.wav' }, pitch: { mean: 200, median: 200, min: 180, max: 220, std_dev: 10, range: 40, percentage_voiced: 1 }, formants: {}, harmonicity: { mean_hnr_db: null }, spectral_tilt: null },
    timeline: { duration, pitch_contour: [[0, null]], formant_tracks: [], intensity_contour: [], waveform_samples: [], waveform_sample_rate: 4000 }, metrics: [],
  });
}
async function browserApplication(factory: IDBFactory, locks: LockManager) {
  const files = new Map<string, Blob>();
  const store = await openBrowserStore({ indexedDB: factory, channel: null, locks, blobs: {
    async put(id, blob) { files.set(id, blob); }, async get(id) { return files.get(id)!; },
    async remove(id) { files.delete(id); }, async keys() { return [...files.keys()]; },
  } });
  return createBrowserApplication({ store, identity: { id: 'test-runtime', version: '1' },
    runtime: { async analyze(task) { return wavReport(await task.file.arrayBuffer()); }, async presentReport(value) { return value; }, cancel() {}, dispose() {} },
    exercises: async () => validate('ExerciseLibrary', catalog.exercises) });
}
const voice = (i: number) => new Float32Array(1600).map((_, j) => Math.sin((i * 1600 + j) / 7) * 0.8);

test('a take interrupted by closing the tab is offered on the next start and saves as a session of its length', async t => {
  mock.timers.enable({ apis: ['setInterval'] });
  t.after(() => mock.timers.reset());
  const factory = new IDBFactory();
  // The first tab records 2.5 s before the log's timer writes it, then 0.3 s more, and is killed
  // before the next write: the log keeps what was written.
  const firstTab = memoryLocks();
  const { capture } = await recording({ takes: await openTakeLog({ indexedDB: factory, locks: firstTab }) });
  for (let i = 0; i < 25; i++) capture.sendAudio(voice(i).buffer);
  mock.timers.tick(500);
  for (let i = 25; i < 28; i++) capture.sendAudio(voice(i).buffer);
  await logged(factory, [40000]);
  const sameBrowser = await openTakeLog({ indexedDB: factory, locks: firstTab });
  assert.deepEqual(await sameBrowser.list(), [], 'a take another tab is still recording is not offered');

  // The next start of the application.
  const locks = memoryLocks();
  const app = await browserApplication(factory, locks);
  const takes = await openTakeLog({ indexedDB: factory, locks });
  const recovery = createTakeRecovery(takes, (file, settings, mode, label) => app.finalizeRecording(file, settings, mode, label));
  const [offered, ...others] = await recovery.list();
  assert.equal(others.length, 0);
  assert.deepEqual({ ...offered, id: '', startedAt: '' }, { id: '', startedAt: '', durationSeconds: 2.5, label: 'Practice', savable: true });

  // The recovered file is the file Stop saves for the same audio.
  const normal = await recording();
  for (let i = 0; i < 25; i++) normal.capture.sendAudio(voice(i).buffer);
  normal.capture.stop(); await flush();
  assert.deepEqual(new Uint8Array(await (await recovery.file(offered.id)).arrayBuffer()), new Uint8Array(await normal.saves[0].file.arrayBuffer()));

  const { job_id } = await recovery.save(offered.id);
  await settle(async () => (await app.getJob(job_id)).status === 'done');
  const [session] = (await app.listSessions()).items;
  assert.equal(session.id, job_id);
  assert.equal(session.duration_seconds, 2.5);
  assert.equal(session.label, 'Practice');
  assert.deepEqual(await recovery.list(), [], 'a saved take is no longer offered');
  app.dispose(); capture.close();
});

test('a take log never holds more than the recording limit', async t => {
  mock.timers.enable({ apis: ['setInterval'] });
  t.after(() => mock.timers.reset());
  const factory = new IDBFactory();
  const log = await openTakeLog({ indexedDB: factory, locks: null });
  const failures: unknown[] = [];
  const writer = log.begin({ sampleRate: 8000, maxSamples: 1000, settings: {}, label: null }, error => failures.push(error));
  writer.append(new Int16Array(800).buffer);
  writer.append(new Int16Array(100).buffer);
  await writer.close();
  const refused = log.begin({ sampleRate: 8000, maxSamples: 1000, settings: {}, label: null }, error => failures.push(error));
  refused.append(new Int16Array(600).buffer);
  mock.timers.tick(500);
  await logged(factory, [600, 900]);
  refused.append(new Int16Array(600).buffer);
  await refused.close();
  assert.deepEqual(failures.map(error => (error as ApplicationError).code), ['RESOURCE_EXHAUSTED']);
  assert.deepEqual((await log.list()).map(take => take.record?.sampleCount).sort(), [600, 900]);

  // A capture that reaches the limit logs exactly the limit. Its save fails here, so the log stays.
  const sampleRate = 8000;
  const { capture } = await recording({ sampleRate, takes: log,
    save: async () => { throw new ApplicationError('STORAGE_QUOTA', 'Browser storage is full.'); } });
  while (capture.isOpen()) capture.sendAudio(new Float32Array(700000).fill(0.5).buffer);
  await logged(factory, [600, 900, maxRecordingSamples(sampleRate)]);
});

test('the take log is deleted once the take is saved or discarded, and kept when the save fails', async () => {
  const factory = new IDBFactory();
  const log = await openTakeLog({ indexedDB: factory, locks: null });
  const saved = await recording({ takes: log });
  twoSeconds(saved.capture); saved.capture.stop();
  const discarded = await recording({ takes: log });
  twoSeconds(discarded.capture); discarded.capture.discard();
  const failed = await recording({ takes: log, save: async () => { throw new ApplicationError('STORAGE_QUOTA', 'Browser storage is full.'); } });
  twoSeconds(failed.capture); failed.capture.stop();
  const tooShort = await recording({ takes: log });
  tooShort.capture.sendAudio(new Float32Array(1600).buffer); tooShort.capture.stop();
  await logged(factory, [32000]);
  assert.equal(failed.events.at(-1)?.type, 'error');
});

const take = { sampleRate: 8000, maxSamples: 8000 * 60, settings: {}, label: null };
const packet = () => new Int16Array(160).buffer;

test('a take log writes on an interval, not per packet, and keeps every packet', async t => {
  mock.timers.enable({ apis: ['setInterval'] });
  t.after(() => mock.timers.reset());
  const factory = new IDBFactory();
  const log = await openTakeLog({ indexedDB: factory, locks: null });
  let writes = 0;
  const transaction = log.database.transaction.bind(log.database);
  mock.method(log.database, 'transaction', (names: string[], mode: IDBTransactionMode, options?: IDBTransactionOptions) => {
    if (mode === 'readwrite') writes += 1;
    return transaction(names, mode, options);
  });
  const failures: unknown[] = [];
  const writer = log.begin(take, error => failures.push(error));
  // Two seconds of 20 ms packets, with the event loop running between packets as it does while recording.
  for (let i = 1; i <= 100; i++) {
    writer.append(packet()); mock.timers.tick(20); await flush();
    if (i % 25 === 0) await logged(factory, [i * 160]);
  }
  await writer.close();
  assert.ok(writes <= 5, `${writes} writes in 2 s`);
  assert.deepEqual(failures, []);
  const [{ id }] = await log.list();
  assert.equal((await log.read(id)).chunks.length, 100);
});

test('a take stopped before its first interval writes its log before closing', async () => {
  const factory = new IDBFactory();
  const log = await openTakeLog({ indexedDB: factory, locks: null });
  const writer = log.begin(take, error => assert.fail(String(error)));
  writer.append(packet());
  await writer.close();
  assert.deepEqual((await log.list()).map(logged => logged.record?.sampleCount), [160]);
});

test('hiding or leaving the page writes the queued audio at once', async t => {
  const page = new EventTarget();
  const document = Object.assign(new EventTarget(), { visibilityState: 'visible' });
  Object.assign(globalThis, { document, addEventListener: page.addEventListener.bind(page), removeEventListener: page.removeEventListener.bind(page) });
  t.after(() => { for (const key of ['document', 'addEventListener', 'removeEventListener']) delete (globalThis as Record<string, unknown>)[key]; });
  const factory = new IDBFactory();
  const log = await openTakeLog({ indexedDB: factory, locks: null });
  const writer = log.begin(take, error => assert.fail(String(error)));
  writer.append(packet());
  document.visibilityState = 'hidden'; document.dispatchEvent(new Event('visibilitychange'));
  await logged(factory, [160]);
  writer.append(packet());
  page.dispatchEvent(new Event('pagehide'));
  await logged(factory, [320]);
  // Leaving the page while a write runs writes the audio queued behind it once that write ends.
  writer.append(packet());
  page.dispatchEvent(new Event('pagehide'));
  writer.append(packet());
  page.dispatchEvent(new Event('pagehide'));
  await logged(factory, [640]);
  await writer.close();
});

test('a storage failure during a write stops the take and saves the audio recorded so far', async t => {
  mock.timers.enable({ apis: ['setInterval'] });
  t.after(() => mock.timers.reset());
  const factory = new IDBFactory();
  const log = await openTakeLog({ indexedDB: factory, locks: null });
  // The browser aborts the first write's transaction after its requests succeed.
  let aborted = false;
  const transaction = log.database.transaction.bind(log.database);
  mock.method(log.database, 'transaction', (names: string[], mode: IDBTransactionMode, options?: IDBTransactionOptions) => {
    const tx = transaction(names, mode, options);
    if (mode !== 'readwrite' || aborted) return tx;
    aborted = true;
    const objectStore = tx.objectStore.bind(tx);
    tx.objectStore = name => {
      const store = objectStore(name);
      if (name === 'takes') {
        const put = store.put.bind(store);
        store.put = (...args) => { const written = put(...args); written.addEventListener('success', () => tx.abort()); return written; };
      }
      return store;
    };
    return tx;
  });
  const { events, saves, capture } = await recording({ takes: log });
  twoSeconds(capture); mock.timers.tick(500);
  await settle(async () => !capture.isOpen() && events.at(-1)?.type === 'stopped');
  const interrupted = events.find(event => event.type === 'interrupted');
  assert.ok(interrupted?.type === 'interrupted');
  assert.equal(interrupted.error.code, 'RECORDING_STORAGE_FAILED');
  assert.match(interrupted.error.message, /Storage transaction was interrupted/);
  assert.equal(saves[0].file.size, 44 + 32000 * 2);
  await logged(factory, []);
});

test('audio queued behind a stalled write fails the take instead of growing without limit', async t => {
  mock.timers.enable({ apis: ['setInterval'] });
  t.after(() => mock.timers.reset());
  const factory = new IDBFactory();
  // The first write waits for the capture's lock, which the browser withholds.
  let grant!: () => void;
  const granted = new Promise<void>(resolve => { grant = resolve; });
  const locks = { request: async (name: string, _options: LockOptions, callback: (lock: Lock) => unknown) => {
    await granted; return callback({ name, mode: 'exclusive' } as Lock);
  } } as unknown as LockManager;
  const log = await openTakeLog({ indexedDB: factory, locks });
  const failures: unknown[] = [];
  const writer = log.begin(take, error => failures.push(error));
  writer.append(packet()); mock.timers.tick(500);
  for (let i = 0; i < 10 * 50; i++) writer.append(packet());
  await flush();
  assert.deepEqual(failures, []);
  writer.append(packet()); await flush();
  assert.deepEqual(failures.map(error => (error as ApplicationError).code), ['RESOURCE_EXHAUSTED']);
  grant(); await writer.close();
  assert.equal(failures.length, 1);
  await logged(factory, [160]);
});

function failingLog(writes: number): BrowserLiveOptions['takes'] {
  let appended = 0;
  return { begin: (_take, onFailure) => ({ id: 'log', close: async () => {}, remove: async () => {},
    append() { if (++appended > writes) queueMicrotask(() => onFailure(new ApplicationError('STORAGE_QUOTA', 'Browser storage is full.'))); } }) };
}

test('a failed take log write stops the capture and saves the take recorded so far', async () => {
  const { events, saves, capture } = await recording({ takes: failingLog(20) });
  twoSeconds(capture); capture.sendAudio(new Float32Array(1600).buffer); await flush();
  assert.equal(capture.isOpen(), false);
  const interrupted = events.find(event => event.type === 'interrupted');
  assert.ok(interrupted?.type === 'interrupted');
  assert.equal(interrupted.error.code, 'RECORDING_STORAGE_FAILED');
  assert.match(interrupted.error.message, /Browser storage is full/);
  assert.deepEqual(events.at(-1), { type: 'stopped', jobId: 'held' });
  assert.equal(saves[0].file.size, 44 + 33600 * 2);

  const early = await recording({ takes: failingLog(0) });
  early.capture.sendAudio(new Float32Array(1600).buffer); await flush();
  assert.equal(early.capture.isOpen(), false);
  assert.equal(early.saves.length, 0);
  assert.equal(early.events.at(-1)?.type, 'error');
});

test('a log this version cannot read is offered for download and discard, never saved', async () => {
  const factory = new IDBFactory();
  const log = await openTakeLog({ indexedDB: factory, locks: null });
  await transaction(log.database, ['takes', 'chunks'], 'readwrite', async tx => {
    await request(tx.objectStore('takes').put({ version: 9, id: 'future' }, 'future'));
    await request(tx.objectStore('chunks').put(new Uint8Array([1, 2, 3]).buffer, ['future', 0]));
    await request(tx.objectStore('chunks').put(new Uint8Array([4]).buffer, ['orphan', 0]));
  });
  let finalized = false;
  const recovery = createTakeRecovery(log, async () => { finalized = true; return { job_id: 'x' }; });
  assert.deepEqual((await recovery.list()).map(take => [take.id, take.savable, take.durationSeconds]).sort(), [['future', false, null], ['orphan', false, null]]);
  assert.deepEqual([...new Uint8Array(await (await recovery.file('future')).arrayBuffer())], [1, 2, 3]);
  await assert.rejects(recovery.save('future'), { code: 'TAKE_UNREADABLE' });
  assert.equal(finalized, false);
  await recovery.discard('future'); await recovery.discard('orphan');
  assert.deepEqual(await recovery.list(), []);
});

test('a take is saved once while two tabs offer it, and not while it is recording', async t => {
  mock.timers.enable({ apis: ['setInterval'] });
  t.after(() => mock.timers.reset());
  const factory = new IDBFactory();
  const locks = memoryLocks();
  const recordingTab = await recording({ takes: await openTakeLog({ indexedDB: factory, locks }) });
  twoSeconds(recordingTab.capture); mock.timers.tick(500);
  await logged(factory, [32000]);
  const observer = await openTakeLog({ indexedDB: factory, locks: null });
  const [running] = await observer.list();
  const recovery = createTakeRecovery(await openTakeLog({ indexedDB: factory, locks }), async () => ({ job_id: 'saved' }));
  await assert.rejects(recovery.save(running.id), { code: 'TAKE_BUSY' });
  await assert.rejects(recovery.discard(running.id), { code: 'TAKE_BUSY' });
  recordingTab.capture.close();
});
