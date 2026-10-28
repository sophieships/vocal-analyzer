import assert from 'node:assert/strict';
import test from 'node:test';
import { IDBFactory } from 'fake-indexeddb';
import { memoryLocks } from './web-locks-fixture';
import { MemoryBlobs, jobProvenance, provenance, report, saved, session, setup } from './browser-store-fixture';
import { openBrowserStore } from '../../web/app/storage/store';
import { openOpfsBlobs } from '../../web/app/storage/blobs';
import type { BlobRepository } from '../../web/app/storage/blobs';
import { request, transaction } from '../../web/app/storage/database';
import { ApplicationError, validate } from '../../web/app/application/contracts';
import catalogs from '../../web/app/application/catalog.json';

test('save, reload, audio, and deletion survive database reopen', async () => {
  const { store, options, blobs } = await setup();
  await saved(store);
  store.close();
  const reopened = await openBrowserStore(options);
  assert.deepEqual(await reopened.getSession('one'), session('one'));
  assert.equal(await (await reopened.sessionAudio('one')).text(), 'recording');
  assert.equal((await reopened.sessionAudio('one')).type, 'audio/wav');
  await reopened.deleteSession('one');
  assert.equal(blobs.files.size, 0);
  assert.deepEqual(await reopened.listSessionSummaries(), []);
  await assert.rejects(reopened.getSession('one'), { code: 'NOT_FOUND' });
  await assert.rejects(reopened.createJob({ id: 'one', status: 'queued' }, new Blob(['new']), provenance), { code: 'SESSION_DELETED' });
  reopened.close();
});

test('two connections claim once, fence old generations, cancel, and prevent deleted completion', async () => {
  const { store, options, advance } = await setup();
  const other = await openBrowserStore(options);
  await store.createJob({ id: 'one', status: 'queued' }, new Blob(['recording']), provenance);
  const [a, b] = await Promise.all([store.claimJob('one', 'a', 100), other.claimJob('one', 'b', 100)]);
  assert.equal(Number(!!a) + Number(!!b), 1);
  const first = a ?? b!;
  await first.release();
  advance(101);
  const newer = await other.claimJob('one', 'new');
  assert.ok(newer);
  assert.equal(await store.completeJob('one', first.generation, a ? 'a' : 'b', session('one')), false);
  await store.cancelJob('one');
  assert.equal(await other.completeJob('one', newer.generation, 'new', session('one')), false);
  assert.equal((await other.getJob('one')).error?.code, 'CANCELLED');
  await newer.release();
  await other.retryJob('one');
  assert.equal((await other.getJob('one')).status, 'queued');
  assert.equal((await other.listJobs()).length, 1);
  const retried = await store.claimJob('one', 'retry');
  assert.ok(retried!.generation > newer.generation);
  await store.cancelJob('one');
  assert.equal(await (await other.jobAudio('one')).text(), 'recording');
  await store.createJob({ id: 'two', status: 'queued' }, new Blob(['recording']), provenance);
  const claim = await store.claimJob('two', 'a');
  await other.deleteSession('two');
  assert.equal(await store.completeJob('two', claim!.generation, 'a', session('two')), false);
  assert.deepEqual(await store.listSessionSummaries(), []);
  store.close(); other.close();
});

test('a claim whose lease lapsed without a takeover still renews and completes', async () => {
  const { store, advance } = await setup();
  await store.createJob({ id: 'one', status: 'queued' }, new Blob(['recording']), provenance);
  const claim = await store.claimJob('one', 'hidden-tab', 100);
  advance(10_000);
  assert.equal(await store.renewClaim('one', claim!.generation, 'hidden-tab', 100), true);
  advance(10_000);
  assert.equal(await store.completeJob('one', claim!.generation, 'hidden-tab', session('one')), true);
  assert.equal((await store.getJob('one')).status, 'done');
  assert.deepEqual(await store.getSession('one'), session('one'));
  store.close();
});

test('a claim whose tab still holds its lock survives another tab opening after the lease lapsed', async () => {
  const { store, options, advance } = await setup();
  await store.createJob({ id: 'one', status: 'queued' }, new Blob(['recording']), provenance);
  const claim = await store.claimJob('one', 'hidden-tab', 100);
  advance(10_000);
  const other = await openBrowserStore(options);
  assert.equal((await other.getJob('one')).status, 'analyzing');
  assert.equal(await other.claimJob('one', 'other-tab'), null);
  assert.equal(await store.completeJob('one', claim!.generation, 'hidden-tab', session('one')), true);
  await claim!.release();
  assert.deepEqual(await other.getSession('one'), session('one'));
  store.close(); other.close();
});

