// Moving earlier take logs into the one take log loses no unsaved take, whatever interrupts it.
import assert from 'node:assert/strict';
import test from 'node:test';
import { IDBFactory, IDBKeyRange, IDBObjectStore } from 'fake-indexeddb';
import { openTakeLog } from '../../web/app/storage/takes';
import { request, transaction } from '../../web/app/storage/database';
import { memoryLocks } from './web-locks-fixture';
import practiceRow from '../fixtures/web/take-log/practice-takes-v1-row.json';
import recordingRow from '../fixtures/web/take-log/takes-v1-recording-row.json';

// The take log reads key ranges through the global IDBKeyRange, as a browser provides it.
globalThis.IDBKeyRange = IDBKeyRange;

const MOVED = practiceRow.key;
const LATER = 'c1d2e3f4-0a1b-4c2d-8e3f-5a6b7c8d9e0f';

interface SeededTake {
  id: string;
  row: object;
  chunkBytes: number[];
}
const practiceTake = (id: string): SeededTake => ({
  id,
  row: {
    ...practiceRow.row,
    id,
    context: { ...practiceRow.row.context, record_id: id },
  },
  chunkBytes: practiceRow.chunk_bytes,
});
const recordingTake = (id: string): SeededTake => ({
  id,
  row: { ...recordingRow.row, id },
  chunkBytes: recordingRow.chunk_bytes,
});

/** Writes takes and their chunks into an earlier version's take database named `name`. */
async function seed(factory: IDBFactory, name: string, takes: SeededTake[]) {
  const opening = factory.open(name, 1);
  opening.onupgradeneeded = () => {
    opening.result.createObjectStore('takes');
    opening.result.createObjectStore('chunks');
  };
  const db = await request(opening);
  await transaction(db, ['takes', 'chunks'], 'readwrite', async (tx) => {
    for (const { id, row, chunkBytes } of takes) {
      await request(tx.objectStore('takes').put(row, id));
      for (const [index, bytes] of chunkBytes.entries())
        await request(tx.objectStore('chunks').put(new ArrayBuffer(bytes), [id, index]));
    }
  });
  db.close();
}

/** Each unsaved take the log offers: its id, owner and audio bytes. */
async function offered(log: Awaited<ReturnType<typeof openTakeLog>>) {
  const takes = [];
  for (const { id, record } of await log.list(true)) {
    const { chunks } = await log.read(id);
    takes.push([id, record?.owner, chunks.reduce((total, chunk) => total + chunk.byteLength, 0)]);
  }
  return takes.sort();
}
const databaseNames = async (factory: IDBFactory) =>
  (await factory.databases()).map((entry) => entry.name).sort();

// practiceRow has chunks of 96000 and 48000 bytes; recordingRow has one of 64000.
const PRACTICE_BYTES = 144000;
const RECORDING_BYTES = 64000;

test('a Practice take logged after an interrupted move still moves when the first one already has', async (t) => {
  const factory = new IDBFactory();
  await seed(factory, 'va-practice-takes', [practiceTake(MOVED)]);
  (await openTakeLog({ indexedDB: factory, name: 'va', locks: null })).close();
  // The former log outlived that move, and a tab still on the earlier version added a take to it.
  await seed(factory, 'va-practice-takes', [practiceTake(MOVED), practiceTake(LATER)]);

  const log = await openTakeLog({ indexedDB: factory, name: 'va', locks: null });
  t.after(() => log.close());
  assert.deepEqual(await offered(log), [
    [MOVED, 'practice', PRACTICE_BYTES],
    [LATER, 'practice', PRACTICE_BYTES],
  ]);
  assert.deepEqual(await databaseNames(factory), ['va-takes']);
});

