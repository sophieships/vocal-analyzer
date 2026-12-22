import assert from 'node:assert/strict';
import test, { type TestContext } from 'node:test';
import { IDBFactory } from 'fake-indexeddb';
import { ApplicationError } from '../../web/app/application/contracts';
import { openTakeLog } from '../../web/app/storage/takes';
import { createTakeRecovery } from '../../web/app/application/take-recovery';
import { practiceRecord } from '../../web/app/application/take-records';
import { memoryLocks } from './web-locks-fixture';
import { saved as savedSession } from './browser-store-fixture';
import { request, transaction } from '../../web/app/storage/database';
import { context, failOnTakeError, storage } from './take-context-fixture';
import { restoreArchive } from '../../web/app/storage/restore';
import { practiceRecord as storedPracticeRecord } from './practice-record-fixture';

async function interruptedPractice(t: TestContext) {
  const log = await openTakeLog({ indexedDB: new IDBFactory(), locks: null });
  t.after(() => log.close());
  const writer = await log.open(
    context(),
    { sampleRate: 8000, maxSamples: 80000, settings: {}, label: null },
    failOnTakeError
  );
  writer.append(new ArrayBuffer(48000));
  await writer.close();
  return { log, writer };
}

for (const stopped of [false, true])
  test(`reload ${stopped ? 'after Stop' : 'mid-take'} saves the context identity and chain attribution`, async (t) => {
    const factory = new IDBFactory();
    const log = await openTakeLog({ indexedDB: factory, locks: null });
    const writer = await log.open(
      context(),
      { sampleRate: 8000, maxSamples: 80000, settings: {}, label: 'Frozen title' },
      failOnTakeError
    );
    writer.append(new ArrayBuffer(48000));
    if (stopped)
      await log.update(writer.id, {
        jobId: 'held-before-reload',
        practice: { phrase_text: 'Three syllables', scored_seconds: 2 },
      });
    await writer.close();
    log.close();
    const reopened = await openTakeLog({ indexedDB: factory, locks: null });
    t.after(() => reopened.close());
    const { store, app } = await storage(t, factory);
    const file = new File([new ArrayBuffer(48044)], 'take.wav', { type: 'audio/wav' });
    const provenance = {
      settings: {},
      config: {},
      profile: {},
      runtime: { id: 'test', version: '1' },
      models: [],
    };
    if (stopped) {
      t.mock.method(reopened, 'read', async () => {
        throw new Error('The redundant PCM copy is unavailable.');
      });
      await store.createJob(
        {
          id: 'held-before-reload',
          status: 'held',
          input: { record_id: '0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c' },
        },
        file,
        provenance
      );
    }
    const recovery = createTakeRecovery(
      reopened,
      async () => {
        await store.createJob(
          {
            id: 'recovered-analysis',
            status: 'held',
            input: { record_id: '0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c' },
          },
          file,
          provenance
        );
        return { job_id: 'recovered-analysis' };
      },
      {
        ...app,
        async submitHeldJob(id) {
          await store.submitHeldJob(id);
          return { job_id: id };
        },
      }
    );
    await recovery.save('0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c');
    const records = await store.listPracticeRecords();
    assert.equal(records.length, 1);
    assert.equal(records[0].id, '0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c');
    assert.equal(records[0].duration_seconds, 3);
    assert.equal(records[0].chain_vowel, 'oo');
    assert.equal(records[0].chain_index, 2);
    assert.equal(records[0].chain_step, 4);
    assert.equal(records[0].context!.feedback.intervals[0].end_s, 2);
    assert.equal(records[0].median_pitch_hz, null);
    assert.equal(records[0].scored_seconds, stopped ? 2 : null);
    assert.equal(records[0].phrase_text, stopped ? 'Three syllables' : null);
    assert.equal((await store.listJobs()).length, 1);
    assert.equal((await recovery.list()).length, 0);
  });

