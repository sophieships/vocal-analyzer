import assert from 'node:assert/strict';
import test from 'node:test';
import { IDBFactory } from 'fake-indexeddb';
import { memoryLocks } from './web-locks-fixture';
import {
  MemoryBlobs,
  asVersion3,
  report,
  rewriteArchive,
  saved,
  session,
  setup,
  restoredRecordings,
} from './browser-store-fixture';
import { openBrowserStore } from '../../web/app/storage/store';
import type { BrowserStore } from '../../web/app/storage/store';
import { request, transaction } from '../../web/app/storage/database';
import { practiceRecord } from './practice-record-fixture';
import { restoreArchive } from '../../web/app/storage/restore';

// ADR 0004: IndexedDB version 5 and the backup restore move a session's provenance from beside its
// report into the report's provenance block.
const MANIFEST = 'b'.repeat(64);
const APPLICATION = 'c'.repeat(64);
const INPUT = 'd'.repeat(64);
const MODELS = [{ id: 'speaker', version: 'LM', sha256: 'a'.repeat(64) }];
const legacyProvenance = {
  settings: {},
  config: { goal_profile: 'feminine_reference' },
  profile: {
    key: 'feminine_reference',
    target_bands: { pitch: { low: 165, high: 255 }, resonance: { low: 3400, high: 4200 } },
    target_directions: { pitch: 'higher', resonance: 'higher' },
    preferences: { schema_version: 2, target_overrides: { pitch: { low: 180, high: null } } },
  },
  runtime: { id: 'pyodide-0.29.5', version: MANIFEST },
  models: MODELS,
};
const stamped = {
  ...report,
  analysis: { ...report.analysis, analysis_method_version: { spread_hz: '4' } },
  analysis_settings: { goal_profile: 'feminine_reference' as const },
  runtime_sha256: APPLICATION,
};
const block = (input: string | null, rerun?: string) => ({
  method_versions: { spread_hz: '4' },
  analysis_settings: { goal_profile: 'feminine_reference' },
  input_sha256: input,
  stored_sha256: null,
  runtime: {
    kind: 'browser',
    runtime_id: 'pyodide-0.29.5',
    runtime_manifest_sha256: MANIFEST,
    application_sha256: APPLICATION,
  },
  profile: {
    key: 'feminine_reference',
    target_bands: { pitch: { low: 180, high: 255 }, resonance: { low: 3400, high: 4200 } },
    target_directions: { pitch: 'higher', resonance: 'higher' },
    overrides: { pitch: { low: 180, high: null } },
  },
  ...(rerun ? { rerun_of: rerun } : {}),
});
const row = (id: string, result: object, provenance: object) => ({
  session: { ...session(id), has_audio: false, result },
  audioId: null,
  audioType: null,
  provenance,
});
const ALL_STORES = [
  'sessions',
  'session_summaries',
  'jobs',
  'tombstones',
  'practice_tombstones',
  'preferences',
  'settings',
  'models',
  'staging',
];
const open = (indexedDB: IDBFactory) =>
  openBrowserStore({ indexedDB, blobs: new MemoryBlobs(), channel: null, locks: memoryLocks() });

/** A database at an earlier or later version holding the given session rows. */
async function seed(
  indexedDB: IDBFactory,
  version: number,
  stores: string[],
  rows: Record<string, object>
) {
  const opening = indexedDB.open('vocal-analyzer', version);
  opening.onupgradeneeded = () => {
    for (const name of stores) opening.result.createObjectStore(name);
    for (const [id, value] of Object.entries(rows))
      opening.transaction!.objectStore('sessions').put(value, id);
  };
  await new Promise<void>((resolve, reject) => {
    opening.onsuccess = () => {
      opening.result.close();
      resolve();
    };
    opening.onerror = () => reject(opening.error);
  });
}

/** The database's version and session rows, read without upgrading it. */
async function stored(
  indexedDB: IDBFactory
): Promise<{ version: number; rows: Record<string, Record<string, unknown>> }> {
  const opening = indexedDB.open('vocal-analyzer');
  const db = await new Promise<IDBDatabase>((resolve, reject) => {
    opening.onsuccess = () => resolve(opening.result);
    opening.onerror = () => reject(opening.error);
  });
  const sessions = db.transaction('sessions').objectStore('sessions');
  const [keys, values] = await Promise.all([
    request(sessions.getAllKeys()),
    request(sessions.getAll()),
  ]);
  db.close();
  return {
    version: db.version,
    rows: Object.fromEntries(keys.map((key, index) => [String(key), values[index]])),
  };
}

