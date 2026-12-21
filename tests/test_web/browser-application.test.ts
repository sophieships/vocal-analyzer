import assert from 'node:assert/strict';
import test from 'node:test';
import { report, setup, terminal } from './browser-application-fixture';
import { createBrowserApplication, type BrowserContext } from '../../web/app/application/browser';
import { ApplicationError, validate } from '../../web/app/application/contracts';
import { openBrowserStore } from '../../web/app/storage/store';
import { request, transaction } from '../../web/app/storage/database';

test('unavailable browser adapter operations reject with the capability and its name', async (t) => {
  const { context } = await setup();
  const app = createBrowserApplication(context);
  t.after(() => {
    app.dispose();
    context.store.close();
  });
  await assert.rejects(app.updateConfig({ whisper_model: 'small' }), {
    code: 'CAPABILITY_UNAVAILABLE',
    message: 'Native transcription settings is unavailable in this browser.',
  });
  await assert.rejects(app.createReference('alto', new File([], 'voice.wav')), {
    code: 'CAPABILITY_UNAVAILABLE',
    message: 'Speaker enrollment is unavailable in this browser.',
  });
  await assert.rejects(app.deleteReference('alto'), {
    code: 'CAPABILITY_UNAVAILABLE',
    message: 'Speaker enrollment is unavailable in this browser.',
  });
  await assert.rejects(app.similarityTrajectory(), {
    code: 'CAPABILITY_UNAVAILABLE',
    message: 'Speaker similarity is unavailable in this browser.',
  });
  await Promise.all([
    assert.rejects(app.getBenchmarkHistory(), {
      code: 'CAPABILITY_UNAVAILABLE',
      message: 'Native benchmark history is unavailable in this browser.',
    }),
    assert.rejects(app.getBenchmarkRun('run'), {
      code: 'CAPABILITY_UNAVAILABLE',
      message: 'Native benchmark history is unavailable in this browser.',
    }),
    assert.rejects(app.getBenchmarkResults('run'), {
      code: 'CAPABILITY_UNAVAILABLE',
      message: 'Native benchmark results is unavailable in this browser.',
    }),
    assert.rejects(app.getBenchmarkPerformance(), {
      code: 'CAPABILITY_UNAVAILABLE',
      message: 'Native benchmark performance is unavailable in this browser.',
    }),
    assert.rejects(app.getBenchmarkTolerances(), {
      code: 'CAPABILITY_UNAVAILABLE',
      message: 'Native benchmark tolerances is unavailable in this browser.',
    }),
    assert.rejects(app.compareBenchmarks('pitch', ['a', 'b']), {
      code: 'CAPABILITY_UNAVAILABLE',
      message: 'Native benchmark comparison is unavailable in this browser.',
    }),
  ]);
});

test('upload saves original audio and report, reload plays, rerun replaces the original, and delete persists', async () => {
  const { context, options } = await setup();
  const app = createBrowserApplication(context);
  const accepted = await app.startAnalysis(
    new File(['source'], 'voice.wav', { type: 'audio/wav' }),
    {}
  );
  assert.equal(await terminal(app, accepted.job_id), 'done');
  assert.equal((await app.listSessions()).items.length, 1);
  app.dispose();
  context.store.close();
  const store = await openBrowserStore(options);
  const reopened = createBrowserApplication({ ...context, store });
  const original = await reopened.getSession(accepted.job_id);
  assert.deepEqual(original.result?.analysis, report.analysis);
  const audio = await reopened.sessionAudio(accepted.job_id);
  assert.equal(await (await fetch(audio.url)).text(), 'source');
  audio.release();
  audio.release();
  await assert.rejects(fetch(audio.url));
  const rerun = await reopened.rerunSession(accepted.job_id, { adaptive_pitch: false });
  assert.notEqual(rerun.job_id, accepted.job_id);
  assert.equal(await terminal(reopened, rerun.job_id), 'done');
  assert.deepEqual(
    (await reopened.listSessions()).items.map((item) => item.id),
    [rerun.job_id]
  );
  await assert.rejects(reopened.getSession(accepted.job_id), { code: 'NOT_FOUND' });
  await reopened.deleteSession(rerun.job_id);
  assert.equal((await reopened.listSessions()).items.length, 0);
  reopened.dispose();
  store.close();
});

