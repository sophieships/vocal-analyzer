import assert from 'node:assert/strict';
import test from 'node:test';
import { ApplicationError } from '../../web/app/application/contracts';
import { BrowserAnalysisRuntime } from '../../web/app/worker/scheduler';
import type { AnalysisTask, WorkerPort } from '../../web/app/worker/scheduler';

class FakeWorker implements WorkerPort {
  onmessage: WorkerPort['onmessage'] = null;
  onerror: WorkerPort['onerror'] = null;
  onmessageerror: WorkerPort['onmessageerror'] = null;
  terminated = false;
  messages: any[] = [];
  postMessage(message: unknown, transfer?: Transferable[]) {
    this.messages.push(structuredClone(message, { transfer }));
  }
  terminate() { this.terminated = true; }
  event(event: Record<string, unknown>) {
    const { request } = this.messages.at(-1);
    this.onmessage?.({ data: { version: 1, jobId: request.jobId, requestId: request.requestId, generation: request.generation, ...event } } as MessageEvent);
  }
}
const flush = () => new Promise<void>(resolve => setImmediate(resolve));
const report = {
  analysis: {
    audio_info: { duration_seconds: 1, sample_rate: 16000, num_channels: 1, file_path: 'voice.wav' },
    pitch: { mean: 200, median: 200, min: 180, max: 220, std_dev: 10, range: 40, percentage_voiced: 1 },
    formants: {}, harmonicity: { mean_hnr_db: null },
  },
};
function task(jobId: string): AnalysisTask {
  return {
    jobId, requestId: `request-${jobId}`, generation: 1,
    file: new File(['source'], 'voice.wav', { type: 'audio/wav' }), settings: {},
    preferences: { schema_version: 2 },
    config: { analysis_settings: {}, capabilities: {}, goal_profile: 'feminine_reference', show_classification: true,
      supported_models: ['tiny'], supported_backends: ['auto'], whisper_model: 'tiny', whisper_backend: 'auto' },
  };
}
function setup() {
  const workers: FakeWorker[] = [];
  const runtime = new BrowserAnalysisRuntime({ manifestUrl: 'https://example.test/runtime/manifest.json', createWorker: () => {
    const worker = new FakeWorker(); workers.push(worker); return worker;
  } });
  return { runtime, workers };
}
const cancelled = (error: unknown) => error instanceof ApplicationError && error.code === 'CANCELLED';

test('serializes analyses and transfers disposable bytes while preserving source input', async () => {
  const { runtime, workers } = setup();
  const first = task('one');
  const a = runtime.analyze(first);
  const b = runtime.analyze(task('two'));
  await flush();
  assert.equal(workers[0].messages.length, 1);
  assert.equal(await first.file.text(), 'source');
  assert.equal(new TextDecoder().decode(workers[0].messages[0].bytes), 'source');
  workers[0].event({ type: 'result', result: report, artifacts: [] });
  assert.deepEqual(await a, report);
  await flush();
  assert.equal(workers[0].messages.length, 2);
  workers[0].event({ type: 'result', result: report, artifacts: [] });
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
  staleHandler({ data: { ...staleRequest, type: 'result', result: report, artifacts: [] } } as MessageEvent);
  workers[1].event({ type: 'result', result: report, artifacts: [] });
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
  workers[1].event({ type: 'result', result: report, artifacts: [] });
  await b;
  runtime.dispose();
});

test('live reservation waits for active analysis and holds queued batch until released', async () => {
  const { runtime, workers } = setup();
  const a = runtime.analyze(task('one'));
  const lease = runtime.reserveLive();
  const b = runtime.analyze(task('two'));
  await flush();
  workers[0].event({ type: 'result', result: report, artifacts: [] });
  await a;
  const live = await lease;
  assert.equal(workers[0].messages.length, 1);
  live.release();
  live.release();
  await flush();
  assert.equal(workers.length, 2);
  workers[1].event({ type: 'result', result: report, artifacts: [] });
  await b;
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
