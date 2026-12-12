import assert from 'node:assert/strict';
import test from 'node:test';
import { ApplicationError } from '../../web/app/application/contracts';
import catalog from '../../web/app/application/catalog.json';
import { BrowserAnalysisRuntime } from '../../web/app/worker/scheduler';
import type { AnalysisTask } from '../../web/app/worker/scheduler';
import { bundledWorker, FakeWorker, flush, report, setup, task } from './browser-worker-fixture';

/** WebAssembly memory after an analysis of a 10 s take. */
const heapBytes = 286e6;
const cancelled = (error: unknown) =>
  error instanceof ApplicationError && error.code === 'CANCELLED';

test('serializes analyses and transfers disposable bytes while preserving source input', async () => {
  const { runtime, workers } = setup();
  const first = task('one');
  const a = runtime.analyze(first);
  const b = runtime.analyze(task('two'));
  await flush();
  assert.equal(workers[0].messages.length, 1);
  assert.equal(await first.file.text(), 'source');
  assert.equal(new TextDecoder().decode(workers[0].messages[0].bytes), 'source');
  workers[0].event({ type: 'result', result: report, artifacts: [], heapBytes });
  assert.deepEqual(await a, report);
  await flush();
  assert.equal(workers[0].messages.length, 2);
  workers[0].event({ type: 'result', result: report, artifacts: [], heapBytes });
  await b;
  runtime.dispose();
});

