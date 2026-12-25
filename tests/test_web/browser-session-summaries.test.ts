import assert from 'node:assert/strict';
import test from 'node:test';
import { IDBFactory, IDBObjectStore } from 'fake-indexeddb';
import { memoryLocks } from './web-locks-fixture';
import { MemoryBlobs, provenance, report, saved, setup } from './browser-store-fixture';
import { openBrowserStore } from '../../web/app/storage/store';
import { request, transaction } from '../../web/app/storage/database';
import { validate } from '../../web/app/application/contracts';
import { restoreArchive } from '../../web/app/storage/restore';

const headlinedSession = (id: string, timestamp: string, f0: number) => ({
  id,
  filename: `${id}.wav`,
  label: null,
  timestamp,
  has_audio: true,
  result: validate('AnalysisReport', {
    ...report,
    method_versions: { f0: 'praat-1' },
    metrics: [
      { key: 'f0', label: 'Pitch', category: 'primary', value: f0 },
      { key: 'formant_dispersion', label: 'Resonance', category: 'primary', value: 1100 },
      { key: 'pitch_expressiveness', label: 'Expressiveness', category: 'secondary', value: null },
      { key: 'hnr', label: 'Clarity', category: 'secondary', value: 18 },
    ],
  }),
});
const listedSummary = (id: string, timestamp: string, f0: number) => ({
  id,
  filename: `${id}.wav`,
  label: null,
  timestamp,
  has_audio: true,
  has_analysis: true,
  record_id: null,
  duration_seconds: 1,
  headlines: { f0, formant_dispersion: 1100 },
  method_versions: { f0: 'praat-1' },
});

test('version-two databases gain a summary for every saved session', async () => {
  const indexedDB = new IDBFactory();
  const legacy = indexedDB.open('vocal-analyzer', 2);
  legacy.onupgradeneeded = () => {
    for (const name of [
      'sessions',
      'jobs',
      'tombstones',
      'preferences',
      'settings',
      'models',
      'staging',
    ])
      legacy.result.createObjectStore(name);
    const sessions = legacy.transaction!.objectStore('sessions');
    sessions.put(
      {
        session: headlinedSession('early', '2026-09-20T00:00:00Z', 180),
        audioId: null,
        audioType: null,
        provenance,
      },
      'early'
    );
    sessions.put(
      {
        session: headlinedSession('late', '2026-09-21T00:00:00Z', 210),
        audioId: null,
        audioType: null,
        provenance,
      },
      'late'
    );
  };
  await new Promise<void>((resolve, reject) => {
    legacy.onsuccess = () => {
      legacy.result.close();
      resolve();
    };
    legacy.onerror = () => reject(legacy.error);
  });
  const store = await openBrowserStore({
    indexedDB,
    blobs: new MemoryBlobs(),
    channel: null,
    locks: memoryLocks(),
  });
  const summaries = await store.listSessionSummaries();
  assert.deepEqual(
    summaries.map((row) => row.summary),
    [
      listedSummary('late', '2026-09-21T00:00:00Z', 210),
      listedSummary('early', '2026-09-20T00:00:00Z', 180),
    ]
  );
  assert.equal(summaries[0].analysis?.pitch.median, 200);
  store.close();
});

test('a version-two row that cannot be summarized does not block the upgrade and stays listed', async () => {
  const indexedDB = new IDBFactory();
  const legacy = indexedDB.open('vocal-analyzer', 2);
  legacy.onupgradeneeded = () => {
    for (const name of [
      'sessions',
      'jobs',
      'tombstones',
      'preferences',
      'settings',
      'models',
      'staging',
    ])
      legacy.result.createObjectStore(name);
    const sessions = legacy.transaction!.objectStore('sessions');
    sessions.put(
      {
        session: headlinedSession('good', '2026-09-21T00:00:00Z', 210),
        audioId: null,
        audioType: null,
        provenance,
      },
      'good'
    );
    sessions.put(
      {
        session: {
          id: 'broken',
          filename: 'broken.wav',
          label: 'Warm-up',
          timestamp: '2026-09-20T00:00:00Z',
        },
        audioId: null,
        audioType: null,
        provenance,
      },
      'broken'
    );
  };
  await new Promise<void>((resolve, reject) => {
    legacy.onsuccess = () => {
      legacy.result.close();
      resolve();
    };
    legacy.onerror = () => reject(legacy.error);
  });
  const store = await openBrowserStore({
    indexedDB,
    blobs: new MemoryBlobs(),
    channel: null,
    locks: memoryLocks(),
  });
  const written = await transaction(store.database, ['session_summaries'], 'readonly', async (tx) =>
    request(tx.objectStore('session_summaries').getAllKeys())
  );
  assert.deepEqual(written, ['good']);
  const summaries = await store.listSessionSummaries();
  assert.deepEqual(
    summaries.map((row) => row.summary),
    [
      listedSummary('good', '2026-09-21T00:00:00Z', 210),
      {
        id: 'broken',
        filename: 'broken.wav',
        label: 'Warm-up',
        timestamp: '2026-09-20T00:00:00Z',
        record_id: null,
      },
    ]
  );
  assert.equal(summaries[0].analysis!.pitch.median, 200);
  assert.equal(summaries[1].analysis, null);
  await assert.rejects(store.getSession('broken'), { code: 'CONTRACT_INVALID' });
  store.close();
});

