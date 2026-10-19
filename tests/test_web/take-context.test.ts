import assert from 'node:assert/strict';
import test, { type TestContext } from 'node:test';
import { IDBFactory, IDBKeyRange } from 'fake-indexeddb';
import { ApplicationError, validate } from '../../web/app/application/contracts';
import { createBrowserApplication } from '../../web/app/application/browser';
import { openBrowserStore } from '../../web/app/storage/store';
import { openTakeLog } from '../../web/app/storage/takes';
import { createTakeRecovery } from '../../web/app/worker/live-capture';
import { comparableContexts, createTakeContext, practiceRecord } from '../../web/app/practice/take-context';
import { memoryLocks } from './web-locks-fixture';
import { recordingFile } from '../../web/app/application/wav';
import fixture from '../fixtures/web/take_context.json';
import reportFixture from '../fixtures/web/speech_report.json';

Object.assign(globalThis, { IDBKeyRange });
const context = () => structuredClone(validate('TakeContext', fixture));

async function storage(t: TestContext, factory = new IDBFactory()) {
  const blobs = new Map<string, Blob>();
  const store = await openBrowserStore({indexedDB: factory, channel: null, locks: null,
    blobs: { async put(id, blob) { blobs.set(id, blob); }, async get(id) { return blobs.get(id)!; },
      async remove(id) { blobs.delete(id); }, async keys() { return [...blobs.keys()]; } }});
  const unused = async (): Promise<never> => { throw new Error('unused'); };
  const app = createBrowserApplication({store, identity: {id: 'test', version: '1'}, exercises: unused,
    runtime: { analyze: (_task, _progress, signal) => new Promise((_, reject) => signal.addEventListener('abort', () => reject(new Error('stopped')))),
      presentReport: unused, cancel() {}, dispose() {} }});
  t.after(() => { app.dispose(); store.close(); });
  return {store, app, blobs};
}

test('comparison uses exposure, definition, supplied text and goal identity, ignoring durations', () => {
  const first = context(), second = context();
  second.feedback.intervals[0].end_s = 9;
  assert.equal(comparableContexts(first, second), true);
  second.feedback.intervals[0].mode = 'blind';
  assert.equal(comparableContexts(first, second), false);
  second.feedback.intervals[0].mode = 'guide';
  second.exercise!.definition_digest = 'cccccccccccccccc';
  assert.equal(comparableContexts(first, second), false);
  second.exercise!.definition_digest = 'aaaaaaaaaaaaaaaa';
  second.supplied.text_ids = ['five'];
  assert.equal(comparableContexts(first, second), false);
  first.target.goal_fingerprint = second.target.goal_fingerprint = null;
  first.supplied.text_ids = second.supplied.text_ids = null;
  assert.equal(comparableContexts(first, second), true);
  assert.equal(comparableContexts(null, second), false);
});

test('free practice starts a UUID context without an exercise or score method', async () => {
  const ctx = await createTakeContext(null, null, {targets: {}, target_directions: {}}, 'custom_tracking_only', 'blind', null, null);
  assert.match(ctx.record_id, /^[\da-f]{8}-[\da-f]{4}-4[\da-f]{3}-[89ab][\da-f]{3}-[\da-f]{12}$/);
  assert.match(ctx.started_at, /Z$/);
  assert.equal(ctx.exercise, null);
  assert.equal(ctx.score_method, null);
  assert.equal(ctx.target.goal_low_hz, null);
  assert.equal(ctx.feedback.saved_mode, 'blind');
});

