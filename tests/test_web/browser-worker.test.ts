import assert from 'node:assert/strict';
import test from 'node:test';
import { ApplicationError } from '../../web/app/application/contracts';
import { BrowserAnalysisRuntime } from '../../web/app/worker/scheduler';
import type { AnalysisTask } from '../../web/app/worker/scheduler';
import { FakeWorker, flush, report, setup, task } from './browser-worker-fixture';

/** WebAssembly memory after an analysis of a 10 s take. */
const heapBytes = 286e6;
const cancelled = (error: unknown) =>
  error instanceof ApplicationError && error.code === 'CANCELLED';

test('serializes analyses and shares immutable audio while preserving source input', async () => {
  const { runtime, workers } = setup();
  const first = task('one');
  const a = runtime.analyze(first);
  const b = runtime.analyze(task('two'));
  await flush();
  assert.equal(workers[0].messages.length, 1);
  assert.equal(await first.file.text(), 'source');
  assert.equal(await workers[0].messages[0].audio.text(), 'source');
  workers[0].event({ type: 'result', result: report, artifacts: [], heapBytes });
  assert.deepEqual(await a, report);
  await flush();
  assert.equal(workers[0].messages.length, 2);
  workers[0].event({ type: 'result', result: report, artifacts: [], heapBytes });
  await b;
  runtime.dispose();
});

test('cancel/retry recreates worker and rejects stale delivery even with same store generation', async () => {
  const { runtime, workers } = setup();
  const a = runtime.analyze(task('one'));
  const rejected = assert.rejects(a, cancelled);
  await flush();
  const staleHandler = workers[0].onmessage!;
  const staleRequest = workers[0].messages[0].request;
  runtime.cancel('one');
  await rejected;
  assert.equal(workers[0].terminated, true);
  const b = runtime.analyze(task('one'));
  await flush();
  staleHandler({
    data: { ...staleRequest, type: 'result', result: report, artifacts: [], heapBytes },
  } as MessageEvent);
  workers[1].event({ type: 'result', result: report, artifacts: [], heapBytes });
  assert.deepEqual(await b, report);
  runtime.dispose();
});

test('a large analysis delivers its result and retires before the next job', async (t) => {
  const { runtime, workers } = setup();
  t.after(() => runtime.dispose());
  const large = runtime.analyze(task('long'));
  const small = runtime.analyze(task('short'));
  await flush();
  workers[0].event({ type: 'result', result: report, artifacts: [], heapBytes: 512 * 2 ** 20 });
  assert.deepEqual(await large, report);
  await flush();
  assert.ok(workers[0].terminated);
  assert.equal(workers[1].messages[0].request.jobId, 'short');
  workers[1].event({ type: 'result', result: report, artifacts: [], heapBytes });
  assert.deepEqual(await small, report);
});

test('a canceled vowel request cannot start or hold a worker', () => {
  const { runtime, workers } = setup();
  assert.throws(() => runtime.openVowelSnapshot(AbortSignal.abort(), assert.fail), cancelled);
  assert.equal(workers.length, 0);
  runtime.dispose();
});

test('a large analysis preserves vowel calibration and retires after the last live owner', async (t) => {
  const { runtime, workers } = setup();
  const first = await runtime.reserveLive();
  const session = new AbortController();
  let lost = false;
  const port = runtime.openVowelSnapshot(session.signal, () => {
    lost = true;
  });
  t.after(() => {
    session.abort();
    port.close();
    workers[0].messages[0].port.close();
    runtime.dispose();
  });
  first.release(true);
  const saved = runtime.analyze(task('long'));
  await flush();
  workers[0].event({ type: 'result', result: report, artifacts: [], heapBytes: 512 * 2 ** 20 });
  assert.deepEqual(await saved, report);
  assert.equal(lost, false);
  const next = await runtime.reserveLive();
  assert.equal(next.worker, first.worker);
  session.abort();
  assert.equal(workers[0].terminated, false);
  next.release(true);
  assert.equal(workers[0].terminated, true);
  assert.equal(lost, false);
});

test('crashed workers fail active jobs and queued work restarts lazily', async () => {
  const { runtime, workers } = setup();
  const a = runtime.analyze(task('one'));
  const rejected = assert.rejects(a, /crashed/);
  const b = runtime.analyze(task('two'));
  await flush();
  workers[0].onerror!({ message: 'worker crashed' } as ErrorEvent);
  await rejected;
  await flush();
  assert.equal(workers[0].terminated, true);
  workers[1].event({ type: 'result', result: report, artifacts: [], heapBytes });
  await b;
  workers[1].onerror!({ message: 'idle crash' } as ErrorEvent);
  const c = runtime.analyze(task('three'));
  await flush();
  assert.equal(workers.length, 3);
  workers[2].event({ type: 'result', result: report, artifacts: [], heapBytes });
  await c;
  runtime.dispose();
});

