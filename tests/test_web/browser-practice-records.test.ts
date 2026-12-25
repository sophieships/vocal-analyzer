import assert from 'node:assert/strict';
import test from 'node:test';
import { IDBFactory } from 'fake-indexeddb';
import takeContext from '../fixtures/web/take_context.json';
import storedWithRetentionCount from '../fixtures/web/practice-record-retention-count.json';
import {
  malformedPracticeDetails,
  practiceRecord,
  unreadablePracticeDetails,
} from './practice-record-fixture';
import { MemoryBlobs, rewriteArchive, setup } from './browser-store-fixture';
import { openBrowserStore } from '../../web/app/storage/store';
import { ApplicationError, validate } from '../../web/app/application/contracts';
import { createHttpApplication } from '../../web/app/application/http';
import { request, transaction } from '../../web/app/storage/database';
import { STORE_NAMES } from '../../web/app/storage/types';
import { restoreArchive } from '../../web/app/storage/restore';

const provenance = {
  settings: {},
  config: {},
  profile: {},
  runtime: { id: 'test', version: '1' },
  models: [],
};

test('a record lists the analysis made for its id as its session, and a new one once that is deleted', async () => {
  const { store } = await setup();
  await store.createJob(
    { id: 'first', status: 'held', input: { record_id: 'take' } },
    new Blob(['a']),
    provenance
  );
  await store.createJob({ id: 'upload', status: 'held', input: {} }, new Blob(['a']), provenance);
  const created = await store.createPracticeRecord(
    validate('PracticeRecord', practiceRecord('take'))
  );
  assert.equal(created.session_id, 'first');
  await store.deleteSession('first');
  assert.deepEqual(
    (await store.listPracticeRecords()).map((row) => [row.id, row.session_id]),
    [['take', null]]
  );
  await store.createJob(
    { id: 'second', status: 'held', input: { record_id: 'take' } },
    new Blob(['a']),
    provenance
  );
  assert.deepEqual(
    (await store.listPracticeRecords()).map((row) => [row.id, row.session_id]),
    [['take', 'second']]
  );
  store.close();
});

test("version 6 gives the analysis an older record names, and its session, that record's id", async () => {
  const indexedDB = new IDBFactory();
  const legacy = indexedDB.open('vocal-analyzer', 5);
  legacy.onupgradeneeded = () => {
    for (const name of STORE_NAMES) legacy.result.createObjectStore(name);
    const tx = legacy.transaction!;
    tx.objectStore('settings').put(
      { ...practiceRecord('older'), session_id: 'named' },
      'practice-record:older'
    );
    tx.objectStore('settings').put(
      { ...practiceRecord('kept'), session_id: 'tagged' },
      'practice-record:kept'
    );
    const job = (id: string, input: object) => ({
      job: { id, status: 'done', created_at: '2026-10-01T00:00:00Z', input },
      generation: 0,
      owner: null,
      leaseUntil: 0,
      audioId: null,
      audioType: null,
      provenance,
    });
    tx.objectStore('jobs').put(job('named', {}), 'named');
    tx.objectStore('jobs').put(job('tagged', { record_id: 'newer' }), 'tagged');
    tx.objectStore('sessions').put(
      {
        session: { id: 'named', timestamp: '2026-10-01T00:00:00Z' },
        audioId: null,
        audioType: null,
        models: [],
      },
      'named'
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
    locks: null,
  });
  assert.deepEqual(
    (await store.listPracticeRecords()).map((row) => [row.id, row.session_id]).sort(),
    [
      ['kept', null],
      ['older', 'named'],
    ]
  );
  assert.equal((await store.getJobRecord('tagged')).job.input!.record_id, 'newer');
  assert.equal((await store.read<{ recordId?: string }>('sessions', 'named'))!.recordId, 'older');
  store.close();
});