test('failed and cancelled analyses retain source audio and retry the same recording identity', async () => {
  const { context } = await setup();
  let fail = true;
  context.runtime.analyze = async () => {
    if (fail) throw new ApplicationError('PACKAGE_FAILURE', 'Runtime unavailable');
    return report;
  };
  const app = createBrowserApplication(context);
  const { job_id: id } = await app.startAnalysis(new File(['source'], 'voice.wav'), {});
  assert.equal(await terminal(app, id), 'error');
  assert.equal((await app.getJob(id)).error?.code, 'PACKAGE_FAILURE');
  assert.equal(await (await context.store.jobAudio(id)).text(), 'source');
  fail = false;
  await app.submitHeldJob(id);
  assert.equal(await terminal(app, id), 'done');
  context.runtime.analyze = (_task, _progress, signal) =>
    new Promise((_resolve, reject) =>
      signal!.addEventListener(
        'abort',
        () => reject(new ApplicationError('CANCELLED', 'Cancelled')),
        { once: true }
      )
    );
  const next = await app.startAnalysis(new File(['source'], 'cancel.wav'), {});
  await app.cancelJob(next.job_id);
  assert.equal((await app.getJob(next.job_id)).error?.code, 'CANCELLED');
  assert.equal(await (await context.store.jobAudio(next.job_id)).text(), 'source');
  app.dispose();
  context.store.close();
});

test('submitting a recording that was already submitted is refused with its status, as the server refuses it', async () => {
  const { context } = await setup();
  const app = createBrowserApplication(context);
  const { job_id: done } = await app.finalizeRecording(
    new File(['source'], 'done.wav'),
    {},
    'hold'
  );
  await app.submitHeldJob(done);
  assert.equal(await terminal(app, done), 'done');
  await assert.rejects(app.submitHeldJob(done), {
    code: 'JOB_STATE',
    status: 409,
    details: { status: 'done' },
  });
  const { job_id: queued } = await app.finalizeRecording(
    new File(['source'], 'queued.wav'),
    {},
    'hold'
  );
  // Another tab queued it and has not started it yet.
  await context.store.submitHeldJob(queued);
  await assert.rejects(app.submitHeldJob(queued), {
    code: 'JOB_STATE',
    status: 409,
    details: { status: 'queued' },
  });
  await assert.rejects(context.store.submitHeldJob(queued), {
    code: 'JOB_STATE',
    status: 409,
    details: { status: 'queued' },
  });
  await assert.rejects(app.submitHeldJob('missing'), { code: 'NOT_FOUND', status: 404 });
  app.dispose();
  context.store.close();
});

test('saving a recording asks for persistent storage, and a refused request keeps the recording', async () => {
  const { context } = await setup();
  let savedWhenRequested!: (ids: string[]) => void;
  const requested = new Promise<string[]>((resolve) => {
    savedWhenRequested = resolve;
  });
  context.requestPersistence = async () => {
    savedWhenRequested((await context.store.listJobs()).map((job) => job.id));
    throw new DOMException('Not allowed', 'NotAllowedError');
  };
  const app = createBrowserApplication(context);
  const held = await app.finalizeRecording(new File(['source'], 'take.wav'), {}, 'hold');
  assert.deepEqual(await requested, [held.job_id]);
  assert.equal((await app.getJob(held.job_id)).status, 'held');
  assert.equal(await (await context.store.jobAudio(held.job_id)).text(), 'source');
  app.dispose();
  context.store.close();
});

test('an analysis whose lease lapsed without a takeover saves its result', async () => {
  const { context, advance } = await setup();
  context.runtime.analyze = async () => {
    advance(10 * 60_000);
    return report;
  };
  const app = createBrowserApplication(context);
  const { job_id: id } = await app.startAnalysis(new File(['source'], 'voice.wav'), {});
  assert.equal(await terminal(app, id), 'done');
  assert.equal((await app.getJob(id)).status, 'done');
  assert.equal((await app.listSessions()).items.length, 1);
  app.dispose();
  context.store.close();
});

test('without Web Locks, an analysis taken over by another tab reports the stored outcome instead of an expired claim', async () => {
  const { context, options, advance } = await setup(null);
  const other = await openBrowserStore(options);
  let finish!: () => void;
  const started = new Promise<void>((resolve) => {
    context.runtime.analyze = () => {
      resolve();
      return new Promise((done) => {
        finish = () => done(report);
      });
    };
  });
  const app = createBrowserApplication(context);
  const { job_id: id } = await app.startAnalysis(new File(['source'], 'voice.wav'), {});
  const outcome = terminal(app, id);
  await started;
  advance(10 * 60_000);
  const takeover = await other.claimJob(id, 'other-tab');
  assert.ok(takeover);
  const session = {
    id,
    filename: 'voice.wav',
    label: null,
    timestamp: '2026-09-22T00:00:00Z',
    has_audio: true,
    result: report,
  };
  assert.equal(await other.completeJob(id, takeover.generation, 'other-tab', session), true);
  finish();
  assert.equal(await outcome, 'done');
  assert.equal((await app.listSessions()).items.length, 1);
  app.dispose();
  other.close();
  context.store.close();
});