test('a claim whose lock was released without completing is interrupted when another tab opens', async () => {
  const { store, options, advance } = await setup();
  await store.createJob({ id: 'one', status: 'queued' }, new Blob(['recording']), provenance);
  await (await store.claimJob('one', 'closed-tab', 100))!.release();
  advance(10_000);
  const other = await openBrowserStore(options);
  assert.equal((await other.getJob('one')).error?.code, 'INTERRUPTED');
  store.close(); other.close();
});

test('the recording read error propagates when the failed claim cannot be recorded', async t => {
  const errors = t.mock.method(console, 'error', () => {});
  const { store, blobs } = await setup();
  await store.createJob({ id: 'one', status: 'queued' }, new Blob(['recording']), provenance);
  blobs.files.delete((await store.getJobRecord('one')).audioId);
  const saveFailure = new Error('database closed');
  store.failJob = async () => { throw saveFailure; };
  await assert.rejects(store.claimJob('one', 'tab-a'), { code: 'RECORDING_UNREADABLE' });
  assert.equal(errors.mock.calls[0]?.arguments[1], saveFailure);
  store.close();
});

test('stale preferences reject, merge per field, and preserve nullable scientific targets', async () => {
  const { store, options } = await setup();
  const other = await openBrowserStore(options);
  const initial = await other.getPreferences();
  await store.patchPreferences({ display: { resonance_unit: 'vtl_cm' }, target_overrides: { f0: { low: 100, high: 200 } } }, initial.revision);
  await assert.rejects(other.patchPreferences({ display: { default_timeline_zoom: 'full' } }, initial.revision), { code: 'PREFERENCES_CONFLICT' });
  const fresh = await other.getPreferences();
  const next = await other.patchPreferences({ display: { default_timeline_zoom: 'full' }, target_overrides: { f0: { low: null } } }, fresh.revision);
  assert.deepEqual(next.value.display, { resonance_unit: 'vtl_cm', default_timeline_zoom: 'full' });
  assert.deepEqual(next.value.target_overrides, { f0: { low: null } });
  await assert.rejects(store.patchPreferences({ target_overrides: { f0: { low: 300, high: 200 } } }, next.revision), { code: 'PREFERENCES_INVALID' });
  assert.equal((await store.getPreferences()).revision, next.revision);
  store.close(); other.close();
});

test('recovery expires abandoned jobs and staged blobs while keeping live writes and saved audio', async () => {
  const { store, blobs, advance } = await setup();
  await saved(store);
  await store.createJob({ id: 'pending', status: 'queued' }, new Blob(['pending']), provenance);
  await (await store.claimJob('pending', 'crashed', 100))!.release();
  const staged = await store.stageBlob(new Blob(['interrupted']));
  await store.recover();
  assert.ok(blobs.files.has(staged));
  advance(3_600_001);
  await store.recover();
  assert.ok(!blobs.files.has(staged));
  assert.equal((await store.all('staging')).length, 0);
  assert.equal((await store.getJob('pending')).error?.code, 'INTERRUPTED');
  assert.equal(await (await store.jobAudio('pending')).text(), 'pending');
  assert.equal(await (await store.sessionAudio('one')).text(), 'recording');
  store.close();
});

test('quota failure never publishes the new job or harms existing recordings', async () => {
  const { store, blobs } = await setup();
  await saved(store);
  blobs.quota = 0;
  await assert.rejects(store.createJob({ id: 'failed', status: 'queued' }, new Blob(['too big']), provenance), { code: 'STORAGE_QUOTA' });
  await assert.rejects(store.getJob('failed'), { code: 'NOT_FOUND' });
  assert.equal(await (await store.sessionAudio('one')).text(), 'recording');
  assert.equal(blobs.files.size, 1);
  store.close();
});