test('practice records use independent transactional keys across tabs and survive backup', async () => {
  const { store, options } = await setup();
  const other = await openBrowserStore(options);
  const record = {
    id: 'practice-one',
    timestamp: '2026-09-22T00:00:00Z',
    duration_seconds: 5,
    median_pitch_hz: 200,
    percent_in_target: null,
    target_low: null,
    target_high: null,
    feedback_mode: 'guide',
    self_rating: null,
    session_id: null,
    plan_id: null,
    exercise_id: null,
    stage_kind: null,
    exercise: null,
    exercise_adherence: null,
    median_dispersion_hz: null,
    dispersion_estimator: null,
  };
  await Promise.all([
    store.createPracticeRecord(validate('PracticeRecord', record)),
    other.createPracticeRecord(validate('PracticeRecord', { ...record, id: 'practice-two' })),
  ]);
  assert.equal((await store.listPracticeRecords()).length, 2);
  const target = await setup();
  await restoreArchive(target.store, await store.exportArchive());
  assert.deepEqual(await target.store.listPracticeRecords(), await store.listPracticeRecords());
  await other.deletePracticeRecord('practice-one');
  assert.deepEqual(
    (await store.listPracticeRecords()).map((row) => row.id),
    ['practice-two']
  );
  store.close();
  other.close();
  target.store.close();
});

test('offset units and unknown legacy context survive reopening and export/import', async () => {
  const { store, options } = await setup();
  await store.putSetting('practice-record:old', practiceRecord('old'));
  for (const unit of ['hz', 'cents'])
    await store.createPracticeRecord(
      validate('PracticeRecord', {
        ...practiceRecord(unit),
        median_offset: 10,
        error_unit: unit,
      })
    );
  store.close();
  const reopened = await openBrowserStore(options);
  const target = await setup();
  await restoreArchive(target.store, await reopened.exportArchive());
  for (const source of [reopened, target.store]) {
    const rows = await source.listPracticeRecords();
    assert.deepEqual(
      rows.map((row) => [row.id, row.median_offset, row.error_unit]),
      [
        ['cents', 10, 'cents'],
        ['hz', 10, 'hz'],
        ['old', null, null],
      ]
    );
    const old = rows[2];
    assert.equal(old.context, null);
    assert.equal(old.offset_iqr, null);
    assert.equal(old.scored_seconds, null);
    assert.equal(old.segment_scores, null);
    assert.equal(old.phrase_text, null);
    assert.equal(old.chain_vowel, null);
    assert.equal(old.chain_index, null);
    assert.equal(old.chain_step, null);
  }
  reopened.close();
  target.store.close();
});

test('practice writes reject nested nonfinite values without changing stored rows', async () => {
  const { store } = await setup();
  await store.createPracticeRecord(validate('PracticeRecord', practiceRecord('kept')));
  const context = { feedback: { extra: { start_s: NaN } } };
  await assert.rejects(
    store.createPracticeRecord({ ...practiceRecord('invalid'), context } as never),
    /finite/
  );
  assert.deepEqual(
    (await store.listPracticeRecords()).map((row) => [row.id, row.duration_seconds]),
    [['kept', 5]]
  );
  store.close();
});

for (const { name, fields } of malformedPracticeDetails)
  test(`practice import never writes ${name}`, async (t) => {
    t.mock.method(console, 'warn', () => {});
    const source = await setup();
    const target = await setup();
    await target.store.createPracticeRecord(validate('PracticeRecord', practiceRecord('kept')));
    const archive = await rewriteArchive(
      await source.store.exportArchive(),
      (manifest) => {
        manifest.settings.push({
          key: 'practice-record:invalid',
          value: { ...practiceRecord('invalid'), ...fields },
        });
      },
      (manifest) =>
        JSON.stringify(manifest, (_key, value) =>
          typeof value === 'number' && !Number.isFinite(value) ? 'NONFINITE' : value
        ).replaceAll('"NONFINITE"', '1e999')
    );
    // A number JSON cannot hold means the file itself is bad; any other damage costs only this record.
    if (name.includes('nonfinite'))
      await assert.rejects(restoreArchive(target.store, archive), { code: 'ARCHIVE_INVALID' });
    else {
      const { added, skipped } = await restoreArchive(target.store, archive);
      assert.deepEqual([added.practice_records, skipped.practice_records], [0, 1]);
    }
    const [kept] = await target.store.listPracticeRecords();
    assert.equal(kept.id, 'kept');
    assert.equal(kept.duration_seconds, 5);
    assert.equal((await target.store.listPracticeRecords()).length, 1);
    source.store.close();
    target.store.close();
  });