for (const version of [1, 2]) {
  test(`a null session row in a version-${version} database does not block startup and stays listed for deletion`, async () => {
    const indexedDB = new IDBFactory();
    const legacy = indexedDB.open('vocal-analyzer', version);
    legacy.onupgradeneeded = () => {
      for (const name of [
        'sessions',
        'jobs',
        'tombstones',
        'preferences',
        'settings',
        'models',
        'staging',
      ])
        legacy.result.createObjectStore(name);
      const sessions = legacy.transaction!.objectStore('sessions');
      sessions.put(
        {
          session: headlinedSession('good', '2026-09-21T00:00:00Z', 210),
          audioId: null,
          audioType: null,
          provenance,
        },
        'good'
      );
      sessions.put(null, 'empty');
    };
    await new Promise<void>((resolve, reject) => {
      legacy.onsuccess = () => {
        legacy.result.close();
        resolve();
      };
      legacy.onerror = () => reject(legacy.error);
    });
    const store = await openBrowserStore({
      indexedDB,
      blobs: new MemoryBlobs(),
      channel: null,
      locks: memoryLocks(),
    });
    assert.deepEqual(
      (await store.listSessionSummaries()).map((row) => row.summary),
      [
        listedSummary('good', '2026-09-21T00:00:00Z', 210),
        { id: 'empty', filename: null, label: null, timestamp: '', record_id: null },
      ]
    );
    await assert.rejects(store.exportArchive(['empty']), { code: 'NOT_FOUND' });
    await store.deleteSession('empty');
    assert.deepEqual(await store.listSessionIds(), ['good']);
    store.close();
  });
}

test('a summary repair that fails for lack of space still lists every session and is retried on the next list', async (t) => {
  const { store } = await setup();
  for (const [id, f0] of [
    ['older', 180],
    ['newer', 190],
  ] as const) {
    await store.createJob({ id, status: 'queued' }, new Blob(['recording']), provenance);
    const claim = await store.claimJob(id, 'tab-a');
    assert.ok(claim);
    await store.completeJob(
      id,
      claim.generation,
      'tab-a',
      headlinedSession(id, '2026-09-22T00:00:00Z', f0)
    );
  }
  await transaction(store.database, ['session_summaries'], 'readwrite', async (tx) => {
    const summaries = tx.objectStore('session_summaries');
    const older = await request(summaries.get('older'));
    assert.ok(older);
    await request(
      summaries.put(
        { ...older, summary: { ...older.summary, headlines: { f0: 1 } }, headlineKeys: ['f0'] },
        'older'
      )
    );
  });
  const originalPut = IDBObjectStore.prototype.put;
  const put = t.mock.method(
    IDBObjectStore.prototype,
    'put',
    function (this: IDBObjectStore, ...args: Parameters<IDBObjectStore['put']>) {
      if (this.name === 'session_summaries') throw new DOMException('Full', 'QuotaExceededError');
      return originalPut.apply(this, args);
    }
  );
  assert.deepEqual(
    (await store.listSessionSummaries()).map((row) => row.summary),
    [
      listedSummary('newer', '2026-09-22T00:00:00Z', 190),
      listedSummary('older', '2026-09-22T00:00:00Z', 180),
    ]
  );
  const kept = await transaction(store.database, ['session_summaries'], 'readonly', async (tx) =>
    request(tx.objectStore('session_summaries').get('older'))
  );
  assert.ok(kept);
  assert.deepEqual(kept.headlineKeys, ['f0']);
  put.mock.restore();
  assert.deepEqual(
    (await store.listSessionSummaries()).map((row) => row.summary.id),
    ['newer', 'older']
  );
  const repaired = await transaction(
    store.database,
    ['session_summaries'],
    'readonly',
    async (tx) => request(tx.objectStore('session_summaries').get('older'))
  );
  assert.ok(repaired);
  assert.deepEqual(repaired.summary, listedSummary('older', '2026-09-22T00:00:00Z', 180));
  store.close();
});