for (const stopped of [false, true]) test(`reload ${stopped ? 'after Stop' : 'mid-take'} saves the context identity and chain attribution`, async t => {
  const factory = new IDBFactory();
  const log = await openTakeLog({indexedDB: factory, locks: null});
  const writer = await log.open(context(), { sampleRate: 8000, maxSamples: 80000, settings: {}, label: 'Frozen title' }, assert.fail);
  writer.append(new ArrayBuffer(48000));
  if (stopped) await log.update(writer.id, {jobId: 'held-before-reload', practice: {phrase_text: 'Three syllables', scored_seconds: 2}});
  await writer.close(); log.close();
  const reopened = await openTakeLog({indexedDB: factory, locks: null});
  t.after(() => reopened.close());
  const {store, app} = await storage(t, factory);
  const file = new File([new ArrayBuffer(48044)], 'take.wav', {type: 'audio/wav'});
  const provenance = { settings: {}, config: {}, profile: {}, runtime: {id: 'test', version: '1'}, models: [] };
  if (stopped) await store.createJob({id: 'held-before-reload', status: 'held', input: {record_id: 'frozen-take'}}, file, provenance);
  const recovery = createTakeRecovery(reopened, async () => {
    await store.createJob({id: 'recovered-analysis', status: 'held', input: {record_id: 'frozen-take'}}, file, provenance);
    return {job_id: 'recovered-analysis'};
  }, { ...app, async submitHeldJob(id) { await store.submitHeldJob(id); return {job_id: id}; } });
  await recovery.save('frozen-take');
  const records = await store.listPracticeRecords();
  assert.equal(records.length, 1);
  assert.equal(records[0].id, 'frozen-take');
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

test('lost save response retries the persisted linked job once; 422 keeps context and audio', async t => {
  const {store, app} = await storage(t);
  const log = await openTakeLog({indexedDB: new IDBFactory(), locks: null});
  t.after(() => log.close());
  const writer = await log.open(context(), {sampleRate: 8000, maxSamples: 80000, settings: {}, label: null}, assert.fail);
  writer.append(new ArrayBuffer(48000)); await writer.close();
  let finalized = 0, mode = 'refused';
  const recovery = createTakeRecovery(log, async () => {
    finalized++;
    await store.createJob({id: 'linked-analysis', status: 'held', input: {record_id: 'frozen-take'}}, new Blob(['audio']),
      {settings: {}, config: {}, profile: {}, runtime: {id: 'test', version: '1'}, models: []});
    return {job_id: 'linked-analysis'};
  }, {
    hasAnalysis: app.hasAnalysis,
    async submitHeldJob(id) { await store.submitHeldJob(id); return {job_id: id}; },
    async createPracticeRecord(value) {
      if (mode === 'refused') throw new ApplicationError('CONTRACT_INVALID', 'refused', 422);
      const saved = await app.createPracticeRecord(value);
      if (mode === 'lost') throw new ApplicationError('NETWORK_ERROR', 'response lost');
      return saved;
    },
  });
  await assert.rejects(recovery.save('frozen-take'), {status: 422});
  assert.equal((await log.read('frozen-take')).chunks[0].byteLength, 48000);
  mode = 'lost';
  await assert.rejects(recovery.save('frozen-take'), {code: 'NETWORK_ERROR'});
  assert.equal((await recovery.list()).length, 1);
  mode = 'saved'; await recovery.save('frozen-take');
  assert.equal(finalized, 1);
  assert.equal((await store.listPracticeRecords()).length, 1);
  assert.equal((await store.listPracticeRecords())[0].session_id, 'linked-analysis');
  assert.equal((await store.listJobs()).length, 1);
  assert.equal((await recovery.list()).length, 0);
  assert.equal(practiceRecord(context(), 3).median_offset, null);
});

test('expired analysis reuploads with identity and label; failed upload keeps audio for retry', async t => {
  const log = await openTakeLog({indexedDB: new IDBFactory(), locks: null}); t.after(() => log.close());
  const writer = await log.open(context(), {sampleRate: 8000, maxSamples: 80000, settings: {}, label: 'Held label'}, assert.fail);
  writer.append(new ArrayBuffer(48000)); await writer.close(); await log.update(writer.id, {jobId: 'expired'});
  const calls: unknown[] = [], records: any[] = []; let fail = true;
  const recovery = createTakeRecovery(log, async (_file, _settings, mode, label, recordId) => {
    calls.push([mode, label, recordId]); if (fail) throw new Error('upload offline'); return {job_id: 'replacement'};
  }, { async hasAnalysis() { return true; }, async submitHeldJob(id) { if (id === 'expired') throw new ApplicationError('NOT_FOUND', 'expired', 404); return {job_id: id}; },
    async createPracticeRecord(body) { records.push(body); return {...body, id: body.record_id} as any; }, async deleteSession() {} });
  await assert.rejects(recovery.save(writer.id), /upload offline/);
  assert.equal((await log.read(writer.id)).chunks[0].byteLength, 48000);
  assert.equal(records.length, 0);
  fail = false; await recovery.save(writer.id);
  assert.deepEqual(calls, [['analyze', 'Held label', 'frozen-take'], ['analyze', 'Held label', 'frozen-take']]);
  assert.equal(records[0].session_id, 'replacement');
  assert.equal((await log.list()).length, 0);
});

test('recap owns the take until release; discard deletes linked audio before removing log and retries failure', async t => {
  const log = await openTakeLog({indexedDB: new IDBFactory(), locks: memoryLocks()}); t.after(() => log.close());
  const writer = await log.open(context(), {sampleRate: 8000, maxSamples: 80000, settings: {}, label: null}, assert.fail);
  writer.append(new ArrayBuffer(48000)); await writer.flush(); await writer.update({jobId: 'held'});
  const {store, app, blobs} = await storage(t);
  await store.createJob({id: 'held', status: 'held'}, new Blob(['audio']),
    {settings: {}, config: {}, profile: {}, runtime: {id: 'test', version: '1'}, models: []});
  let fail = true; const deletes: string[] = [];
  const recovery = createTakeRecovery(log, async () => { throw new Error('unused'); }, {
    async hasAnalysis() { throw new Error('unused'); }, async submitHeldJob() { throw new Error('unused'); }, async createPracticeRecord() { throw new Error('unused'); },
    async deleteSession(id) { deletes.push(id); if (fail) throw new Error('delete offline'); await app.deleteSession(id); },
  });
  assert.equal((await recovery.list()).length, 0);
  await assert.rejects(recovery.save(writer.id), {code: 'TAKE_BUSY'});
  await assert.rejects(recovery.discard(writer.id), {code: 'TAKE_BUSY'});
  await assert.rejects(log.remove(writer.id), {code: 'TAKE_BUSY'});
  await writer.close();
  await assert.rejects(recovery.discard(writer.id), /delete offline/);
  assert.equal((await log.read(writer.id)).chunks[0].byteLength, 48000);
  fail = false; await recovery.discard(writer.id);
  assert.deepEqual(deletes, ['held', 'held']);
  await assert.rejects(store.getJob('held'), {code: 'NOT_FOUND'});
  assert.equal(blobs.size, 0);
  assert.equal((await log.list()).length, 0);
});

test('writer serializes context writes and a full context supersedes a failed write', async t => {
  const log = await openTakeLog({indexedDB: new IDBFactory(), locks: null}); t.after(() => log.close());
  const writer = await log.open(context(), {sampleRate: 8000, maxSamples: 80000, settings: {}, label: null}, assert.fail);
  const update = log.update.bind(log); const writes: number[] = []; let release!: () => void;
  t.mock.method(log, 'update', async (id, patch) => {
    writes.push(patch.context!.feedback.excluded_frames);
    if (writes.length === 1) { await new Promise<void>(resolve => { release = resolve; }); throw new Error('storage failed'); }
    await update(id, patch);
  });
  const first = context(); first.feedback.excluded_frames = 1;
  const second = context(); second.feedback.excluded_frames = 2;
  const rejected = assert.rejects(writer.update({context: first}), /storage failed/);
  const next = writer.update({context: second});
  await new Promise(setImmediate); assert.deepEqual(writes, [1]); release(); await rejected; await next;
  assert.equal((await log.read(writer.id)).record!.context!.feedback.excluded_frames, 2);
  await writer.remove();
});

test('lost finalization response and concurrent retries reuse one browser analysis identity', async t => {
  const {store, app} = await storage(t);
  const file = recordingFile([new ArrayBuffer(48000)], 24000, 8000, 'take.wav');
  await app.finalizeRecording(file, {}, 'hold', 'Take label', 'same-take');
  await Promise.all([app.finalizeRecording(file, {}, 'hold', 'Take label', 'same-take'), app.finalizeRecording(file, {}, 'hold', 'Take label', 'same-take')]);
  const jobs = await store.listJobs();
  assert.equal(jobs.length, 1); assert.equal(jobs[0].label, 'Take label'); assert.equal(jobs[0].input!.record_id, 'same-take');
});

test('recovery repairs a deleted analysis link and keeps the log if the returned record still dangles', async t => {
  const {store, app} = await storage(t);
  const log = await openTakeLog({indexedDB: new IDBFactory(), locks: null}); t.after(() => log.close());
  const writer = await log.open(context(), {sampleRate: 8000, maxSamples: 80000, settings: {}, label: null}, assert.fail);
  writer.append(new ArrayBuffer(48000)); await writer.close(); await log.update(writer.id, {practice: {self_rating: 4}});
  await app.createPracticeRecord(practiceRecord(context(), 3, {session_id: 'deleted', self_rating: 4}));
  let stale = true;
  const recovery = createTakeRecovery(log, async () => {
    await store.createJob({id: 'replacement', status: 'held', input: {record_id: 'frozen-take'}}, new Blob(['audio']),
      {settings: {}, config: {}, profile: {}, runtime: {id: 'test', version: '1'}, models: []});
    return {job_id: 'replacement'};
  }, {...app, async submitHeldJob(id) { await store.submitHeldJob(id); return {job_id: id}; },
    async createPracticeRecord(body) { return stale ? (await store.listPracticeRecords())[0] : app.createPracticeRecord(body); }});
  await assert.rejects(recovery.save(writer.id), {status: 404});
  assert.equal((await log.read(writer.id)).chunks[0].byteLength, 48000);
  stale = false; await recovery.save(writer.id);
  const rows = await store.listPracticeRecords();
  assert.equal(rows.length, 1); assert.equal(rows[0].session_id, 'replacement'); assert.equal(rows[0].self_rating, 4);
  assert.equal((await log.list()).length, 0);
});

test('failed removal retains ownership and retries deletion', async t => {
  const log = await openTakeLog({indexedDB: new IDBFactory(), locks: memoryLocks()}); t.after(() => log.close());
  const writer = await log.open(context(), {sampleRate: 8000, maxSamples: 80000, settings: {}, label: null}, assert.fail);
  const remove = (log as any).deleteRows.bind(log); let fail = true;
  t.mock.method(log as any, 'deleteRows', async (id: string) => { if (fail) throw new Error('delete failed'); await remove(id); });
  await assert.rejects(writer.remove(), /delete failed/);
  assert.equal((await log.list()).length, 0);
  await assert.rejects(log.withLock(writer.id, async () => {}), {code: 'TAKE_BUSY'});
  fail = false; await writer.remove();
  assert.equal((await log.list(true)).length, 0);
});

test('a hung context update times out in ten seconds; retry persists and late completion cannot overwrite it', async t => {
  const log = await openTakeLog({indexedDB: new IDBFactory(), locks: null});
  const writer = await log.open(context(), {sampleRate: 8000, maxSamples: 80000, settings: {}, label: null}, assert.fail);
  writer.append(new ArrayBuffer(48000)); await writer.flush();
  const update = log.update.bind(log); let release!: () => void, late!: Promise<void>;
  t.mock.method(log, 'update', (id, patch, signal) => {
    if (!patch.practice) return update(id, patch, signal);
    return late = new Promise<void>(resolve => { release = resolve; }).then(() => update(id, patch, signal));
  });
  t.after(async () => { release(); await late.catch(() => {}); await writer.close().catch(() => {}); log.close(); });
  t.mock.timers.enable({apis: ['setTimeout']});
  let failure = '';
  void writer.update({practice: {self_rating: 1}}).catch(error => { failure = error.message; });
  await new Promise(setImmediate); t.mock.timers.tick(10000); await new Promise(setImmediate);
  assert.match(failure, /10 seconds/);
  await writer.update({context: context()}); await writer.flush();
  const lateRejected = assert.rejects(late); release(); await lateRejected;
  assert.equal((await log.read(writer.id)).record!.practice, undefined);
  assert.equal((await log.read(writer.id)).chunks[0].byteLength, 48000);
  await writer.remove();
});

test('owned discard uses the recap job and accepts an already deleted job', async t => {
  const log = await openTakeLog({indexedDB: new IDBFactory(), locks: null}); t.after(() => log.close());
  const writer = await log.open(context(), {sampleRate: 8000, maxSamples: 80000, settings: {}, label: null}, assert.fail);
  const deleted: string[] = [];
  const recovery = createTakeRecovery(log, async () => { throw new Error('unused'); }, {
    async hasAnalysis() { throw new Error('unused'); }, async submitHeldJob() { throw new Error('unused'); }, async createPracticeRecord() { throw new Error('unused'); },
    async deleteSession(id) { deleted.push(id); throw new ApplicationError('NOT_FOUND', 'gone', 404); },
  });
  await recovery.discardOwned(writer, 'recap-job');
  assert.deepEqual(deleted, ['recap-job']); assert.equal((await log.list()).length, 0);
});

for (const record_id of [null, 'different-take']) test(`link repair refuses an analysis tagged ${record_id}`, async t => {
  const {store, app} = await storage(t);
  await app.createPracticeRecord(practiceRecord(context(), 3, {session_id: 'deleted'}));
  await store.createJob({id: 'other-analysis', status: 'held', input: {record_id}}, new Blob(['audio']),
    {settings: {}, config: {}, profile: {}, runtime: {id: 'test', version: '1'}, models: []});
  await assert.rejects(app.createPracticeRecord(practiceRecord(context(), 3, {session_id: 'other-analysis'})), {status: 409});
  const rows = await store.listPracticeRecords();
  assert.equal(rows.length, 1);
  assert.equal(rows[0].session_id, 'deleted'); assert.equal(rows[0].duration_seconds, 3);
});

test('a retry carrying a different take under the stored id is refused even with a repairable link', async t => {
  const {store, app} = await storage(t);
  await app.createPracticeRecord(practiceRecord(context(), 3, {session_id: 'deleted', self_rating: 4}));
  await store.createJob({id: 'replacement', status: 'held', input: {record_id: 'frozen-take'}}, new Blob(['audio']),
    {settings: {}, config: {}, profile: {}, runtime: {id: 'test', version: '1'}, models: []});
  await assert.rejects(app.createPracticeRecord(practiceRecord(context(), 9, {session_id: 'replacement', self_rating: 4})), {status: 409});
  const rows = await store.listPracticeRecords();
  assert.equal(rows.length, 1);
  assert.equal(rows[0].session_id, 'deleted'); assert.equal(rows[0].duration_seconds, 3);
});

test('recovery accepts the completed session and practice record restored from backup', async t => {
  const source = await storage(t), target = await storage(t);
  await source.store.createJob({id: 'restored', status: 'queued', input: {record_id: 'frozen-take'}}, new Blob(['audio']),
    {settings: {}, config: {}, profile: {}, runtime: {id: 'test', version: '1'}, models: []});
  const claim = await source.store.claimJob('restored', 'source');
  await source.store.completeJob('restored', claim!.generation, 'source', {
    id: 'restored', filename: 'take.wav', label: null, timestamp: '2026-10-19T00:00:00Z', has_audio: true,
    result: validate('AnalysisReport', reportFixture),
  });
  await claim!.release();
  await source.app.createPracticeRecord(practiceRecord(context(), 3, {session_id: 'restored'}));
  await target.store.importArchive(await source.store.exportArchive());
  assert.equal((await target.store.getSession('restored')).has_audio, true);
  assert.equal((await target.store.listJobs()).length, 0);
  const log = await openTakeLog({indexedDB: new IDBFactory(), locks: null}); t.after(() => log.close());
  const writer = await log.open(context(), {sampleRate: 8000, maxSamples: 80000, settings: {}, label: null}, assert.fail);
  writer.append(new ArrayBuffer(48000)); await writer.close(); await log.update(writer.id, {jobId: 'restored'});
  const recovery = createTakeRecovery(log, (...args) => target.app.finalizeRecording(...args), target.app);
  const saved = await recovery.save(writer.id);
  assert.equal(saved.job_id, 'restored');
  assert.equal((await target.store.listPracticeRecords())[0].session_id, 'restored');
  assert.equal((await log.list()).length, 0);
});