for (const { name, field, fields } of unreadablePracticeDetails)
  test(`practice import keeps ${name} as exported and lists it as empty`, async () => {
    const source = await setup();
    const row = { ...practiceRecord('unreadable'), ...fields };
    await source.store.putSetting('practice-record:unreadable', row);
    const target = await setup();
    const warn = console.warn;
    console.warn = () => {};
    try {
      await restoreArchive(target.store, await source.store.exportArchive());
    } finally {
      console.warn = warn;
    }
    const [listed] = await target.store.listPracticeRecords();
    assert.equal(listed.id, 'unreadable');
    assert.equal(listed[field as 'context' | 'segment_scores'], null);
    assert.deepEqual(await target.store.getSetting('practice-record:unreadable'), row);
    source.store.close();
    target.store.close();
  });

test('a practice row whose context this build cannot read survives export and import unchanged', async () => {
  const source = await setup();
  const later = {
    ...practiceRecord('later'),
    context: { ...takeContext, context_version: 'take-context-v2', chant: { level: 2 } },
  };
  await source.store.putSetting('practice-record:later', later);
  const target = await setup();
  const warnings: string[] = [];
  const warn = console.warn;
  console.warn = (...args: unknown[]) => {
    warnings.push(args.join(' '));
  };
  try {
    await restoreArchive(target.store, await source.store.exportArchive());
    assert.deepEqual(
      (await target.store.listPracticeRecords()).map((row) => [row.id, row.context]),
      [['later', null]]
    );
  } finally {
    console.warn = warn;
  }
  assert.deepEqual(await target.store.getSetting('practice-record:later'), later);
  assert.ok(
    warnings.some((line) => line.includes('later') && line.includes('context')),
    warnings.join('\n')
  );
  source.store.close();
  target.store.close();
});

test('a practice record stored with a retention count lists, exports and imports without it', async () => {
  const source = await setup();
  await source.store.putSetting(storedWithRetentionCount.key, storedWithRetentionCount.value);
  const listed = await source.store.listPracticeRecords();
  assert.deepEqual(
    listed.map((row) => [
      row.id,
      row.percent_in_target,
      row.self_rating,
      'retention_dropped_count' in row,
    ]),
    [['7ec0bd00-0000-4000-8000-0000000000aa', 61, 4, false]]
  );
  const target = await setup();
  await restoreArchive(target.store, await source.store.exportArchive());
  assert.deepEqual(
    (await target.store.listPracticeRecords()).map((row) => [
      row.id,
      'retention_dropped_count' in row,
    ]),
    [['7ec0bd00-0000-4000-8000-0000000000aa', false]]
  );
  source.store.close();
  target.store.close();
});

test('a record id sent again with the same take returns the stored row; with a different take it is refused', async () => {
  const { store } = await setup();
  const first = await store.createPracticeRecord(
    validate('PracticeRecord', { ...practiceRecord('stable'), median_pitch_hz: 200 })
  );
  const retry = await store.createPracticeRecord(
    validate('PracticeRecord', {
      ...practiceRecord('stable'),
      median_pitch_hz: 200,
      timestamp: '2026-10-19T00:00:05Z',
      session_id: null,
    })
  );
  assert.deepEqual(retry, first);
  await assert.rejects(
    store.createPracticeRecord(
      validate('PracticeRecord', { ...practiceRecord('stable'), median_pitch_hz: 180 })
    ),
    (error: unknown) =>
      error instanceof ApplicationError &&
      error.code === 'PRACTICE_RECORD_CONFLICT' &&
      error.status === 409 &&
      error.message.includes('stable')
  );
  assert.deepEqual(
    (await store.listPracticeRecords()).map((row) => [row.id, row.median_pitch_hz, row.timestamp]),
    [['stable', 200, '2026-10-19T00:00:00Z']]
  );
  store.close();
});

test('the HTTP client raises the browser store conflict code when the server answers 409', async () => {
  const server: typeof fetch = async () =>
    Response.json(
      {
        code: 'practice_record_conflict',
        message: 'Practice record stable already holds a different take.',
      },
      { status: 409 }
    );
  const app = createHttpApplication({
    fetch: server,
    origin: 'http://localhost:8642',
    authKey: () => null,
    authError: () => null,
    eventSource: () => new EventTarget() as EventSource,
    webSocket: () => {
      throw new Error('Unexpected socket');
    },
  });
  await assert.rejects(
    app.createPracticeRecord({
      duration_seconds: 5,
      record_id: '57ab1e00-0000-4000-8000-000000000001',
    }),
    (error: unknown) =>
      error instanceof ApplicationError &&
      error.code === 'PRACTICE_RECORD_CONFLICT' &&
      error.status === 409
  );
});

