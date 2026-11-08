import assert from 'node:assert/strict';
import test, { mock } from 'node:test';
import { ApplicationError } from '../../web/app/application/contracts';
import { ARCHIVE_LIMITS } from '../../web/app/storage/archive-format';
import { createBrowserLiveRuntime, MAX_PREVIEW_CHUNKS, maxRecordingSamples } from '../../web/app/worker/live-capture';
import { ANALYSIS_MAX_SECONDS } from '../../web/app/application/audio-length';
import { FakeWorker, config, flush, recording, twoSeconds, wavReport } from './browser-live-fixture';
import { taskProvenance } from './browser-worker-fixture';
import { LIVE_PROTOCOL, parseLiveRequest } from '../../web/app/worker/live-protocol';
import type { LiveRequest } from '../../web/app/worker/live-protocol';
import { BrowserAnalysisRuntime } from '../../web/app/worker/scheduler';
import type { WorkerPort } from '../../web/app/worker/scheduler';
import { WORKER_PROTOCOL_VERSION } from '../../web/app/application/worker-protocol';
import type { LiveEvent } from '../../web/app/application/operations';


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

test('a save that finishes after the capture is closed still reports the held job', async () => {
  let resolveSave!: (result: { job_id: string }) => void;
  const { events, capture } = await recording({ save: () => new Promise(resolve => { resolveSave = resolve; }) });
  twoSeconds(capture); capture.stop(); await flush();
  capture.close();
  resolveSave({ job_id: 'held-late' }); await flush();
  assert.deepEqual(events.at(-1), { type: 'stopped', jobId: 'held-late' });
});

test('a save that fails after the capture is closed still hands the take back', async () => {
  let rejectSave!: (error: Error) => void;
  const { events, capture } = await recording({ save: () => new Promise((_resolve, reject) => { rejectSave = reject; }) });
  twoSeconds(capture); capture.stop(); await flush();
  capture.close();
  rejectSave(new ApplicationError('STORAGE_QUOTA', 'Browser storage is full.')); await flush();
  const last = events.at(-1);
  assert.equal(last?.type === 'error' ? last.recording?.size : 0, 44 + 32000 * 2);
});

test('a take discarded while it is saved reports only the discard', async () => {
  let resolveSave!: (result: { job_id: string }) => void;
  const { events, capture } = await recording({ save: () => new Promise(resolve => { resolveSave = resolve; }) });
  twoSeconds(capture); capture.stop(); await flush();
  capture.discard();
  resolveSave({ job_id: 'held-late' }); await flush();
  assert.deepEqual(events.map(event => event.type), ['started', 'discarded']);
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
const appConfig = { analysis_settings: {}, capabilities: {}, goal_profile: 'feminine_reference', goal_profile_chosen: true, show_classification: true,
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
        preferences: { schema_version: 2 }, config: appConfig, provenance: taskProvenance }));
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