test('BroadcastChannel announces changes and authoritative revision rejects stale peer writes', async () => {
  const { store, options } = await setup();
  store.close();
  const name = crypto.randomUUID();
  const a = await openBrowserStore({ ...options, channel: new BroadcastChannel(name) });
  const b = await openBrowserStore({ ...options, channel: new BroadcastChannel(name) });
  const received = new Promise<void>(resolve => b.subscribe(change => { if (change.kind === 'preferences') resolve(); }));
  await a.patchPreferences({ display: { resonance_unit: 'vtl_cm' } }, 0);
  await received;
  await assert.rejects(b.patchPreferences({ display: { resonance_unit: 'dispersion_hz' } }, 0), ApplicationError);
  a.close(); b.close();
});

test('garbage collection preserves a new write registered after its file inventory', async () => {
  const { store, blobs } = await setup();
  const keys = blobs.keys.bind(blobs);
  let active = '';
  blobs.keys = async () => {
    const snapshot = await keys();
    blobs.keys = keys;
    active = await store.stageBlob(new Blob(['concurrent write']));
    return snapshot;
  };
  await store.collectGarbage();
  assert.ok(blobs.files.has(active));
  assert.equal((await store.all('staging')).length, 1);
  store.close();
});

test('version-one metadata upgrades without losing saved recordings or preferences', async () => {
  const indexedDB = new IDBFactory();
  const blobs = new MemoryBlobs();
  await blobs.put('audio', new Blob(['older audio']));
  const legacy = indexedDB.open('vocal-analyzer', 1);
  legacy.onupgradeneeded = () => {
    for (const name of ['sessions', 'jobs', 'tombstones', 'preferences', 'settings', 'models', 'staging']) legacy.result.createObjectStore(name);
    legacy.transaction!.objectStore('sessions').put({ session: session('one'), audioId: 'audio', provenance }, 'one');
    legacy.transaction!.objectStore('preferences').put({ revision: 3, value: { schema_version: 2 } }, 'current');
  };
  await new Promise<void>((resolve, reject) => {
    legacy.onsuccess = () => { legacy.result.close(); resolve(); };
    legacy.onerror = () => reject(legacy.error);
  });
  const store = await openBrowserStore({ indexedDB, blobs, channel: null, locks: memoryLocks() });
  assert.equal((await store.getSessionRecord('one')).audioType, '');
  assert.deepEqual((await store.listSessionSummaries()).map(row => row.summary.id), ['one']);
  assert.equal(await (await store.sessionAudio('one')).text(), 'older audio');
  assert.equal((await store.getPreferences()).revision, 3);
  store.close();
});

test('a null job row does not block startup, recovery, the job list, new recordings, deletion or import', async () => {
  const { store, options, advance } = await setup();
  await saved(store, 'one');
  await store.createJob({ id: 'held', status: 'held' }, new Blob(['held recording']), jobProvenance);
  await store.createJob({ id: 'busy', status: 'queued' }, new Blob(['busy recording']), jobProvenance);
  await (await store.claimJob('busy', 'closed-tab', 100))!.release();
  await transaction(store.database, ['jobs'], 'readwrite', async tx => request(tx.objectStore('jobs').put(null, 'empty')));
  store.close();
  advance(10_000);
  const reopened = await openBrowserStore(options);
  assert.deepEqual((await reopened.listJobs()).map(job => [job.id, job.status, job.error?.code]), [
    ['busy', 'error', 'INTERRUPTED'],
    ['held', 'held', undefined],
    ['one', 'done', undefined],
  ]);
  await reopened.createJob({ id: 'two', status: 'held' }, new Blob(['second recording']), jobProvenance);
  await reopened.deleteSession('one');
  assert.deepEqual((await reopened.listJobs()).map(job => job.id), ['busy', 'held', 'two']);
  assert.equal(await (await reopened.jobAudio('held')).text(), 'held recording');
  const source = await setup();
  await saved(source.store, 'three');
  assert.deepEqual(await reopened.importArchive(await source.store.exportArchive()), { imported: 1, skipped: 0 });
  assert.deepEqual(await reopened.listSessionIds(), ['three']);
  const target = await setup();
  assert.deepEqual(await target.store.importArchive(await reopened.exportArchive()), { imported: 4, skipped: 0 });
  assert.deepEqual((await target.store.listJobs()).map(job => job.id), ['busy', 'held', 'two']);
  reopened.close(); source.store.close(); target.store.close();
});