test('summaries computed for other headline keys are rebuilt when listed', async () => {
  const { store } = await setup();
  for (const [id, f0] of [
    ['older', 180],
    ['unversioned', 190],
  ] as const) {
    await store.createJob({ id, status: 'queued' }, new Blob(['recording']), provenance);
    const claim = await store.claimJob(id, 'tab-a');
    assert.ok(claim);
    await store.completeJob(
      id,
      claim.generation,
      'tab-a',
      headlinedSession(id, '2026-09-22T00:00:00Z', f0)
    );
  }
  await transaction(store.database, ['session_summaries'], 'readwrite', async (tx) => {
    const summaries = tx.objectStore('session_summaries');
    const older = await request(summaries.get('older'));
    assert.ok(older);
    await request(
      summaries.put(
        { ...older, summary: { ...older.summary, headlines: { f0: 1 } }, headlineKeys: ['f0'] },
        'older'
      )
    );
    const unversionedRow = await request(summaries.get('unversioned'));
    assert.ok(unversionedRow);
    const { headlineKeys: _, ...unversioned } = unversionedRow;
    await request(
      summaries.put(
        { ...unversioned, summary: { ...unversioned.summary, headlines: {} } },
        'unversioned'
      )
    );
  });
  assert.deepEqual(
    (await store.listSessionSummaries()).map((row) => row.summary),
    [
      listedSummary('older', '2026-09-22T00:00:00Z', 180),
      listedSummary('unversioned', '2026-09-22T00:00:00Z', 190),
    ]
  );
  store.close();
});

test('completion and import write session summaries and deletion removes them', async () => {
  const { store } = await setup();
  await store.createJob(
    { id: 'one', status: 'queued', input: { record_id: '80ae8cc1-efab-46c9-bd1e-65c926404ed0' } },
    new Blob(['recording'], { type: 'audio/wav' }),
    provenance
  );
  const claim = await store.claimJob('one', 'tab-a');
  assert.ok(claim);
  await store.completeJob(
    'one',
    claim.generation,
    'tab-a',
    headlinedSession('one', '2026-09-22T00:00:00Z', 190)
  );
  assert.deepEqual(
    (await store.listSessionSummaries()).map((row) => row.summary),
    [
      {
        ...listedSummary('one', '2026-09-22T00:00:00Z', 190),
        record_id: '80ae8cc1-efab-46c9-bd1e-65c926404ed0',
      },
    ]
  );
  const target = await setup();
  await restoreArchive(target.store, await store.exportArchive());
  assert.deepEqual(
    (await target.store.listSessionSummaries()).map((row) => row.summary),
    [
      {
        ...listedSummary('one', '2026-09-22T00:00:00Z', 190),
        record_id: '80ae8cc1-efab-46c9-bd1e-65c926404ed0',
      },
    ]
  );
  await store.deleteSession('one');
  assert.deepEqual(await store.listSessionSummaries(), []);
  assert.deepEqual(await store.listSessionIds(), []);
  assert.deepEqual(await target.store.listSessionIds(), ['one']);
  store.close();
  target.store.close();
});

test('listing sessions reads summaries, so a corrupt full report still lists', async () => {
  const { store } = await setup();
  await saved(store, 'one');
  await transaction(store.database, ['sessions'], 'readwrite', async (tx: IDBTransaction) => {
    const sessions = tx.objectStore('sessions');
    const row = await request(sessions.get('one'));
    row.session.result = new Blob([JSON.stringify({ ...report, timeline: 'corrupt' })], {
      type: 'application/json',
    });
    await request(sessions.put(row, 'one'));
  });
  await assert.rejects(store.getSession('one'), { code: 'CONTRACT_INVALID' });
  assert.deepEqual(
    (await store.listSessionSummaries()).map((row) => row.summary.id),
    ['one']
  );
  store.close();
});

test('an entry saved without an analysis lists by its identity with has_analysis false', async () => {
  const { store } = await setup();
  await store.createJob({ id: 'april', status: 'queued' }, new Blob(['recording']), provenance);
  const claim = await store.claimJob('april', 'tab-a');
  assert.ok(claim);
  await store.completeJob('april', claim.generation, 'tab-a', {
    id: 'april',
    filename: 'april.wav',
    label: null,
    timestamp: '2026-04-10T00:00:00Z',
    has_audio: true,
    result: null,
  });
  assert.deepEqual(
    (await store.listSessionSummaries()).map((row) => [row.summary, row.analysis]),
    [
      [
        {
          id: 'april',
          filename: 'april.wav',
          label: null,
          timestamp: '2026-04-10T00:00:00Z',
          has_audio: true,
          has_analysis: false,
          record_id: null,
        },
        null,
      ],
    ]
  );
  assert.equal((await store.getSession('april')).result, null);
  store.close();
});

