import assert from 'node:assert/strict';
import test from 'node:test';
import { IDBFactory } from 'fake-indexeddb';
import { memoryLocks } from './web-locks-fixture';
import { MemoryBlobs, report, rewriteArchive, saved, session, setup } from './browser-store-fixture';
import { openBrowserStore } from '../../web/app/storage/store';
import { request, transaction } from '../../web/app/storage/database';

// ADR 0004: IndexedDB version 5 and the backup importer move a session's provenance from beside its
// report into the report's provenance block.
const MANIFEST = 'b'.repeat(64);
const APPLICATION = 'c'.repeat(64);
const INPUT = 'd'.repeat(64);
const MODELS = [{ id: 'speaker', version: 'LM', sha256: 'a'.repeat(64) }];
const legacyProvenance = {
  settings: {}, config: { goal_profile: 'feminine_reference' },
  profile: {
    key: 'feminine_reference', target_bands: { pitch: { low: 165, high: 255 }, resonance: { low: 3400, high: 4200 } },
    target_directions: { pitch: 'higher', resonance: 'higher' },
    preferences: { schema_version: 2, target_overrides: { pitch: { low: 180, high: null } } },
  },
  runtime: { id: 'pyodide-0.29.5', version: MANIFEST },
  models: MODELS,
};
const stamped = {
  ...report, analysis: { ...report.analysis, analysis_method_version: { spread_hz: '4' } },
  analysis_settings: { goal_profile: 'feminine_reference' as const }, runtime_sha256: APPLICATION,
};
const block = (input: string | null, rerun?: string) => ({
  method_versions: { spread_hz: '4' },
  analysis_settings: { goal_profile: 'feminine_reference' },
  input_sha256: input,
  stored_sha256: null,
  runtime: { kind: 'browser', runtime_id: 'pyodide-0.29.5', runtime_manifest_sha256: MANIFEST, application_sha256: APPLICATION },
  profile: {
    key: 'feminine_reference',
    target_bands: { pitch: { low: 180, high: 255 }, resonance: { low: 3400, high: 4200 } },
    target_directions: { pitch: 'higher', resonance: 'higher' },
    overrides: { pitch: { low: 180, high: null } },
  },
  ...(rerun ? { rerun_of: rerun } : {}),
});
const row = (id: string, result: object, provenance: object) =>
  ({ session: { ...session(id), has_audio: false, result }, audioId: null, audioType: null, provenance });

test('the version 5 upgrade moves each version 4 session provenance into its report', async () => {
  const indexedDB = new IDBFactory();
  const v4 = indexedDB.open('vocal-analyzer', 4);
  v4.onupgradeneeded = () => {
    for (const name of ['sessions', 'session_summaries', 'jobs', 'tombstones', 'practice_tombstones', 'preferences', 'settings', 'models', 'staging']) {
      v4.result.createObjectStore(name);
    }
    const sessions = v4.transaction!.objectStore('sessions');
    sessions.put(row('hashed', stamped, { ...legacyProvenance, input_sha256: INPUT, stored_sha256: null, rerun_of: 'first' }), 'hashed');
    sessions.put(row('plain', stamped, legacyProvenance), 'plain');
    sessions.put(row('early', report, legacyProvenance), 'early');
  };
  await new Promise<void>((resolve, reject) => {
    v4.onsuccess = () => { v4.result.close(); resolve(); };
    v4.onerror = () => reject(v4.error);
  });
  const store = await openBrowserStore({ indexedDB, blobs: new MemoryBlobs(), channel: null, locks: memoryLocks() });
  assert.deepEqual((await store.getSession('hashed')).result.provenance, block(INPUT, 'first'));
  assert.deepEqual((await store.getSession('plain')).result.provenance, block(null));
  // A report stored before it carried its application hash cannot form the block.
  assert.equal((await store.getSession('early')).result.provenance, undefined);
  const rows = await transaction(store.database, ['sessions'], 'readonly', async tx => request<Array<Record<string, unknown>>>(tx.objectStore('sessions').getAll()));
  for (const stored of rows) {
    assert.deepEqual(Object.keys(stored).sort(), ['audioId', 'audioType', 'models', 'session']);
    assert.deepEqual(stored.models, MODELS);
  }
  store.close();
});

test('a backup whose session rows keep provenance beside the report imports into the report block', async () => {
  const source = await setup();
  await saved(source.store);
  const archive = await rewriteArchive(await source.store.exportArchive(), manifest => {
    const [saved] = manifest.sessions;
    delete saved.models;
    saved.session.result = stamped;
    saved.provenance = { ...legacyProvenance, input_sha256: INPUT, stored_sha256: null };
  });
  const target = await setup();
  assert.deepEqual(await target.store.importArchive(archive), { imported: 1, skipped: 0 });
  assert.deepEqual((await target.store.getSession('one')).result.provenance, block(INPUT));
  assert.deepEqual((await target.store.getSessionRecord('one')).models, MODELS);
  source.store.close(); target.store.close();
});

test('a backup session row with malformed provenance is rejected', async () => {
  const source = await setup();
  await saved(source.store);
  const archive = await rewriteArchive(await source.store.exportArchive(), manifest => {
    delete manifest.sessions[0].models;
    manifest.sessions[0].provenance = { ...legacyProvenance, input_sha256: 'not-a-hash' };
  });
  const target = await setup();
  await assert.rejects(target.store.importArchive(archive), { code: 'PROVENANCE_INVALID' });
  source.store.close(); target.store.close();
});

test('a database a newer build upgraded past version 5 is refused and keeps its version and rows', async () => {
  const indexedDB = new IDBFactory();
  const v6 = indexedDB.open('vocal-analyzer', 6);
  v6.onupgradeneeded = () => { v6.result.createObjectStore('sessions').put({ newer: true }, 'kept'); };
  await new Promise<void>((resolve, reject) => {
    v6.onsuccess = () => { v6.result.close(); resolve(); };
    v6.onerror = () => reject(v6.error);
  });
  await assert.rejects(openBrowserStore({ indexedDB, blobs: new MemoryBlobs(), channel: null, locks: memoryLocks() }),
    { code: 'STORAGE_NEWER', message: 'This page is older than your saved data. Reload to get the current version.' });
  const reopened = indexedDB.open('vocal-analyzer');
  const db = await new Promise<IDBDatabase>((resolve, reject) => {
    reopened.onsuccess = () => resolve(reopened.result);
    reopened.onerror = () => reject(reopened.error);
  });
  assert.equal(db.version, 6);
  assert.deepEqual(await request(db.transaction('sessions').objectStore('sessions').get('kept')), { newer: true });
  db.close();
});