test('committed practice deletion survives reopen and import; delayed create is refused and a new ID saves', async () => {
  const { store, options } = await setup();
  await store.createPracticeRecord(validate('PracticeRecord', practiceRecord('deleted')));
  const backup = await store.exportArchive();
  await store.deletePracticeRecord('deleted');
  await assert.rejects(
    store.createPracticeRecord(validate('PracticeRecord', practiceRecord('deleted'))),
    { status: 409, code: 'practice_record_deleted' }
  );
  assert.equal((await store.listPracticeRecords()).length, 0);
  store.close();
  const reopened = await openBrowserStore(options);
  try {
    await restoreArchive(reopened, backup, { duplicates: 'skip' });
    await assert.rejects(
      reopened.createPracticeRecord(validate('PracticeRecord', practiceRecord('deleted'))),
      { status: 409 }
    );
    assert.equal((await reopened.listPracticeRecords()).length, 0);
    await reopened.createPracticeRecord(validate('PracticeRecord', practiceRecord('new')));
    assert.equal((await reopened.listPracticeRecords())[0].id, 'new');
    await assert.rejects(
      reopened.createPracticeRecord(validate('PracticeRecord', practiceRecord('deleted'))),
      { status: 409 }
    );
    assert.equal((await reopened.listPracticeRecords()).length, 1);
  } finally {
    reopened.close();
  }
});

test('upgrading a version-three database preserves committed practice deletions and the other tombstones', async () => {
  const { store, options } = await setup();
  store.close();
  const factory = new IDBFactory();
  const opening = factory.open('prior-practice', 3);
  opening.onupgradeneeded = () => {
    const tombstones = opening.result.createObjectStore('tombstones');
    tombstones.put({ deletedAt: 1 }, ['practice-record', 'deleted']);
    tombstones.put({ deletedAt: 2 }, 'deleted-session');
    tombstones.put({ deletedAt: 3 }, ['speaker-reference', 'Me', '2026-01-01']);
  };
  (await request(opening)).close();
  const upgraded = await openBrowserStore({
    ...options,
    indexedDB: factory,
    name: 'prior-practice',
  });
  try {
    await assert.rejects(
      upgraded.createPracticeRecord(validate('PracticeRecord', practiceRecord('deleted'))),
      { status: 409 }
    );
    assert.equal((await upgraded.listPracticeRecords()).length, 0);
    const keys = await transaction(
      upgraded.database,
      ['tombstones', 'practice_tombstones'],
      'readonly',
      async (tx) => ({
        tombstones: await request(tx.objectStore('tombstones').getAllKeys()),
        practice: await request(tx.objectStore('practice_tombstones').getAllKeys()),
      })
    );
    assert.deepEqual(keys, {
      tombstones: ['deleted-session', ['speaker-reference', 'Me', '2026-01-01']],
      practice: ['deleted'],
    });
  } finally {
    upgraded.close();
  }
});

test('deleting an unknown practice ID returns 404 and does not prevent its first save', async () => {
  const { store } = await setup();
  try {
    await assert.rejects(store.deletePracticeRecord('new'), {
      status: 404,
      code: 'practice_record_not_found',
    });
    await store.createPracticeRecord(validate('PracticeRecord', practiceRecord('new')));
    assert.equal((await store.listPracticeRecords())[0].id, 'new');
  } finally {
    store.close();
  }
});

test('a practice record that cannot be read is kept, named in a warning and hides no other record', async (t) => {
  const { store } = await setup();
  await store.createPracticeRecord(validate('PracticeRecord', practiceRecord('good')));
  const bad = { ...practiceRecord('bad'), duration_seconds: 'private words' };
  await store.putSetting('practice-record:bad', bad);
  await store.putSetting('practice-record:empty', null);
  await transaction(store.database, ['sessions'], 'readwrite', async (tx) =>
    request(tx.objectStore('sessions').put({ recordId: 'good' }, 'damaged'))
  );
  const warn = t.mock.method(console, 'warn', () => {});
  assert.deepEqual(
    (await store.listPracticeRecords()).map((row) => row.id),
    ['good']
  );
  assert.deepEqual(
    warn.mock.calls.map((call) => call.arguments),
    ['bad', 'empty'].map((id) => [
      `The saved row practice-record:${id} could not be read. It is kept but not listed.`,
    ])
  );
  assert.deepEqual(await store.getSetting('practice-record:bad'), bad);
  store.close();
});
