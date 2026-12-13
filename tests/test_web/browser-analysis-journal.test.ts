import assert from 'node:assert/strict';
import test from 'node:test';
import { createBrowserApplication } from '../../web/app/application/browser';
import { ApplicationError } from '../../web/app/application/contracts';
import { analysisJournal } from '../../web/app/storage/analysis-journal';
import { request, transaction } from '../../web/app/storage/database';
import { openBrowserStore, type BrowserStore } from '../../web/app/storage/store';
import { setup as application, terminal } from './browser-application-fixture';
import { provenance, session, setup } from './browser-store-fixture';
import { BrowserAnalysisRuntime } from '../../web/app/worker/scheduler';
import { FakeWorker } from './browser-worker-fixture';
import { withSpeaker, withWorkerGlobal } from './speaker-fixture';

const identity = {
  runtimeVersion: '1',
  inputSha256: 'a'.repeat(64),
  settingsDigest: 'b'.repeat(64),
};

async function start(store: BrowserStore, id = 'job', sessionId = id) {
  await store.createJob({ id, status: 'queued' }, new Blob(['audio']), provenance, sessionId);
  const claim = await store.claimJob(id, 'owner', 100);
  assert.ok(claim);
  const journal = analysisJournal(store, id, claim.generation, 'owner', identity);
  return { claim, journal };
}

test('the latest stage survives an interrupted claim, a reopen and a retryable failure', async (t) => {
  const { store, options, advance } = await setup();
  const { journal, claim } = await start(store);
  assert.ok(await journal.save('first', { done: true }));
  assert.ok(await journal.save('next', new Blob(['resume'])));
  assert.equal(await journal.load('first'), undefined);
  assert.equal((await store.all('analysis_journal')).length, 1);
  await claim.release();
  store.close();
  advance(101);
  const reopened = await openBrowserStore(options);
  t.after(() => reopened.close());
  assert.equal((await reopened.getJob('job')).error?.code, 'INTERRUPTED');
  for (const outcome of ['retry', 'complete']) {
    await reopened.submitHeldJob('job');
    const next = await reopened.claimJob('job', 'other');
    assert.ok(next);
    const resumed = analysisJournal(reopened, 'job', next.generation, 'other', identity);
    const checkpoint = await resumed.load('next');
    assert.ok(checkpoint?.payload instanceof Blob);
    assert.equal(await checkpoint.payload.text(), 'resume');
    assert.equal(checkpoint.updatedAt, 1000);
    if (outcome === 'retry')
      assert.ok(
        await reopened.failJob('job', next.generation, 'other', {
          code: 'NETWORK_ERROR',
          message: 'offline',
        })
      );
    else assert.ok(await reopened.completeJob('job', next.generation, 'other', session('job')));
    await next.release();
  }
  assert.deepEqual(await reopened.all('analysis_journal'), []);
});

test('the active claim invalidates mismatched checkpoints and stale owners cannot replace or clear them', async (t) => {
  const { store, advance } = await setup();
  t.after(() => store.close());
  const { claim, journal } = await start(store);
  await claim.release();
  advance(101);
  const newer = await store.claimJob('job', 'new');
  assert.ok(newer);
  t.after(newer.release);
  for (const key of Object.keys(identity)) {
    const next = analysisJournal(store, 'job', newer.generation, 'new', identity);
    const bytes = Uint8Array.of(1, 2);
    assert.ok(await next.save('features', bytes));
    assert.equal(await journal.save('stale', {}), false);
    assert.equal(await journal.load('features'), undefined);
    assert.deepEqual((await next.load('features'))?.payload, bytes);
    assert.equal(
      await store.failJob('job', claim.generation, 'owner', {
        code: 'INVALID_AUDIO',
        message: 'bad',
      }),
      false
    );
    const changed = analysisJournal(store, 'job', newer.generation, 'new', {
      ...identity,
      [key]: 'changed',
    });
    assert.equal(await changed.load('features'), undefined);
    assert.deepEqual(await store.all('analysis_journal'), []);
  }
});

test('cancellation, terminal errors, deletion and startup reclaim checkpoints', async (t) => {
  const { store, options } = await setup();
  for (const action of ['cancel', 'terminal', 'delete', 'orphan']) {
    const { claim, journal } = await start(store, action, action + '-session');
    assert.ok(await journal.save('stage', { position: 42 }));
    if (action === 'cancel') await store.cancelJob(action);
    if (action === 'terminal')
      await store.failJob(action, claim.generation, 'owner', {
        code: 'INVALID_AUDIO',
        message: 'bad',
      });
    if (action === 'delete') await store.deleteSession(action + '-session');
    if (action === 'orphan') {
      await transaction(store.database, ['jobs'], 'readwrite', async (tx) =>
        request(tx.objectStore('jobs').delete(action))
      );
      assert.equal((await store.all('analysis_journal')).length, 1);
    } else assert.deepEqual(await store.all('analysis_journal'), []);
    assert.equal(await journal.save('late', {}), false);
    await claim.release();
  }
  store.close();
  const reopened = await openBrowserStore(options);
  t.after(() => reopened.close());
  assert.deepEqual(await reopened.all('analysis_journal'), []);
});

