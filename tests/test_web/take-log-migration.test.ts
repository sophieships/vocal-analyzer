// The one take log: version 1 rows get an owner, and the former Practice take log moves in on open.
import assert from 'node:assert/strict';
import test from 'node:test';
import { IDBFactory, IDBKeyRange } from 'fake-indexeddb';
import { openTakeLog } from '../../web/app/storage/takes';
import { request, transaction } from '../../web/app/storage/database';
import { memoryLocks } from './web-locks-fixture';
import practiceRow from '../fixtures/web/take-log/practice-takes-v1-row.json';
import recordingRow from '../fixtures/web/take-log/takes-v1-recording-row.json';

// The take log reads key ranges through the global IDBKeyRange, as a browser provides it.
globalThis.IDBKeyRange = IDBKeyRange;

type StoredRow = typeof practiceRow | typeof recordingRow;

/** Writes a fixture row and its chunks into a version 1 take database named `name`. */
async function seedVersionOne(factory: IDBFactory, name: string, rows: StoredRow[]) {
  const opening = factory.open(name, 1);
  opening.onupgradeneeded = () => {
    opening.result.createObjectStore('takes');
    opening.result.createObjectStore('chunks');
  };
  const db = await request(opening);
  await transaction(db, ['takes', 'chunks'], 'readwrite', async (tx) => {
    for (const fixture of rows) {
      await request(tx.objectStore('takes').put(fixture.row, fixture.key));
      for (const [index, bytes] of fixture.chunk_bytes.entries())
        await request(tx.objectStore('chunks').put(new ArrayBuffer(bytes), [fixture.key, index]));
    }
  });
  db.close();
}

const databaseNames = async (factory: IDBFactory) =>
  (await factory.databases()).map((entry) => entry.name).sort();

test('a version 1 take log and the former Practice take log open as one log with an owner on each row', async (t) => {
  const factory = new IDBFactory();
  await seedVersionOne(factory, 'va-takes', [recordingRow]);
  await seedVersionOne(factory, 'va-practice-takes', [practiceRow]);

  const log = await openTakeLog({ indexedDB: factory, name: 'va', locks: null });
  t.after(() => log.close());
  assert.deepEqual(
    (await log.list(true)).map(({ id, record }) => [id, record?.owner, record?.jobId ?? null]),
    [
      ['0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c', 'practice', 'held-practice-job'],
      ['5b0c2d1e-7f3a-4e6b-8c9d-0a1b2c3d4e5f', 'recording', null],
    ]
  );
  assert.deepEqual(
    (await log.read('0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c')).chunks.map(
      (chunk) => chunk.byteLength
    ),
    [96000, 48000]
  );
  assert.deepEqual(
    (await log.read('5b0c2d1e-7f3a-4e6b-8c9d-0a1b2c3d4e5f')).chunks.map(
      (chunk) => chunk.byteLength
    ),
    [64000]
  );
  assert.deepEqual(await databaseNames(factory), ['va-takes']);

  log.close();
  const reopened = await openTakeLog({ indexedDB: factory, name: 'va', locks: null });
  t.after(() => reopened.close());
  assert.equal((await reopened.list(true)).length, 2);
  assert.deepEqual(
    (await reopened.read('0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c')).chunks.map(
      (chunk) => chunk.byteLength
    ),
    [96000, 48000]
  );
  assert.deepEqual(await databaseNames(factory), ['va-takes']);
});

test('an open after a crash between the move and the delete keeps the moved row and adds no copy', async (t) => {
  const factory = new IDBFactory();
  await seedVersionOne(factory, 'va-practice-takes', [practiceRow]);
  // The crashed open moved the row and its chunks; the take then learned another job id.
  const first = await openTakeLog({ indexedDB: factory, name: 'va', locks: null });
  await first.update('0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c', { jobId: 'later-job' });
  first.close();
  await seedVersionOne(factory, 'va-practice-takes', [practiceRow]);

  const log = await openTakeLog({ indexedDB: factory, name: 'va', locks: null });
  t.after(() => log.close());
  assert.deepEqual(
    (await log.list(true)).map(({ id, record }) => [id, record?.owner, record?.jobId]),
    [['0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c', 'practice', 'later-job']]
  );
  assert.deepEqual(
    (await log.read('0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c')).chunks.map(
      (chunk) => chunk.byteLength
    ),
    [96000, 48000]
  );
  assert.deepEqual(await databaseNames(factory), ['va-takes']);
});

test('opening the take log where no former Practice take log exists creates none', async (t) => {
  const factory = new IDBFactory();
  const log = await openTakeLog({ indexedDB: factory, name: 'va', locks: null });
  t.after(() => log.close());
  assert.deepEqual(await databaseNames(factory), ['va-takes']);
});

test('forgetting a deleted record removes its take, unless a tab is saving that take', async (t) => {
  const factory = new IDBFactory();
  await seedVersionOne(factory, 'va-practice-takes', [practiceRow]);
  const log = await openTakeLog({ indexedDB: factory, name: 'va', locks: memoryLocks() });
  t.after(() => log.close());
  let release!: () => void;
  const saving = log.withLock(
    '0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c',
    () =>
      new Promise<void>((resolve) => {
        release = resolve;
      })
  );
  await log.forget('0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c');
  assert.equal((await log.list(true)).length, 1);
  release();
  await saving;
  await log.forget('0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c');
  assert.deepEqual(await log.list(true), []);
});