/** Writes session rows as an earlier build of version 5 left them. */
async function put(store: BrowserStore, rows: Record<string, object>) {
  await transaction(store.database, ['sessions'], 'readwrite', async (tx) => {
    for (const [id, value] of Object.entries(rows))
      await request(tx.objectStore('sessions').put(value, id));
  });
}

async function sessionRows(store: BrowserStore): Promise<Record<string, unknown>[]> {
  return transaction(store.database, ['sessions'], 'readonly', async (tx: IDBTransaction) =>
    request(tx.objectStore('sessions').getAll())
  );
}

test('the version 5 upgrade moves each version 4 session provenance into its report', async () => {
  const indexedDB = new IDBFactory();
  await seed(indexedDB, 4, ALL_STORES, {
    hashed: row('hashed', stamped, {
      ...legacyProvenance,
      input_sha256: INPUT,
      stored_sha256: null,
      rerun_of: 'first',
    }),
    plain: row('plain', stamped, legacyProvenance),
  });
  const store = await open(indexedDB);
  assert.deepEqual((await store.getSession('hashed')).result?.provenance, block(INPUT, 'first'));
  assert.deepEqual((await store.getSession('plain')).result?.provenance, block(null));
  store.close();
  const { rows } = await stored(indexedDB);
  for (const id of ['hashed', 'plain']) {
    assert.deepEqual(Object.keys(rows[id]).sort(), ['audioId', 'audioType', 'models', 'session']);
    assert.deepEqual(rows[id].models, MODELS);
  }
});

test('the version 5 upgrade gives every field of a report stamped with one global version that version', async () => {
  const indexedDB = new IDBFactory();
  const segment = (start: number) => ({
    start_time: start,
    end_time: start + 0.2,
    duration: 0.2,
    f1: 500,
    f2: 1500,
    f3: 2500,
    stability_score: 0.9,
    vowel_class: 'open',
  });
  const formants = {
    f1_median: 500,
    per_vowel: {
      aggregate: { f1_median: 500, f2_median: 1500, f3_median: 2500 },
      vowel_segments: [segment(0), segment(0.5)],
    },
  };
  const global = {
    ...stamped,
    analysis: { ...report.analysis, formants, analysis_method_version: '2' },
  };
  await seed(indexedDB, 4, ALL_STORES, { global: row('global', global, legacyProvenance) });
  const store = await open(indexedDB);
  const { result } = await store.getSession('global');
  assert.ok(result?.provenance);
  const { method_versions } = result.provenance;
  store.close();
  assert.equal(method_versions['formants.f1_median'], '2');
  assert.deepEqual(Object.keys(method_versions).sort(), [
    'audio_info.duration_seconds',
    'audio_info.file_path',
    'audio_info.num_channels',
    'audio_info.sample_rate',
    'formants.f1_median',
    'formants.per_vowel.aggregate.f1_median',
    'formants.per_vowel.aggregate.f2_median',
    'formants.per_vowel.aggregate.f3_median',
    'formants.per_vowel.vowel_segments.duration',
    'formants.per_vowel.vowel_segments.end_time',
    'formants.per_vowel.vowel_segments.f1',
    'formants.per_vowel.vowel_segments.f2',
    'formants.per_vowel.vowel_segments.f3',
    'formants.per_vowel.vowel_segments.stability_score',
    'formants.per_vowel.vowel_segments.start_time',
    'formants.per_vowel.vowel_segments.vowel_class',
    'harmonicity.mean_hnr_db',
    'pitch.max',
    'pitch.mean',
    'pitch.median',
    'pitch.min',
    'pitch.percentage_voiced',
    'pitch.range',
    'pitch.std_dev',
    'spectral_tilt',
  ]);
  assert.deepEqual(new Set(Object.values(method_versions)), new Set(['2']));
});

test('the version 5 upgrade keeps a provenance object it cannot turn into a block beside the report', async () => {
  const indexedDB = new IDBFactory();
  const unreadable = { ...legacyProvenance, runtime: { id: 'pyodide-0.29.5' } };
  await seed(indexedDB, 4, ALL_STORES, {
    // Saved before reports carried their application hash (2026-09-23).
    early: row('early', report, legacyProvenance),
    // Passes the provenance validator, but has no target bands to build the block from.
    bare: row('bare', stamped, { ...legacyProvenance, profile: {} }),
    // Its settings name a setting the current report schema no longer has.
    retired: row(
      'retired',
      {
        ...stamped,
        analysis_settings: { goal_profile: 'feminine_reference', retired_setting: true },
      },
      legacyProvenance
    ),
    unreadable: row('unreadable', stamped, unreadable),
  });
  const store = await open(indexedDB);
  store.close();
  const { rows } = await stored(indexedDB);
  for (const id of ['early', 'bare', 'retired', 'unreadable']) {
    assert.equal(
      (rows[id].session as { result: { provenance?: unknown } }).result.provenance,
      undefined
    );
  }
  assert.deepEqual(rows.early.provenance, legacyProvenance);
  assert.deepEqual(rows.early.models, MODELS);
  assert.deepEqual(rows.bare.provenance, { ...legacyProvenance, profile: {} });
  assert.deepEqual(rows.retired.provenance, legacyProvenance);
  assert.deepEqual(rows.unreadable.provenance, unreadable);
  assert.deepEqual(rows.unreadable.models, []);
});