test('lost save response retries the persisted linked job once; 422 keeps context and audio', async (t) => {
  const { store, app } = await storage(t);
  const { log, writer } = await interruptedPractice(t);
  let finalized = 0,
    mode = 'refused';
  const recovery = createTakeRecovery(
    log,
    async () => {
      finalized++;
      await store.createJob(
        {
          id: 'linked-analysis',
          status: 'held',
          input: { record_id: writer.id },
        },
        new Blob(['audio']),
        { settings: {}, config: {}, profile: {}, runtime: { id: 'test', version: '1' }, models: [] }
      );
      return { job_id: 'linked-analysis' };
    },
    {
      hasAnalysis: app.hasAnalysis,
      listPracticeRecords: app.listPracticeRecords,
      deleteSession: app.deleteSession,
      async submitHeldJob(id) {
        await store.submitHeldJob(id);
        return { job_id: id };
      },
      async createPracticeRecord(value) {
        if (mode === 'refused') throw new ApplicationError('CONTRACT_INVALID', 'refused', 422);
        const saved = await app.createPracticeRecord(value);
        if (mode === 'lost') throw new ApplicationError('NETWORK_ERROR', 'response lost');
        return saved;
      },
    }
  );
  await assert.rejects(recovery.save(writer.id), { status: 422 });
  assert.equal((await log.read(writer.id)).chunks[0].byteLength, 48000);
  mode = 'lost';
  await assert.rejects(recovery.save(writer.id), {
    code: 'NETWORK_ERROR',
  });
  assert.equal((await recovery.list()).length, 1);
  mode = 'saved';
  await recovery.save(writer.id);
  assert.equal(finalized, 1);
  assert.equal((await store.listPracticeRecords()).length, 1);
  assert.equal((await store.listPracticeRecords())[0].session_id, 'linked-analysis');
  assert.equal((await store.listJobs()).length, 1);
  assert.equal((await recovery.list()).length, 0);
  assert.equal(practiceRecord(context(), 3).median_offset, null);
});

test('expired analysis reuploads with identity and label; failed upload keeps audio for retry', async (t) => {
  const log = await openTakeLog({ indexedDB: new IDBFactory(), locks: null });
  t.after(() => log.close());
  const writer = await log.open(
    context(),
    { sampleRate: 8000, maxSamples: 80000, settings: {}, label: 'Held label' },
    failOnTakeError
  );
  writer.append(new ArrayBuffer(48000));
  await writer.close();
  await log.update(writer.id, { jobId: 'expired' });
  const calls: unknown[] = [],
    submitted: string[] = [];
  let fail = true,
    analysis = 'expired';
  const recovery = createTakeRecovery(
    log,
    async (file, _settings, mode, label, recordId) => {
      assert.equal(file.size, 48044);
      calls.push([mode, label, recordId]);
      if (fail) throw new Error('upload offline');
      analysis = 'replacement';
      return { job_id: 'replacement' };
    },
    {
      async hasAnalysis() {
        return true;
      },
      async submitHeldJob(id) {
        submitted.push(id);
        if (id === 'expired') throw new ApplicationError('NOT_FOUND', 'expired', 404);
        return { job_id: id };
      },
      async listPracticeRecords() {
        return { items: [], deleted_ids: [] };
      },
      async createPracticeRecord(body) {
        return { ...storedPracticeRecord(body.record_id), ...body, session_id: analysis };
      },
      async deleteSession() {},
    }
  );
  await assert.rejects(recovery.save(writer.id), /upload offline/);
  assert.equal((await log.read(writer.id)).chunks[0].byteLength, 48000);
  fail = false;
  await recovery.save(writer.id);
  assert.deepEqual(calls, [
    ['hold', 'Held label', '0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c'],
    ['hold', 'Held label', '0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c'],
  ]);
  assert.deepEqual(submitted, ['expired', 'expired', 'replacement']);
  assert.equal((await log.list()).length, 0);
});