test('settings updates serialize across tabs and session deletion removes its speaker vector', async () => {
  const { store, options } = await setup();
  const other = await openBrowserStore(options);
  await Promise.all([
    store.updateSetting<string[]>('speaker-references', rows => [...(rows ?? []), 'one']),
    other.updateSetting<string[]>('speaker-references', rows => [...(rows ?? []), 'two']),
  ]);
  assert.deepEqual((await store.getSetting<string[]>('speaker-references'))?.sort(), ['one', 'two']);
  await saved(store);
  await store.putSetting('speaker-embeddings', [{ session_id: 'one', speaker: { embedding: [0.1] } }, { session_id: 'two', speaker: { embedding: [0.2] } }]);
  await other.deleteSession('one');
  await store.updateSetting<Array<{ session_id: string; speaker: { embedding: number[] } }>>('speaker-embeddings', rows => [...(rows ?? []), { session_id: 'one', speaker: { embedding: [0.3] } }]);
  assert.deepEqual(await store.getSetting('speaker-embeddings'), [{ session_id: 'two', speaker: { embedding: [0.2] } }]);
  store.close(); other.close();
});

test('completed analysis atomically records the models that produced its report', async () => {
  const { store } = await setup();
  await store.createJob({ id: 'modeled', status: 'queued' }, new Blob(['audio']), provenance);
  const claim = await store.claimJob('modeled', 'owner');
  const models = [{ id: 'speaker', version: 'LM', sha256: 'a'.repeat(64) }];
  assert.equal(await store.completeJob('modeled', claim!.generation, 'owner', session('modeled'), models), true);
  models[0].version = 'changed-after-save';
  assert.deepEqual((await store.getSessionRecord('modeled')).models, [{ id: 'speaker', version: 'LM', sha256: 'a'.repeat(64) }]);
  assert.deepEqual((await store.getJobRecord('modeled')).provenance.models, [{ id: 'speaker', version: 'LM', sha256: 'a'.repeat(64) }]);
  store.close();
});

test('a write that resumes after its staging lease expired removes its own file', async () => {
  const { store, blobs, advance } = await setup();
  const put = blobs.put.bind(blobs);
  let resume!: () => void;
  let writing!: () => void;
  const started = new Promise<void>(resolve => { writing = resolve; });
  blobs.put = async (id, blob) => { writing(); await new Promise<void>(resolve => { resume = resolve; }); await put(id, blob); };
  const created = store.createJob({ id: 'late', status: 'queued' }, new Blob(['late write']), provenance);
  await started;
  advance(3_600_001);
  await store.recover();
  resume();
  await assert.rejects(created, { code: 'WRITE_INTERRUPTED' });
  assert.equal(blobs.files.size, 0);
  assert.equal((await store.all('staging')).length, 0);
  store.close();
});

test('losing IndexedDB while OPFS survives keeps every recording file and lists it as unindexed', async () => {
  const { store, blobs } = await setup();
  await saved(store);
  await saved(store, 'two');
  const files = [...blobs.files.keys()].sort();
  store.close();
  const rebuilt = await openBrowserStore({ indexedDB: new IDBFactory(), blobs, channel: null });
  assert.deepEqual([...blobs.files.keys()].sort(), files);
  assert.deepEqual([...rebuilt.unindexedFiles].sort(), files);
  await saved(rebuilt, 'three');
  await rebuilt.deleteSession('three');
  assert.deepEqual([...blobs.files.keys()].sort(), files);
  rebuilt.close();
});