test('a version 1 or version 2 database upgrades to version 6 with its provenance in the report', async () => {
  for (const version of [1, 2]) {
    const indexedDB = new IDBFactory();
    const { audioType, ...v1 } = row('old', stamped, legacyProvenance);
    await seed(indexedDB, version, ['sessions', 'jobs'], {
      old: version === 1 ? v1 : { ...v1, audioType },
    });
    const store = await open(indexedDB);
    assert.deepEqual((await store.getSession('old')).result?.provenance, block(null));
    assert.deepEqual(
      (await store.listSessionSummaries()).map((row) => row.summary.id),
      ['old']
    );
    store.close();
    const { version: upgraded, rows } = await stored(indexedDB);
    assert.equal(upgraded, 6);
    assert.deepEqual(Object.keys(rows.old).sort(), ['audioId', 'audioType', 'models', 'session']);
    assert.equal(rows.old.audioType, null);
    assert.deepEqual(rows.old.models, MODELS);
  }
});

test('an interrupted version 5 upgrade leaves version 4 and its rows, and the next open upgrades', async (t) => {
  const indexedDB = new IDBFactory();
  const original = row('one', stamped, legacyProvenance);
  await seed(indexedDB, 4, ALL_STORES, { one: original });
  // The tab closes after the upgrade has queued its rewrites, before they commit.
  const openDatabase = indexedDB.open.bind(indexedDB);
  const closing = t.mock.method(indexedDB, 'open', (name: string, version?: number) => {
    const opening = openDatabase(name, version);
    queueMicrotask(() =>
      opening.addEventListener('upgradeneeded', () => opening.transaction!.abort())
    );
    return opening;
  });
  await assert.rejects(open(indexedDB), { name: 'AbortError' });
  closing.mock.restore();
  assert.deepEqual(await stored(indexedDB), { version: 4, rows: { one: original } });
  const store = await open(indexedDB);
  assert.deepEqual((await store.getSession('one')).result?.provenance, block(null));
  store.close();
});

test('a database a newer build upgraded past version 6 is refused and keeps its version and rows', async () => {
  const indexedDB = new IDBFactory();
  await seed(indexedDB, 7, ['sessions'], { kept: { newer: true } });
  await assert.rejects(open(indexedDB), {
    code: 'STORAGE_NEWER',
    message: 'This page is older than your saved data. Reload to get the current version.',
  });
  assert.deepEqual(await stored(indexedDB), { version: 7, rows: { kept: { newer: true } } });
});

test('a version 4 database upgrades to version 6 with provenance moved and every analysis indexed by record', async () => {
  const indexedDB = new IDBFactory();
  const opening = indexedDB.open('vocal-analyzer', 4);
  opening.onupgradeneeded = () => {
    for (const name of ALL_STORES) opening.result.createObjectStore(name);
    const tx = opening.transaction!;
    tx.objectStore('sessions').put(row('tagged', stamped, legacyProvenance), 'tagged');
    tx.objectStore('sessions').put(row('named', stamped, legacyProvenance), 'named');
    tx.objectStore('jobs').put(
      {
        job: {
          id: 'tagged',
          status: 'done',
          created_at: '2026-10-01T00:00:00Z',
          input: { record_id: 'take-a' },
        },
        generation: 0,
        owner: null,
        leaseUntil: 0,
        audioId: null,
        audioType: null,
        provenance: legacyProvenance,
      },
      'tagged'
    );
    tx.objectStore('settings').put(
      { ...practiceRecord('take-b'), session_id: 'named' },
      'practice-record:take-b'
    );
  };
  await new Promise<void>((resolve, reject) => {
    opening.onsuccess = () => {
      opening.result.close();
      resolve();
    };
    opening.onerror = () => reject(opening.error);
  });
  (await open(indexedDB)).close();
  const upgraded = await stored(indexedDB);
  assert.equal(upgraded.version, 6);
  for (const [id, recordId] of [
    ['tagged', 'take-a'],
    ['named', 'take-b'],
  ]) {
    const current = upgraded.rows[id];
    assert.deepEqual(Object.keys(current).sort(), [
      'audioId',
      'audioType',
      'models',
      'recordId',
      'session',
    ]);
    assert.deepEqual(
      (current.session as { result: { provenance?: unknown } }).result.provenance,
      block(null)
    );
    assert.deepEqual(current.models, MODELS);
    assert.equal(current.recordId, recordId);
  }
  const store = await open(indexedDB);
  const indexed = await transaction(store.database, ['jobs', 'sessions'], 'readonly', async (tx) =>
    Promise.all([
      request(tx.objectStore('jobs').index('record_id').getAllKeys('take-a')),
      request(tx.objectStore('sessions').index('record_id').getAllKeys('take-a')),
      request(tx.objectStore('sessions').index('record_id').getAllKeys('take-b')),
    ])
  );
  assert.deepEqual(indexed, [['tagged'], ['tagged'], ['named']]);
  store.close();
  // Opening a version 6 database again changes nothing.
  assert.deepEqual(await stored(indexedDB), upgraded);
});