test('recap owns the take until release; discard deletes linked audio before removing log and retries failure', async (t) => {
  const log = await openTakeLog({ indexedDB: new IDBFactory(), locks: memoryLocks() });
  t.after(() => log.close());
  const writer = await log.open(
    context(),
    { sampleRate: 8000, maxSamples: 80000, settings: {}, label: null },
    failOnTakeError
  );
  writer.append(new ArrayBuffer(48000));
  await writer.flush();
  await writer.update({ jobId: 'held' });
  const { store, app, blobs } = await storage(t);
  await store.createJob({ id: 'held', status: 'held' }, new Blob(['audio']), {
    settings: {},
    config: {},
    profile: {},
    runtime: { id: 'test', version: '1' },
    models: [],
  });
  let fail = true;
  const deletes: string[] = [];
  const recovery = createTakeRecovery(
    log,
    async () => {
      throw new Error('unused');
    },
    {
      async hasAnalysis() {
        throw new Error('unused');
      },
      async submitHeldJob() {
        throw new Error('unused');
      },
      async createPracticeRecord() {
        throw new Error('unused');
      },
      async listPracticeRecords() {
        return { items: [], deleted_ids: [] };
      },
      async deleteSession(id) {
        deletes.push(id);
        if (fail) throw new Error('delete offline');
        await app.deleteSession(id);
      },
    }
  );
  assert.equal((await recovery.list()).length, 0);
  await assert.rejects(recovery.save(writer.id), { code: 'TAKE_BUSY' });
  await assert.rejects(recovery.discard(writer.id), { code: 'TAKE_BUSY' });
  await assert.rejects(log.remove(writer.id), { code: 'TAKE_BUSY' });
  await writer.close();
  await assert.rejects(recovery.discard(writer.id), /delete offline/);
  assert.equal((await log.read(writer.id)).chunks[0].byteLength, 48000);
  fail = false;
  await recovery.discard(writer.id);
  assert.deepEqual(deletes, ['held', 'held']);
  await assert.rejects(store.getJob('held'), { code: 'NOT_FOUND' });
  assert.equal(blobs.size, 0);
  assert.equal((await log.list()).length, 0);
});

test('recovery gives a saved record whose analysis was deleted a new analysis', async (t) => {
  const { store, app } = await storage(t);
  const { log, writer } = await interruptedPractice(t);
  await log.update(writer.id, { practice: { self_rating: 4 } });
  await app.createPracticeRecord(practiceRecord(context(), 3, { self_rating: 4 }));
  const recovery = createTakeRecovery(
    log,
    async () => {
      await store.createJob(
        {
          id: 'replacement',
          status: 'held',
          input: { record_id: '0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c' },
        },
        new Blob(['audio']),
        { settings: {}, config: {}, profile: {}, runtime: { id: 'test', version: '1' }, models: [] }
      );
      return { job_id: 'replacement' };
    },
    {
      ...app,
      async submitHeldJob(id) {
        await store.submitHeldJob(id);
        return { job_id: id };
      },
    }
  );
  await recovery.save(writer.id);
  assert.equal((await store.getJob('replacement')).status, 'queued');
  const rows = await store.listPracticeRecords();
  assert.equal(rows.length, 1);
  assert.equal(rows[0].session_id, 'replacement');
  assert.equal(rows[0].self_rating, 4);
  assert.equal((await log.list()).length, 0);
});

test('owned discard uses the recap job and accepts an already deleted job', async (t) => {
  const log = await openTakeLog({ indexedDB: new IDBFactory(), locks: null });
  t.after(() => log.close());
  const writer = await log.open(
    context(),
    { sampleRate: 8000, maxSamples: 80000, settings: {}, label: null },
    failOnTakeError
  );
  const deleted: string[] = [];
  const recovery = createTakeRecovery(
    log,
    async () => {
      throw new Error('unused');
    },
    {
      async hasAnalysis() {
        throw new Error('unused');
      },
      async submitHeldJob() {
        throw new Error('unused');
      },
      async createPracticeRecord() {
        throw new Error('unused');
      },
      async listPracticeRecords() {
        return { items: [], deleted_ids: [] };
      },
      async deleteSession(id) {
        deleted.push(id);
        throw new ApplicationError('NOT_FOUND', 'gone', 404);
      },
    }
  );
  await recovery.discardOwned(writer, 'recap-job');
  assert.deepEqual(deleted, ['recap-job']);
  assert.equal((await log.list()).length, 0);
});

