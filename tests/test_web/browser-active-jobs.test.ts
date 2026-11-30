import assert from 'node:assert/strict';
import test from 'node:test';
import { createBrowserApplication } from '../../web/app/application/browser';
import { report, setup, terminal } from './browser-application-fixture';

test('active jobs include queued and running takes, and drop them when done or failed', async () => {
  const { context } = await setup();
  let finish!: () => void;
  let entered!: () => void;
  const started = new Promise<void>((resolve) => {
    entered = resolve;
  });
  const completion = new Promise<void>((resolve) => {
    finish = resolve;
  });
  context.runtime.analyze = async (_task, onProgress) => {
    assert.ok(onProgress);
    onProgress({
      phase: 'analyzing',
      fraction: 0.65,
      message: 'Measuring resonance',
      filename: null,
    });
    entered();
    await completion;
    return report;
  };
  const app = createBrowserApplication(context);
  try {
    await app.finalizeRecording(new File(['source'], 'held.wav'), {}, 'hold');
    const { job_id: running } = await app.finalizeRecording(
      new File(['source'], 'take.wav'),
      {},
      'hold',
      'Free practice'
    );
    await app.submitHeldJob(running);
    await started;
    // Another page reads the running job from the shared store.
    const other = createBrowserApplication(context);
    try {
      assert.equal(
        (await other.listActiveJobs()).items.some((job) => job.id === running),
        true
      );
    } finally {
      other.dispose();
    }
    const { job_id: queued } = await app.finalizeRecording(
      new File(['source'], 'next.wav'),
      {},
      'hold'
    );
    await context.store.submitHeldJob(queued);

    const active = (await app.listActiveJobs()).items;
    assert.equal(active.length, 2);
    assert.deepEqual(
      active.find((job) => job.id === running),
      {
        id: running,
        name: 'Free practice',
        phase: 'analyzing',
        fraction: 0.65,
        session_id: running,
      }
    );
    assert.deepEqual(
      active.find((job) => job.id === queued),
      {
        id: queued,
        name: 'next.wav',
        phase: 'queued',
        fraction: 0,
        session_id: queued,
      }
    );
    const done = terminal(app, running);
    finish();
    assert.equal(await done, 'done');
    await app.cancelJob(queued);
    assert.deepEqual((await app.listActiveJobs()).items, []);
  } finally {
    finish();
    app.dispose();
    context.store.close();
  }
});