test('live reservation waits for active analysis and holds queued batch until released', async () => {
  const { runtime, workers } = setup();
  const a = runtime.analyze(task('one'));
  const lease = runtime.reserveLive();
  const b = runtime.analyze(task('two'));
  await flush();
  workers[0].event({ type: 'result', result: report, artifacts: [], heapBytes });
  await a;
  const live = await lease;
  assert.equal(workers[0].messages.length, 1);
  live.release();
  live.release();
  await flush();
  assert.equal(workers.length, 2);
  workers[1].event({ type: 'result', result: report, artifacts: [], heapBytes });
  await b;
  runtime.dispose();
});

test('a worker silent for ten minutes fails its analysis, and queued work and live capture go on', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const { runtime, workers } = setup();
  const hung = runtime.analyze(task('one'));
  const failures: unknown[] = [];
  hung.catch((error) => {
    failures.push(error);
  });
  const queued = runtime.analyze(task('two'));
  const lease = runtime.reserveLive();
  await flush();
  t.mock.timers.tick(599_999);
  workers[0].event({
    type: 'progress',
    progress: {
      phase: 'analyzing',
      fraction: 0.25,
      message: 'Extracting pitch, formants, HNR...',
      filename: 'voice.wav',
    },
  });
  t.mock.timers.tick(599_999);
  await flush();
  assert.equal(failures.length, 0, 'each worker event restarts the limit');
  t.mock.timers.tick(1);
  await flush();
  const [failure] = failures;
  assert.equal(failure instanceof ApplicationError ? failure.code : failure, 'WORKER_TIMEOUT');
  assert.equal(workers[0].terminated, true);
  const live = await lease;
  live.release();
  await flush();
  assert.equal(workers.at(-1)!.messages[0].request.jobId, 'two');
  workers.at(-1)!.event({ type: 'result', result: report, artifacts: [], heapBytes });
  assert.deepEqual(await queued, report);
  runtime.dispose();
});

test('a lease released as reusable keeps its worker for queued work; a crash while idle drops it', async () => {
  const { runtime, workers } = setup();
  const live = await runtime.reserveLive();
  live.worker.onmessage = () => {
    throw new Error('the live handler outlived its lease');
  };
  const a = runtime.analyze(task('one'));
  await flush();
  assert.equal(workers[0].messages.length, 0, 'queued work waits for the lease');
  live.release(true);
  await flush();
  assert.equal(workers.length, 1);
  workers[0].event({ type: 'result', result: report, artifacts: [], heapBytes });
  assert.deepEqual(await a, report);
  const next = await runtime.reserveLive();
  assert.equal(next.worker, workers[0]);
  next.release(true);
  workers[0].onerror!({ message: 'idle crash' } as ErrorEvent);
  assert.equal(workers[0].terminated, true);
  const b = runtime.analyze(task('two'));
  await flush();
  assert.equal(workers.length, 2);
  workers[1].event({ type: 'result', result: report, artifacts: [], heapBytes });
  await b;
  runtime.dispose();
});

test('an analysis that fails to load the runtime package reports the package failure', async () => {
  let failures = 0;
  const workers: FakeWorker[] = [];
  const runtime = new BrowserAnalysisRuntime({
    onPackageFailure: () => {
      failures += 1;
    },
    createWorker: () => {
      const worker = new FakeWorker();
      workers.push(worker);
      return worker;
    },
  });
  const engine = runtime.analyze(task('one'));
  const rejectedEngine = assert.rejects(engine, /Praat failed/);
  await flush();
  workers[0].event({ type: 'error', error: { code: 'ENGINE_ERROR', message: 'Praat failed.' } });
  await rejectedEngine;
  assert.equal(failures, 0);
  const load = runtime.analyze(task('two'));
  const rejectedLoad = assert.rejects(load, /integrity check failed/);
  await flush();
  workers[1].event({
    type: 'error',
    error: { code: 'PACKAGE_FAILURE', message: 'Package integrity check failed: pyodide.asm.wasm' },
  });
  await rejectedLoad;
  assert.equal(failures, 1);
  assert.equal(workers[1].terminated, true);
  runtime.dispose();
});

test('queued cancellation removes input before dispatch and abort signals terminate active work', async () => {
  const { runtime, workers } = setup();
  const controller = new AbortController();
  const a = runtime.analyze(task('one'), undefined, controller.signal);
  const b = runtime.analyze(task('two'));
  const rejectedA = assert.rejects(a, cancelled);
  const rejectedB = assert.rejects(b, cancelled);
  runtime.cancel('two');
  await rejectedB;
  await flush();
  controller.abort();
  await rejectedA;
  assert.equal(workers.length, 1);
  assert.equal(workers[0].messages.length, 1);
  runtime.dispose();
});

test('malformed responses fail the job and clear worker-owned references', async () => {
  const { runtime, workers } = setup();
  const result = runtime.analyze(task('one'));
  const rejected = assert.rejects(result, /Invalid WorkerEvent/);
  await flush();
  workers[0].event({ type: 'result', result: { broken: true }, artifacts: [], heapBytes });
  await rejected;
  assert.equal(workers[0].terminated, true);
  runtime.dispose();
});