test('an unreadable recording ends its job in an error state', async () => {
  const { context, files } = await setup();
  const app = createBrowserApplication(context);
  const { job_id: id } = await app.finalizeRecording(new File(['source'], 'lost.wav'), {}, 'hold');
  files.delete((await context.store.getJobRecord(id)).audioId);
  await app.submitHeldJob(id);
  assert.equal(await terminal(app, id), 'error');
  const job = await app.getJob(id);
  assert.equal(job.status, 'error');
  assert.equal(job.error?.code, 'RECORDING_UNREADABLE');
  assert.equal(await context.store.claimJob(id, 'other-tab'), null);
  app.dispose();
  context.store.close();
});

test('a result whose session identity is already taken ends the job in an error state', async () => {
  const { context } = await setup();
  const app = createBrowserApplication(context);
  context.runtime.analyze = async (task) => {
    const { store } = context;
    const record = {
      session: {
        id: task.jobId,
        filename: 'other.wav',
        label: null,
        timestamp: '2026-09-22T00:00:00Z',
        has_audio: true,
        result: report,
      },
      audioId: null,
      audioType: null,
      provenance: (await store.getJobRecord(task.jobId)).provenance,
    };
    await transaction(store.database, ['sessions'], 'readwrite', async (tx) => {
      await request(tx.objectStore('sessions').add(record, task.jobId));
    });
    return report;
  };
  const { job_id: id } = await app.startAnalysis(new File(['source'], 'voice.wav'), {});
  assert.equal(await terminal(app, id), 'error');
  assert.equal((await app.getJob(id)).error?.code, 'SESSION_EXISTS');
  assert.equal(await (await context.store.jobAudio(id)).text(), 'source');
  app.dispose();
  context.store.close();
});

test('the saved session records the models the analysis used', async () => {
  const { context } = await setup();
  const models = [{ id: 'speaker-model', version: 'LM', sha256: 'a'.repeat(64) }];
  context.beforeAnalysis = async (task) => ({ ...task, modelProvenance: models });
  const app = createBrowserApplication(context);
  const { job_id: id } = await app.startAnalysis(new File(['source'], 'voice.wav'), {});
  assert.equal(await terminal(app, id), 'done');
  assert.deepEqual((await context.store.getSessionRecord(id)).models, models);
  app.dispose();
  context.store.close();
});

async function logged(errors: { mock: { callCount(): number } }, count: number) {
  for (let turn = 0; turn < 100 && errors.mock.callCount() < count; turn++)
    await new Promise((resolve) => setTimeout(resolve, 1));
}

test('startup failures are logged and later operations report the storage error', async (t) => {
  const errors = t.mock.method(console, 'error', () => {});
  const unavailable = new ApplicationError(
    'STORAGE_UNAVAILABLE',
    'This browser needs IndexedDB support.'
  );
  const failed = createBrowserApplication(Promise.reject(unavailable));
  await logged(errors, 1);
  assert.equal(errors.mock.calls[0]?.arguments[1], unavailable);
  await assert.rejects(failed.getJob('any'), { code: 'STORAGE_UNAVAILABLE' });
  failed.dispose();

  const { context } = await setup();
  const broken = new ApplicationError('CONTRACT_INVALID', 'A saved job is unreadable.');
  context.store.listJobs = async () => {
    throw broken;
  };
  const app = createBrowserApplication(context);
  await logged(errors, 2);
  assert.equal(errors.mock.calls[1]?.arguments[1], broken);
  app.dispose();
  context.store.close();
});

test('session list headlines carry only the shared headline keys and leave out null values', async () => {
  const { context } = await setup();
  const metric = (key: string, value: number | null) => ({
    key,
    label: key,
    category: 'primary' as const,
    value,
  });
  const scored = {
    ...report,
    metrics: [metric('f0', 210), metric('formant_dispersion', null), metric('hnr', 12)],
  };
  const app = createBrowserApplication({
    ...context,
    runtime: {
      ...context.runtime,
      async analyze() {
        return scored;
      },
    },
  });
  const accepted = await app.startAnalysis(
    new File(['source'], 'voice.wav', { type: 'audio/wav' }),
    {}
  );
  assert.equal(await terminal(app, accepted.job_id), 'done');
  const sessions = validate('SessionList', await app.listSessions());
  assert.deepEqual(sessions.items[0].headlines, { f0: 210 });
  app.dispose();
  context.store.close();
});

test('session list carries the method versions Python resolved for each headline', async () => {
  const { context } = await setup();
  const versions = { f0: '1', formant_dispersion: '2', pitch_expressiveness: '1' };
  const app = createBrowserApplication({
    ...context,
    runtime: {
      ...context.runtime,
      async analyze() {
        return { ...report, method_versions: versions };
      },
    },
  });
  const accepted = await app.startAnalysis(
    new File(['source'], 'voice.wav', { type: 'audio/wav' }),
    {}
  );
  assert.equal(await terminal(app, accepted.job_id), 'done');
  const sessions = validate('SessionList', await app.listSessions());
  assert.deepEqual(sessions.items[0].method_versions, versions);
  app.dispose();
  context.store.close();
});