test('a move that runs out of storage is reported and leaves the takes for the next open', async (t) => {
  const factory = new IDBFactory();
  await seed(factory, 'va-practice-takes', [practiceTake(MOVED)]);
  const add = IDBObjectStore.prototype.add;
  const full = t.mock.method(
    IDBObjectStore.prototype,
    'add',
    function (this: IDBObjectStore, ...args: Parameters<IDBObjectStore['add']>) {
      if (this.name === 'chunks') throw new DOMException('Full', 'QuotaExceededError');
      return add.apply(this, args);
    }
  );
  const connections: IDBDatabase[] = [];
  const open = factory.open.bind(factory);
  const opens = t.mock.method(factory, 'open', (name: string, version?: number) => {
    const opening = open(name, version);
    opening.addEventListener('success', () => connections.push(opening.result));
    return opening;
  });
  await assert.rejects(openTakeLog({ indexedDB: factory, name: 'va', locks: null }), {
    code: 'STORAGE_QUOTA',
  });
  full.mock.restore();
  opens.mock.restore();
  // The user frees space and reopens the page; closing a page closes its database connections.
  for (const connection of connections) connection.close();
  assert.deepEqual(await databaseNames(factory), ['va-practice-takes', 'va-takes']);

  const log = await openTakeLog({ indexedDB: factory, name: 'va', locks: null });
  t.after(() => log.close());
  assert.deepEqual(await offered(log), [[MOVED, 'practice', PRACTICE_BYTES]]);
});

test('a former Practice take log that cannot be opened is reported, not treated as absent', async (t) => {
  const factory = new IDBFactory();
  await seed(factory, 'va-practice-takes', [practiceTake(MOVED)]);
  // Asking for a version below the stored one makes the browser fail the open request.
  const newer = await request(factory.open('va-practice-takes', 2));
  newer.close();
  const open = factory.open.bind(factory);
  const failing = t.mock.method(factory, 'open', (name: string, version?: number) =>
    open(name, name === 'va-practice-takes' ? 1 : version)
  );
  await assert.rejects(openTakeLog({ indexedDB: factory, name: 'va', locks: null }), {
    name: 'VersionError',
  });
  failing.mock.restore();

  const log = await openTakeLog({ indexedDB: factory, name: 'va', locks: null });
  t.after(() => log.close());
  assert.deepEqual(await offered(log), [[MOVED, 'practice', PRACTICE_BYTES]]);
});

test('every unsaved recording of a version 1 take log stays readable after the upgrade', async (t) => {
  const factory = new IDBFactory();
  await seed(factory, 'va-takes', [recordingTake(recordingRow.key), recordingTake(LATER)]);
  const log = await openTakeLog({ indexedDB: factory, name: 'va', locks: null });
  t.after(() => log.close());
  assert.deepEqual(await offered(log), [
    [recordingRow.key, 'recording', RECORDING_BYTES],
    [LATER, 'recording', RECORDING_BYTES],
  ]);
});

test('a take log opened with no lock option uses the browser locks, so a take being recorded is not offered', async (t) => {
  const browser = Object.getOwnPropertyDescriptor(globalThis, 'navigator')!;
  Object.defineProperty(globalThis, 'navigator', {
    configurable: true,
    value: { locks: memoryLocks() },
  });
  t.after(() => Object.defineProperty(globalThis, 'navigator', browser));
  const factory = new IDBFactory();
  const recordingTab = await openTakeLog({ indexedDB: factory, name: 'va' });
  const otherTab = await openTakeLog({ indexedDB: factory, name: 'va' });
  t.after(() => recordingTab.close());
  t.after(() => otherTab.close());
  const writer = recordingTab.begin(
    { sampleRate: 16000, maxSamples: 16000, settings: {}, label: null },
    (error) => assert.fail(String(error))
  );
  writer.append(new ArrayBuffer(3200));
  await writer.flush();
  assert.deepEqual(await otherTab.list(), []);
  await writer.close();
  assert.deepEqual(
    (await otherTab.list()).map(({ id }) => id),
    [writer.id]
  );
});
