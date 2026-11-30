import assert from 'node:assert/strict';
import test from 'node:test';
import { setup, terminal } from './browser-application-fixture';
import { createBrowserApplication } from '../../web/app/application/browser';
import { recomputeFailedSpeakerVectors } from '../../web/app/inference/speaker-analysis';
import { SPEAKER_IDENTITY } from '../../web/app/inference/speaker-identity';
import { withSpeaker, withWorkerGlobal } from './speaker-fixture';

async function until(condition: () => boolean) {
  for (let turn = 0; turn < 1000 && !condition(); turn++)
    await new Promise((resolve) => setImmediate(resolve));
  assert.ok(condition());
}

test('analyses queued together each get a speaker embedding', () =>
  withWorkerGlobal(async () => {
    const { context } = await setup();
    const speaker = withSpeaker(context, true);
    const app = createBrowserApplication(context);
    try {
      const ids = await Promise.all(
        ['one.wav', 'two.wav'].map(
          async (name) => (await app.startAnalysis(new File(['source'], name), {})).job_id
        )
      );
      const outcomes = Promise.all(ids.map((id) => terminal(app, id)));
      // The second analysis asks for the worker while the first speaker inference still holds it.
      await until(() => speaker.held.length === 1 && speaker.reservations() === 2);
      speaker.held[0]();
      await until(() => speaker.held.length === 2);
      speaker.held[1]();
      assert.deepEqual(await outcomes, ['done', 'done']);
      assert.deepEqual(speaker.analyzed.sort(), [...ids].sort());
      for (const id of ids) {
        assert.deepEqual(
          (await context.store.getSessionRecord(id)).models.map((model) => model.id),
          [SPEAKER_IDENTITY.model_name, 'wespeaker-preprocessing']
        );
      }
      const saved =
        await context.store.getSetting<Array<{ session_id: string }>>('speaker-embeddings');
      assert.deepEqual(saved?.map((row) => row.session_id).sort(), [...ids].sort());
    } finally {
      app.dispose();
      speaker.dispose();
      context.store.close();
    }
  }));

test('cancelling an analysis waiting for the speaker model ends it as cancelled', () =>
  withWorkerGlobal(async () => {
    const { context } = await setup();
    const speaker = withSpeaker(context, true);
    const app = createBrowserApplication(context);
    try {
      const first = (await app.startAnalysis(new File(['source'], 'one.wav'), {})).job_id;
      await until(() => speaker.held.length === 1);
      const second = (await app.startAnalysis(new File(['source'], 'two.wav'), {})).job_id;
      await until(() => speaker.reservations() === 2);
      const cancelled = terminal(app, second);
      await app.cancelJob(second);
      assert.equal(await cancelled, 'error');
      assert.equal((await app.getJob(second)).error?.code, 'CANCELLED');
      const done = terminal(app, first);
      speaker.held[0]();
      assert.equal(await done, 'done');
      assert.deepEqual(speaker.analyzed, [first]);
      assert.equal(speaker.held.length, 1);
    } finally {
      app.dispose();
      speaker.dispose();
      context.store.close();
    }
  }));

test('a failure saving the speaker vector completes the job without it and records the failure', (t) =>
  withWorkerGlobal(async () => {
    t.mock.method(console, 'error', () => {});
    const { context } = await setup();
    const speaker = withSpeaker(context, false, {
      error: new Error('Speaker history could not be saved.'),
    });
    const app = createBrowserApplication(context);
    try {
      const { job_id: id } = await app.startAnalysis(new File(['source'], 'voice.wav'), {});
      assert.equal(await terminal(app, id), 'done');
      const job = await app.getJob(id);
      assert.equal(job.error, null);
      assert.deepEqual(job.speaker_vector_error, {
        code: 'speaker_vector_save_failed',
        message: 'The speaker vector could not be saved (Error).',
      });
      assert.deepEqual(
        (await app.listSessions()).items.map((item) => item.id),
        [id]
      );
      assert.equal(await context.store.getSetting('speaker-embeddings'), undefined);
    } finally {
      app.dispose();
      speaker.dispose();
      context.store.close();
    }
  }));

test('the next similarity read recomputes a speaker vector whose save failed and clears the failure', (t) =>
  withWorkerGlobal(async () => {
    t.mock.method(console, 'error', () => {});
    const { context } = await setup();
    const saveFails = { error: new Error('Speaker history could not be saved.') as Error | null };
    const speaker = withSpeaker(context, false, saveFails);
    const app = createBrowserApplication(context);
    try {
      const { job_id: id } = await app.startAnalysis(new File(['source'], 'voice.wav'), {});
      assert.equal(await terminal(app, id), 'done');
      saveFails.error = null;
      await recomputeFailedSpeakerVectors(context.store, speaker.speaker, speaker.history);
      const saved =
        await context.store.getSetting<Array<{ session_id: string; label: string }>>(
          'speaker-embeddings'
        );
      assert.deepEqual(
        saved?.map((row) => [row.session_id, row.label]),
        [[id, 'voice.wav']]
      );
      assert.equal((await app.getJob(id)).speaker_vector_error, null);
    } finally {
      app.dispose();
      speaker.dispose();
      context.store.close();
    }
  }));