test('queued live reservation can be cancelled without interrupting the active batch', async () => {
  const { runtime, workers } = setup();
  const result = runtime.analyze(task('one'));
  const abort = new AbortController();
  const lease = runtime.reserveLive(abort.signal);
  const rejected = assert.rejects(lease, cancelled);
  abort.abort();
  await rejected;
  await flush();
  workers[0].event({ type: 'result', result: report, artifacts: [], heapBytes });
  await result;
  assert.equal(workers[0].terminated, false);
  assert.equal(workers[0].onmessage, null);
  runtime.dispose();
});

test('live reservations made while the worker is leased wait their turn; an aborted one is withdrawn', async () => {
  const { runtime, workers } = setup();
  const first = await runtime.reserveLive();
  const abort = new AbortController();
  const withdrawn = runtime.reserveLive(abort.signal);
  const rejected = assert.rejects(withdrawn, cancelled);
  let granted = false;
  const second = runtime.reserveLive().then((lease) => {
    granted = true;
    return lease;
  });
  abort.abort();
  await rejected;
  await flush();
  assert.equal(granted, false);
  first.release();
  const lease = await second;
  assert.equal(workers.length, 2);
  assert.equal(lease.worker, workers[1]);
  lease.release();
  runtime.dispose();
});

test('speaker inputs cross the validated request boundary and malformed vectors fail before dispatch', async () => {
  const { asPipelineEmbedding, SPEAKER_IDENTITY } = await import(
    '../../web/app/inference/speaker-identity'
  );
  const embedding = asPipelineEmbedding({
    schema_version: 2,
    ...SPEAKER_IDENTITY,
    embedding: [1, ...Array(255).fill(0)],
  });
  const { runtime, workers } = setup();
  const input = {
    ...task('speaker'),
    speakerEmbedding: embedding,
    referenceEmbedding: embedding,
    speakerUnavailableReason: 'model_not_installed',
    modelProvenance: [
      {
        id: SPEAKER_IDENTITY.model_name,
        version: SPEAKER_IDENTITY.model_version,
        sha256: SPEAKER_IDENTITY.artifact_sha256,
      },
    ],
  };
  const result = runtime.analyze(input);
  await flush();
  const sent = workers[0].messages[0].request;
  assert.deepEqual(sent.speakerEmbedding, embedding);
  assert.deepEqual(sent.referenceEmbedding, embedding);
  assert.equal(sent.speakerUnavailableReason, 'model_not_installed');
  workers[0].event({ type: 'result', result: report, artifacts: [], heapBytes });
  await result;
  const malformed = { ...task('malformed'), speakerEmbedding: [[1], embedding[1], embedding[2]] };
  await assert.rejects(
    Reflect.apply(runtime.analyze, runtime, [malformed]),
    (error) => error instanceof ApplicationError && error.code === 'CONTRACT_INVALID'
  );
  assert.equal(workers[0].messages.length, 1);
  runtime.dispose();
});

test('Save retries after background preparation failed', async () => {
  const { runtime, workers } = setup();
  runtime.prepare(task('take'));
  await flush();
  workers[0].onerror!({ message: 'worker crashed' } as ErrorEvent);
  await flush();
  const result = runtime.analyze(task('take'));
  await flush();
  assert.equal(workers.length, 2);
  workers[1].event({ type: 'result', result: report, artifacts: [], heapBytes });
  assert.deepEqual(await result, report);
  runtime.dispose();
});

test('discarding a held take preserves a vowel baseline for the next take and Save', async (t) => {
  const { runtime, workers } = setup();
  const first = await runtime.reserveLive();
  const session = new AbortController();
  let lost = false;
  const port = runtime.openVowelSnapshot(session.signal, () => {
    lost = true;
  });
  t.after(() => {
    session.abort();
    port.close();
    workers[0].messages[0].port.close();
    runtime.dispose();
  });
  first.release(true);
  runtime.prepare(task('discard'));
  runtime.cancel('discard');
  assert.equal(lost, false);
  const second = await runtime.reserveLive();
  second.release(true);
  runtime.prepare(task('save'));
  const saved = runtime.analyze(task('save'));
  await flush();
  workers[0].event({ type: 'result', result: report, artifacts: [], heapBytes });
  assert.deepEqual(await saved, report);
  assert.equal(lost, false);
});

test('Save subscribes to progress and cancels the running preparation', async () => {
  const { runtime, workers } = setup();
  const abort = new AbortController();
  const received: string[] = [];
  runtime.prepare(task('take'));
  await flush();
  const result = runtime.analyze(task('take'), (p) => received.push(p.message), abort.signal);
  workers[0].event({
    type: 'progress',
    progress: {
      phase: 'analyzing',
      message: 'Measuring pitch',
      fraction: 0.25,
      filename: 'take.wav',
    },
  });
  assert.deepEqual(received, ['Measuring pitch']);
  assert.equal(workers[0].messages.length, 1);
  abort.abort();
  await assert.rejects(result, cancelled);
  assert.ok(workers[0].terminated);
  runtime.dispose();
});