test('import never overwrites newer local data or restores data of deleted recordings', async () => {
  const source = await setup();
  for (const id of ['one', 'two', 'three']) await saved(source.store, id);
  await source.store.putSetting('speaker-embeddings', ['one', 'two', 'three'].map((id, index) => ({ session_id: id, speaker: { embedding: [index] } })));
  await source.store.putSetting('app-config', { ...catalogs.config, goal_profile: 'masculine' });
  await source.store.patchPreferences({ display: { resonance_unit: 'dispersion_hz', default_timeline_zoom: 'full' } }, 0);
  const target = await setup();
  await target.store.importArchive(await source.store.exportArchive(['one', 'two']));
  await target.store.deleteSession('one');
  await target.store.updateSetting<Array<{ session_id: string }>>('speaker-embeddings', rows => [
    ...(rows ?? []).filter(row => row.session_id !== 'two'), { session_id: 'two', speaker: { embedding: [9] } } as { session_id: string },
  ]);
  await target.store.putSetting('app-config', catalogs.config);
  await target.store.patchPreferences({ display: { resonance_unit: 'vtl_cm' } }, (await target.store.getPreferences()).revision);

  assert.deepEqual(await target.store.importArchive(await source.store.exportArchive(), { duplicates: 'skip' }), { imported: 1, skipped: 2 });
  assert.deepEqual(await target.store.getSetting('speaker-embeddings'), [
    { session_id: 'two', speaker: { embedding: [9] } },
    { session_id: 'three', speaker: { embedding: [2] } },
  ]);
  assert.deepEqual(await target.store.getSetting('app-config'), catalogs.config);
  assert.deepEqual((await target.store.getPreferences()).value.display, { resonance_unit: 'vtl_cm', default_timeline_zoom: 'full' });
  await assert.rejects(target.store.getSession('one'), { code: 'NOT_FOUND' });
  source.store.close(); target.store.close();
});

test('selective export carries only the selected recordings and their speaker vectors', async () => {
  const source = await setup();
  await saved(source.store, 'one');
  await saved(source.store, 'two');
  await source.store.putSetting('speaker-embeddings', [{ session_id: 'one', speaker: { embedding: [1] } }, { session_id: 'two', speaker: { embedding: [2] } }]);
  await source.store.putSetting('speaker-references', [{ name: 'me', speaker: { embedding: [3] } }]);
  await source.store.patchPreferences({ display: { resonance_unit: 'vtl_cm' } }, 0);
  const target = await setup();
  assert.deepEqual(await target.store.importArchive(await source.store.exportArchive(['two'])), { imported: 1, skipped: 0 });
  assert.deepEqual((await target.store.listSessionSummaries()).map(row => row.summary.id), ['two']);
  assert.deepEqual(await target.store.getSetting('speaker-embeddings'), [{ session_id: 'two', speaker: { embedding: [2] } }]);
  assert.equal(await target.store.getSetting('speaker-references'), undefined);
  assert.deepEqual((await target.store.getPreferences()).value, { schema_version: 2 });
  source.store.close(); target.store.close();
});

test('a connection replaced by a newer database version asks the user to reload', async () => {
  const { store, options } = await setup();
  const upgrade = options.indexedDB.open('vocal-analyzer', 7);
  await new Promise<void>((resolve, reject) => {
    upgrade.onsuccess = () => { upgrade.result.close(); resolve(); };
    upgrade.onerror = () => reject(upgrade.error);
  });
  await assert.rejects(store.listSessionSummaries(), { code: 'STORAGE_UPGRADED', message: /Reload this page/ });
  store.close();
});

async function withDirectory<T>(getDirectory: () => Promise<unknown>, run: () => Promise<T>): Promise<T> {
  const original = Object.getOwnPropertyDescriptor(globalThis, 'navigator');
  Object.defineProperty(globalThis, 'navigator', { configurable: true, value: { storage: { getDirectory } } });
  try { return await run(); }
  finally { if (original) Object.defineProperty(globalThis, 'navigator', original); }
}
function fakeDirectory(file: object): unknown {
  const directory = { getDirectoryHandle: async () => directory, getFileHandle: async () => file };
  return directory;
}

test('opening file storage reports private-mode and missing write support as storage unavailable', async () => {
  await withDirectory(async () => { throw new DOMException('Security error when calling GetDirectory', 'SecurityError'); }, async () => {
    await assert.rejects(openOpfsBlobs(), { code: 'STORAGE_UNAVAILABLE', message: /normal window/ });
  });
  await withDirectory(async () => fakeDirectory({}), async () => {
    await assert.rejects(openOpfsBlobs(), { code: 'STORAGE_UNAVAILABLE', message: /does not support writing/ });
  });
  const denied = { createWritable: async () => { throw new DOMException('Denied', 'SecurityError'); } };
  await withDirectory(async () => fakeDirectory(denied), async () => {
    await assert.rejects(openOpfsBlobs(), { code: 'STORAGE_UNAVAILABLE' });
  });
  let closed = false;
  const writable = { createWritable: async () => ({ close: async () => { closed = true; } }) };
  await withDirectory(async () => fakeDirectory(writable), async () => { await openOpfsBlobs(); });
  assert.ok(closed);
});

