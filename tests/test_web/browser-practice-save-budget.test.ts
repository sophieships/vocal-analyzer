import assert from 'node:assert/strict';
import test from 'node:test';
import { createBrowserApplication } from '../../web/app/application/browser';
import { recording } from './browser-live-fixture';
import { reportTransport } from '../../web/app/worker/report-transport';
import { savedAnalysis } from '../../web/app/worker/saved-analysis';
import { BrowserAnalysisRuntime } from '../../web/app/worker/scheduler';
import { setup, terminal } from './browser-application-fixture';
import { instantiate, speech } from './browser-saved-fixture';
import { FakeWorker } from './browser-worker-fixture';

test('Practice Save commits a prepared five-second speech report within 200 ms', async (t) => {
  const { context } = await setup();
  context.identity.version = 'a'.repeat(64);
  const worker = new FakeWorker();
  context.runtime = new BrowserAnalysisRuntime({ createWorker: () => worker });
  const app = createBrowserApplication(context);
  t.after(() => {
    app.dispose();
    context.store.close();
  });
  const samples = await speech();
  const times: number[] = [];
  const prep: number[] = [];
  const total: number[] = [];
  for (let i = 0; i < 7; i++) {
    // Capture makes the durable WAV and retains its exact samples even when
    // preview cannot keep up. Stop starts preparation while the user rates.
    const { capture, saves } = await recording();
    for (let j = 0; j < samples.length; j += 1600)
      capture.sendAudio(samples.slice(j, j + 1600).buffer);
    const stop = performance.now();
    capture.stop();
    const { file } = saves[0];
    const { job_id } = await app.finalizeRecording(file, {}, 'hold');
    const { request, audio } = worker.messages[i];
    assert.ok(audio.samples instanceof Float32Array);
    const encoded = new Int16Array(await file.arrayBuffer(), 44);
    assert.deepEqual(
      audio.samples,
      Float32Array.from(encoded, (x) => x / 32768)
    );
    const { report, heapBytes } = await savedAnalysis(request, audio, instantiate, () => {});
    worker.event({ type: 'result', ...reportTransport(job_id, report), heapBytes });
    prep.push(performance.now() - stop);
    const save = performance.now();
    await app.submitHeldJob(job_id);
    assert.equal(await terminal(app, job_id), 'done');
    const session = await context.store.getSession(job_id);
    assert.equal(session.result?.timeline?.duration, 5);
    times.push(performance.now() - save);
    total.push(performance.now() - stop);
    assert.equal(worker.messages.length, i + 1);
  }
  const stats = (values: number[]) => {
    values.sort((a, b) => a - b);
    return { median: values[3], p95: values[6] };
  };
  console.log({ preparationMs: stats(prep), saveMs: stats(times), stopToStoredMs: stats(total) });
  assert.ok(stats(times).p95 < 200);
});