test('a backup whose session rows keep provenance beside the report imports into the report block', async () => {
  const source = await setup();
  await saved(source.store);
  // Version 3 and earlier carried the report inline, beside which a provenance object sat.
  const archive = await rewriteArchive(
    await asVersion3(await source.store.exportArchive()),
    (manifest) => {
      const [saved] = manifest.sessions;
      delete saved.models;
      saved.session.result = stamped;
      saved.provenance = {
        ...legacyProvenance,
        input_sha256: INPUT,
        stored_sha256: null,
        rerun_of: 'first',
      };
    }
  );
  const target = await setup();
  assert.deepEqual(await restoredRecordings(target.store, archive), { added: 1, skipped: 0 });
  assert.deepEqual(
    (await target.store.getSession('one')).result?.provenance,
    block(INPUT, 'first')
  );
  assert.deepEqual((await target.store.getSessionRecord('one')).models, MODELS);
  source.store.close();
  target.store.close();
});

test('a backup session row with malformed provenance is rejected', async () => {
  const source = await setup();
  await saved(source.store);
  const archive = await rewriteArchive(await source.store.exportArchive(), (manifest) => {
    delete manifest.sessions[0].models;
    manifest.sessions[0].provenance = { ...legacyProvenance, input_sha256: 'not-a-hash' };
  });
  const target = await setup();
  await assert.rejects(restoreArchive(target.store, archive), { code: 'PROVENANCE_INVALID' });
  source.store.close();
  target.store.close();
});

test('a version 3 backup restores the report block, its models and the session it reruns', async () => {
  const source = await setup();
  const result = { ...stamped, provenance: block(INPUT, 'first') };
  await put(source.store, {
    one: {
      session: { ...session('one'), has_audio: false, result },
      audioId: null,
      audioType: null,
      models: MODELS,
    },
  });
  const archive = await asVersion3(await source.store.exportArchive());
  const target = await setup();
  assert.deepEqual(await restoredRecordings(target.store, archive), { added: 1, skipped: 0 });
  const record = await target.store.getSessionRecord('one');
  assert.deepEqual(record.models, MODELS);
  assert.deepEqual(record.session.result?.provenance, block(INPUT, 'first'));
  source.store.close();
  target.store.close();
});

test('a backup carries a provenance object this build could not convert, and the import keeps it', async () => {
  const source = await setup();
  await put(source.store, { early: { ...row('early', report, legacyProvenance), models: MODELS } });
  const target = await setup();
  assert.deepEqual(await restoredRecordings(target.store, await source.store.exportArchive()), {
    added: 1,
    skipped: 0,
  });
  const [restored] = await sessionRows(target.store);
  assert.deepEqual(restored.provenance, legacyProvenance);
  assert.deepEqual(restored.models, MODELS);
  source.store.close();
  target.store.close();
});

test('session rows with malformed or missing models export and import with none', async () => {
  const source = await setup();
  const plain = (id: string) => ({
    session: { ...session(id), has_audio: false },
    audioId: null,
    audioType: null,
  });
  await put(source.store, {
    damaged: { ...plain('damaged'), models: [{ id: 'x', version: 'v', sha256: 'short' }] },
    bare: plain('bare'),
  });
  const target = await setup();
  assert.deepEqual(await restoredRecordings(target.store, await source.store.exportArchive()), {
    added: 2,
    skipped: 0,
  });
  assert.deepEqual((await target.store.getSessionRecord('damaged')).models, []);
  assert.deepEqual((await target.store.getSessionRecord('bare')).models, []);
  source.store.close();
  target.store.close();
});