test('the exercises request sends saved reports with the goal context and accepts only an exercises result', async () => {
  const { runtime, workers } = setup();
  const library = catalog.exercises.masculine_reference;
  const { config, preferences } = task('library');
  const context = { config: { ...config, goal_profile: 'masculine_reference' }, preferences };
  const built = runtime.exercises([report as never], context);
  await flush();
  const { request } = workers[0].messages[0];
  assert.equal(request.type, 'exercises');
  assert.deepEqual(request.reports, [report]);
  assert.equal(request.config.goal_profile, 'masculine_reference');
  assert.deepEqual(request.preferences, preferences);
  workers[0].event({ type: 'exercises-result', result: library, heapBytes });
  assert.deepEqual(await built, library);
  const mismatched = runtime.exercises([report as never], context);
  await flush();
  workers[0].event({ type: 'result', result: report, artifacts: [], heapBytes });
  await assert.rejects(mismatched, { code: 'CONTRACT_INVALID' });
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
    manifestUrl: 'https://example.test/runtime/manifest.json',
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

test('incompatible runtime fails before fetching or executing application assets', async () => {
  const { getRuntime } = await import('../../web/app/worker/runtime');
  const originalFetch = globalThis.fetch;
  const calls: string[] = [];
  const asset = (path: string) => ({ path, sha256: 'a'.repeat(64), size_bytes: 1 });
  globalThis.fetch = async (url) => {
    calls.push(String(url));
    return Response.json({
      schema_version: 1,
      runtime_id: 'incompatible',
      versions: {
        pyodide: '0.1',
        python: '3.13.2',
        numpy: '2.2.5',
        parselmouth: '0.4.7',
        praat: '6.1.38',
      },
      pyodide: { index_url: 'pyodide/', files: [asset('pyodide/pyodide.mjs')] },
      parselmouth: asset('parselmouth.whl'),
      application: {
        ...asset('application.zip'),
        source_revision: 'test',
        worker_protocol_version: 1,
      },
      source: asset('source.tar.gz'),
      build_record: asset('build.json'),
    });
  };
  try {
    await assert.rejects(
      getRuntime('https://example.test/manifest.json'),
      (error) => error instanceof ApplicationError && error.code === 'PACKAGE_FAILURE'
    );
    assert.deepEqual(calls, ['https://example.test/manifest.json']);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('a runtime file that fails its integrity check is reported as a package failure', async () => {
  // A distinct URL gives this test a runtime module that has not pinned a runtime yet.
  const url = new URL('../../web/app/worker/runtime.ts?instance=integrity', import.meta.url);
  const { getRuntime }: typeof import('../../web/app/worker/runtime') = await import(url.href);
  const originalFetch = globalThis.fetch;
  const asset = (path: string) => ({ path, sha256: 'a'.repeat(64), size_bytes: 1 });
  const files = [
    'pyodide.mjs',
    'pyodide.asm.js',
    'pyodide.asm.wasm',
    'python_stdlib.zip',
    'pyodide-lock.json',
    'numpy-2.2.5-cp313-cp313-pyodide_2025_0_wasm32.whl',
  ];
  globalThis.fetch = async (url) =>
    String(url).endsWith('/manifest.json')
      ? Response.json({
          schema_version: 1,
          runtime_id: 'damaged',
          versions: {
            pyodide: '0.29.5',
            python: '3.13.2',
            numpy: '2.2.5',
            parselmouth: '0.4.7',
            praat: '6.1.38',
          },
          pyodide: { index_url: 'pyodide/', files: files.map((name) => asset(`pyodide/${name}`)) },
          parselmouth: asset('parselmouth.whl'),
          application: {
            ...asset('application.zip'),
            source_revision: 'test',
            worker_protocol_version: 1,
          },
          source: asset('source.tar.gz'),
          build_record: asset('build.json'),
        })
      : new Response(new Uint8Array([1]));
  try {
    await assert.rejects(
      getRuntime('https://example.test/manifest.json'),
      (error) =>
        error instanceof ApplicationError &&
        error.code === 'PACKAGE_FAILURE' &&
        /integrity check failed/.test(error.message)
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('worker publishes terminal result only after async Python cleanup permits the next job', async () => {
  const { runInNewContext } = await import('node:vm');
  const events: any[] = [];
  const files = new Map<string, Uint8Array>();
  const globals = new Map<string, unknown>();
  const inputs: any[] = [];
  const trackers: unknown[] = [];
  let finishCleanup: (() => void) | undefined;
  const context: Record<string, any> = {
    ArrayBuffer,
    Uint8Array,
    URL,
    crypto,
    TextEncoder,
    TextDecoder,
    testPython: {
      FS: {
        writeFile: (name: string, value: Uint8Array) => files.set(name, value),
        unlink: (name: string) => files.delete(name),
      },
      globals,
      _module: { HEAP8: { length: heapBytes } },
      runPythonAsync: async (code: string) =>
        code.includes('gc.collect')
          ? new Promise<void>((resolve) => {
              finishCleanup = resolve;
            })
          : (trackers.push(globals.get('_pitch_track')),
            inputs.push(JSON.parse(globals.get('_browser_input') as string)),
            JSON.stringify({ report })),
    },
    postMessage: (event: unknown) => events.push(event),
  };
  runInNewContext(await bundledWorker(), context);
  const send = (id: string) => {
    const { file, ...input } = task(id);
    context.onmessage({
      data: {
        request: {
          ...input,
          version: 1,
          type: 'analyze',
          filename: file.name,
          audio: { id, kind: 'audio', byteLength: 6 },
        },
        bytes: new ArrayBuffer(6),
        manifestUrl: 'https://example.test/runtime.json',
      },
    });
  };
  send('first');
  await flush();
  assert.ok(finishCleanup);
  assert.equal(events.filter((event) => event.type === 'result').length, 0);
  assert.equal(files.size, 0);
  assert.equal(globals.size, 0);
  finishCleanup();
  await flush();
  assert.equal(events.filter((event) => event.type === 'result').length, 1);
  send('second');
  await flush();
  finishCleanup!();
  await flush();
  assert.equal(events.filter((event) => event.type === 'error').length, 0);
  assert.equal(events.filter((event) => event.type === 'result').length, 2);
  assert.equal(typeof trackers[0], 'function');
  assert.equal(typeof trackers[1], 'function');
  assert.notEqual(trackers[0], trackers[1]);
  // The pipeline receives the job's hashes and runtime identity with the loaded application package's hash.
  assert.deepEqual(inputs[0].provenance, {
    input_sha256: 'e'.repeat(64),
    stored_sha256: null,
    rerun_of: null,
    runtime: {
      kind: 'browser',
      runtime_id: 'test-runtime',
      runtime_manifest_sha256: 'f'.repeat(64),
      application_sha256: 'a'.repeat(64),
    },
  });
  // Browser reports name the application package that produced them.
  assert.ok(
    events
      .filter((event) => event.type === 'result')
      .every((event) => event.result.runtime_sha256 === 'a'.repeat(64))
  );
  // Each result reports the worker's WebAssembly memory, which the scheduler uses to retire it.
  assert.ok(
    events
      .filter((event) => event.type === 'result')
      .every((event) => event.heapBytes === heapBytes)
  );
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