test('a transient Blob read leaves a stale summary eligible for repair on the next listing', async (t) => {
  const { store } = await setup();
  t.after(() => store.close());
  await saved(store);
  const [healthy] = await store.listSessionSummaries();
  const stale = { ...healthy, headlineKeys: ['old'] };
  await transaction(store.database, ['session_summaries'], 'readwrite', async (tx) =>
    request(tx.objectStore('session_summaries').put(stale, 'one'))
  );
  const text = t.mock.method(Blob.prototype, 'text');
  text.mock.mockImplementationOnce(async () => {
    throw new DOMException('Temporarily unavailable', 'NotReadableError');
  });
  const [fallback] = await store.listSessionSummaries();
  assert.equal(fallback.summary.id, 'one');
  assert.equal(fallback.analysis, null);
  assert.deepEqual(await store.read('session_summaries', 'one'), stale);
  assert.deepEqual(await store.listSessionSummaries(), [healthy]);
  assert.equal(text.mock.callCount(), 2);
  assert.deepEqual(await store.read('session_summaries', 'one'), healthy);
});

test('legacy reports are summarized before the next full report is fetched', async (t) => {
  const { store } = await setup();
  t.after(() => store.close());
  await transaction(store.database, ['sessions'], 'readwrite', async (tx) => {
    for (const id of ['a', 'b', 'c']) {
      const session = headlinedSession(id, '2026-09-22T00:00:00Z', 190);
      await request(tx.objectStore('sessions').put({ session }, id));
    }
  });
  const trace: string[] = [];
  const get = IDBObjectStore.prototype.get;
  t.mock.method(IDBObjectStore.prototype, 'get', function (this: IDBObjectStore, key: IDBValidKey) {
    const read = get.call(this, key);
    if (this.name === 'sessions') {
      trace.push(`fetch ${key}`);
      read.addEventListener('success', () => {
        const result = read.result.session.result;
        const analysis = result.analysis;
        Object.defineProperty(result, 'analysis', {
          configurable: true,
          get() {
            trace.push(`summarize ${key}`);
            Object.defineProperty(result, 'analysis', { value: analysis });
            return analysis;
          },
        });
      });
    }
    return read;
  });
  const rows = await store.listSessionSummaries();
  assert.deepEqual(
    rows.map((row) => row.summary.headlines?.f0),
    [190, 190, 190]
  );
  assert.deepEqual(trace, [
    'fetch a',
    'summarize a',
    'fetch b',
    'summarize b',
    'fetch c',
    'summarize c',
  ]);
});

test('a summary that fails validation is rebuilt from its session and hides no other recording', async () => {
  const { store } = await setup();
  const damages = {
    empty: () => ({}),
    metric: (row: object) => ({ ...row, analysis: { pitch: 'high' } }),
    name: (row: { summary: object }) => ({ ...row, summary: { ...row.summary, filename: 7 } }),
  };
  for (const id of ['good', ...Object.keys(damages)]) await saved(store, id);
  const listed = await store.listSessionSummaries();
  assert.equal(listed.length, 4);
  const stored = (id: string) => store.read<{ summary: object }>('session_summaries', id);
  const session = await store.read('sessions', 'name');
  for (const [id, damage] of Object.entries(damages)) {
    const row = damage((await stored(id))!);
    await transaction(store.database, ['session_summaries'], 'readwrite', async (tx) =>
      request(tx.objectStore('session_summaries').put(row, id))
    );
  }
  assert.deepEqual(await store.listSessionSummaries(), listed);
  for (const row of listed) assert.deepEqual(await stored(row.summary.id), row);
  assert.deepEqual(await store.read('sessions', 'name'), session);
  store.close();
});

test('a session and summary from an older version, which have fewer fields, read as saved', async () => {
  const { store } = await setup();
  await saved(store, 'old');
  const [listed] = await store.listSessionSummaries();
  await transaction(store.database, ['sessions', 'session_summaries'], 'readwrite', async (tx) => {
    // The report inline, with no practice record, analysis time or edited transcript.
    await request(
      tx
        .objectStore('sessions')
        .put(
          {
            session: { ...headlinedSession('old', '2026-09-22T00:00:00Z', 190), result: report },
            audioId: null,
            audioType: null,
            models: [],
          },
          'old'
        )
    );
    const { record_id: _record, ...summary } = listed.summary;
    const { reading: _reading, ...row } = listed;
    await request(tx.objectStore('session_summaries').put({ ...row, summary }, 'old'));
  });
  assert.deepEqual(
    (await store.listSessionSummaries()).map((row) => [row.summary.id, row.summary.record_id]),
    [['old', null]]
  );
  assert.deepEqual((await store.getSession('old')).result, report);
  store.close();
});