test('a null session cannot release the recording log, even if publishing the replacement is interrupted', async (t) => {
  const { store, app } = await storage(t);
  const log = await openTakeLog({ indexedDB: new IDBFactory(), locks: null });
  t.after(() => log.close());
  const writer = log.begin(
    { sampleRate: 8000, maxSamples: 80000, settings: {}, label: null },
    failOnTakeError
  );
  writer.append(new ArrayBuffer(48000));
  await writer.close();
  await log.update(writer.id, { jobId: 'lost' });
  await transaction(store.database, ['sessions'], 'readwrite', (tx) =>
    request(tx.objectStore('sessions').put(null, 'lost'))
  );
  const recovery = createTakeRecovery(log, app.finalizeRecording, app);
  const interrupted = t.mock.method(log, 'update', async () => {
    throw new Error('log write failed');
  });
  await assert.rejects(recovery.save(writer.id), /log write failed/);
  assert.equal((await recovery.file(writer.id)).size, 48044);
  interrupted.mock.restore();
  const { job_id } = await recovery.save(writer.id);
  const wav = await store.jobAudio(job_id);
  assert.equal(wav.size, 48044);
  assert.equal(new DataView(await wav.arrayBuffer()).getUint32(40, true) / 2, 24000);
  assert.deepEqual(await store.listPracticeRecords(), []);
  assert.equal((await store.listJobs()).length, 1);
  assert.equal((await log.list()).length, 0);
});

test('recovery accepts a restored Practice session only when it owns readable audio', async (t) => {
  const source = await storage(t),
    target = await storage(t);
  await savedSession(source.store, 'restored', {
    input: { record_id: context().record_id },
  });
  await source.app.createPracticeRecord(practiceRecord(context(), 3));
  await restoreArchive(target.store, await source.store.exportArchive());
  assert.equal((await target.store.getSession('restored')).has_audio, true);
  assert.equal((await target.store.listJobs()).length, 0);
  const { log, writer } = await interruptedPractice(t);
  await log.update(writer.id, { jobId: 'restored' });
  const recovery = createTakeRecovery(log, target.app.finalizeRecording, target.app);
  const missing = t.mock.method(target.store.blobs, 'get', async () => {
    throw new DOMException('Missing', 'NotFoundError');
  });
  await assert.rejects(recovery.save(writer.id), {
    code: 'RECORDING_UNREADABLE',
  });
  assert.equal((await recovery.file(writer.id)).size, 48044);
  missing.mock.restore();
  const saved = await recovery.save(writer.id);
  assert.equal(saved.job_id, 'restored');
  assert.deepEqual(
    (await target.store.listPracticeRecords()).map((r) => r.session_id),
    ['restored']
  );
  assert.equal((await log.list()).length, 0);
});

// The installed app's DELETE /sessions/{id} answers 404 for a queued or running analysis; the
// browser store deletes any.
const deletes = {
  browser: (app: Awaited<ReturnType<typeof storage>>['app']) => app.deleteSession,
  http:
    (
      app: Awaited<ReturnType<typeof storage>>['app'],
      store: Awaited<ReturnType<typeof storage>>['store']
    ) =>
    async (id: string) => {
      const status = (await store.listJobs()).find((job) => job.id === id)?.status;
      if (status && !['held', 'done', 'error'].includes(status))
        throw new ApplicationError('session_not_found', 'Session not found', 404);
      await app.deleteSession(id);
    },
};