test('the journal refuses oversized checkpoints and evicts the oldest job at capacity', async (t) => {
  const { store, advance } = await setup();
  t.after(() => store.close());
  for (let i = 0; i < 33; i++) {
    const { claim, journal } = await start(store, String(i));
    if (!i)
      assert.equal(
        await journal.save('large', new Blob([new Uint8Array(8 * 1024 ** 2 + 1)])),
        false
      );
    assert.ok(await journal.save('features', { count: i }));
    await claim.release();
    advance(1);
  }
  assert.equal((await store.all('analysis_journal')).length, 32);
  assert.equal(await store.read('analysis_journal', '0'), undefined);
  assert.ok(await store.read('analysis_journal', '32'));
});

test('retry after a worker failure reuses the speaker stage and saves the vector', () =>
  withWorkerGlobal(async () => {
    const { context } = await application();
    const speaker = withSpeaker(context);
    const analyze = context.runtime.analyze;
    context.runtime.analyze = async () => {
      throw new ApplicationError('WORKER_TIMEOUT', 'timeout');
    };
    const app = createBrowserApplication(context);
    try {
      const { job_id: id } = await app.startAnalysis(new File(['source'], 'voice.wav'), {});
      assert.equal(await terminal(app, id), 'error');
      assert.equal(speaker.reservations(), 1);
      assert.ok(await context.store.read('analysis_journal', id));
      context.runtime.analyze = analyze;
      await app.submitHeldJob(id);
      assert.equal(await terminal(app, id), 'done');
      assert.equal(speaker.reservations(), 1);
      assert.deepEqual(speaker.analyzed, [id]);
      assert.ok(await context.store.getSetting('speaker-embeddings'));
      assert.deepEqual(await context.store.all('analysis_journal'), []);
    } finally {
      app.dispose();
      speaker.dispose();
      context.store.close();
    }
  }));

for (const interruption of ['dispose', 'failed renewal']) {
  test(`a scheduler abort on ${interruption} keeps the completed stage`, async (t) => {
    t.mock.timers.enable({ apis: ['setInterval'] });
    const { context } = await application();
    const { store } = context;
    context.beforeAnalysis = async (task, _signal, journal) => {
      assert.ok(await journal?.save('features', { complete: true }));
      return task;
    };
    context.identity.version = 'a'.repeat(64);
    const worker = new FakeWorker();
    const started = new Promise<void>((resolve) => {
      worker.postMessage = () => resolve();
    });
    context.runtime = new BrowserAnalysisRuntime({
      createWorker: () => worker,
    });
    const app = createBrowserApplication(context);
    t.after(() => {
      app.dispose();
      store.close();
    });
    const { job_id: id } = await app.startAnalysis(new File(['source'], 'voice.wav'), {});
    await started;
    const checkpoint = await store.read('analysis_journal', id);
    assert.ok(checkpoint);
    const failed = new Promise<void>((resolve) => {
      store.subscribe((change) => {
        if (change.kind === 'jobs' && change.id === id) resolve();
      });
    });
    if (interruption === 'dispose') app.dispose();
    else {
      t.mock.method(store, 'renewClaim', async () => {
        throw new Error('Unable to renew lease');
      });
      t.mock.timers.tick(20_000);
    }
    await failed;
    assert.ok(worker.terminated);
    assert.equal((await store.getJob(id)).error?.code, 'INTERRUPTED');
    assert.deepEqual(await store.read('analysis_journal', id), checkpoint);
  });
}

import { savedAnalysis } from '../../web/app/worker/saved-analysis';
import { instantiate, request as savedRequest, speech } from './browser-saved-fixture';

test('a reopened job skips pitch and formants and produces the uninterrupted report', async (t) => {
  const { store, options, advance } = await setup();
  const { claim, journal } = await start(store);
  const pcm = { samples: await speech(), sampleRate: 16000 };
  const req = savedRequest('job');
  await assert.rejects(
    savedAnalysis(
      req,
      pcm,
      instantiate,
      () => {},
      undefined,
      async (blob) => {
        assert.ok(await journal.save('stage1', blob));
        throw new Error('interrupted');
      }
    ),
    /interrupted/
  );
  await claim.release();
  store.close();
  advance(101);
  const reopened = await openBrowserStore(options);
  t.after(() => reopened.close());
  await reopened.submitHeldJob('job');
  const next = await reopened.claimJob('job', 'other');
  assert.ok(next);
  const checkpoint = await analysisJournal(
    reopened,
    'job',
    next.generation,
    'other',
    identity
  ).load('stage1');
  assert.ok(checkpoint?.payload instanceof Blob);
  const resume = await savedAnalysis(
    req,
    pcm,
    async () => {
      const core = await instantiate();
      core.pitchTrack = core.burgFormants = () => assert.fail('repeated stage one');
      return core;
    },
    () => {},
    checkpoint.payload
  );
  const fresh = await savedAnalysis(req, pcm, instantiate, () => {});
  resume.report.analysis.timestamp = fresh.report.analysis.timestamp;
  const recovered = { ...session('job'), result: resume.report };
  assert.ok(await reopened.completeJob('job', next.generation, 'other', recovered));
  const stored = await reopened.getSession('job');
  assert.deepEqual(
    JSON.parse(JSON.stringify(stored.result)),
    JSON.parse(JSON.stringify(fresh.report))
  );
  await next.release();
  assert.deepEqual(await reopened.all('analysis_journal'), []);
});