for (const runtime of ['browser', 'http'] as const)
  test(`${runtime}: a take whose saved record the user deleted deletes its held analysis, and recovery then drops it`, async (t) => {
    const { store, app } = await storage(t);
    const { log } = await interruptedPractice(t);
    const finalized: string[] = [];
    let lose = true;
    const recovery = createTakeRecovery(
      log,
      async (_file, _settings, mode, _label, recordId) => {
        const id = ['first-analysis', 'second-analysis'][finalized.length];
        finalized.push(id);
        await store.createJob(
          { id, status: mode === 'hold' ? 'held' : 'queued', input: { record_id: recordId } },
          new Blob(['audio']),
          {
            settings: {},
            config: {},
            profile: {},
            runtime: { id: 'test', version: '1' },
            models: [],
          }
        );
        return { job_id: id };
      },
      {
        ...app,
        deleteSession: runtime === 'http' ? deletes.http(app, store) : deletes.browser(app),
        async submitHeldJob(id) {
          await store.submitHeldJob(id);
          return { job_id: id };
        },
        async createPracticeRecord(value) {
          const saved = await app.createPracticeRecord(value);
          if (lose) throw new ApplicationError('NETWORK_ERROR', 'response lost');
          return saved;
        },
      }
    );
    // The create lands but its response is lost, so the take stays offered with its held analysis;
    // the user then deletes the record and its linked analysis.
    await assert.rejects(recovery.save('0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c'), {
      code: 'NETWORK_ERROR',
    });
    lose = false;
    assert.deepEqual(
      (await store.listJobs()).map((job) => [job.id, job.status]),
      [['first-analysis', 'held']]
    );
    const [saved] = await store.listPracticeRecords();
    await app.deletePracticeRecord(saved.id);
    if (saved.session_id) await app.deleteSession(saved.session_id);

    await assert.rejects(recovery.save('0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c'), {
      code: 'practice_record_deleted',
      status: 409,
      message: "This take's record was deleted, so it can't be saved again.",
    });
    assert.deepEqual(finalized, ['first-analysis']);
    assert.equal((await store.listJobs()).length, 0);
    assert.equal((await store.listPracticeRecords()).length, 0);
    // The record's id now has a tombstone: recovery offers nothing and removes the take's rows.
    assert.deepEqual(await recovery.list(), []);
    assert.deepEqual(await log.list(true), []);
    assert.equal(finalized.length, 1);
  });

test('a recovered take whose record was deleted before its first save leaves no analysis', async (t) => {
  const { store, app } = await storage(t);
  const { log, writer } = await interruptedPractice(t);
  await app.createPracticeRecord(practiceRecord(context(), 3));
  await app.deletePracticeRecord(writer.id);
  const requests: string[] = [];
  const recovery = createTakeRecovery(
    log,
    async (_file, _settings, mode, _label, recordId) => {
      requests.push('finalize ' + mode);
      await store.createJob(
        {
          id: 'held-analysis',
          status: mode === 'hold' ? 'held' : 'queued',
          input: { record_id: recordId },
        },
        new Blob(['audio']),
        { settings: {}, config: {}, profile: {}, runtime: { id: 'test', version: '1' }, models: [] }
      );
      return { job_id: 'held-analysis' };
    },
    {
      ...app,
      deleteSession: deletes.http(app, store),
      async submitHeldJob(id) {
        requests.push('submit');
        return app.submitHeldJob(id);
      },
      async createPracticeRecord(value) {
        requests.push('create');
        return app.createPracticeRecord(value);
      },
    }
  );
  await assert.rejects(recovery.save(writer.id), {
    code: 'practice_record_deleted',
  });
  assert.deepEqual(requests, ['finalize hold', 'create']);
  assert.equal((await store.listJobs()).length, 0);
  assert.equal((await store.listPracticeRecords()).length, 0);
  await assert.rejects(recovery.save(writer.id), {
    code: 'practice_record_deleted',
  });
  assert.equal(requests.length, 2);
});
