import assert from 'node:assert/strict';
import test from 'node:test';
import { IDBFactory } from 'fake-indexeddb';
import { openTakeLog } from '../../web/app/storage/takes';
import { memoryTakeLog } from '../../web/app/storage/memory-takes';
import { memoryLocks } from './web-locks-fixture';
import { context, failOnTakeError } from './take-context-fixture';

test('the memory log rejects a missing row and an uncloneable take without recording it', async (t) => {
  const log = memoryTakeLog();
  await assert.rejects(log.read('expired'), { code: 'NOT_FOUND' });
  await assert.rejects(log.update('expired', {}), { code: 'NOT_FOUND' });
  const takeContext = context();
  t.mock.method(globalThis, 'structuredClone', () => {
    throw new DOMException('Cannot clone the take.', 'DataCloneError');
  });
  await assert.rejects(
    log.open(
      takeContext,
      { sampleRate: 8000, maxSamples: 80000, settings: {}, label: null },
      failOnTakeError
    ),
    { name: 'DataCloneError', message: 'Cannot clone the take.' }
  );
  assert.deepEqual(await log.list(true), []);
});

test('writer serializes context writes and a full context supersedes a failed write', async (t) => {
  const log = await openTakeLog({ indexedDB: new IDBFactory(), locks: null });
  t.after(() => log.close());
  const writer = await log.open(
    context(),
    { sampleRate: 8000, maxSamples: 80000, settings: {}, label: null },
    failOnTakeError
  );
  const update = log.update.bind(log);
  const writes: number[] = [];
  let release!: () => void;
  const mockUpdate: typeof update = async (id, patch) => {
    writes.push(patch.context!.feedback.excluded_frames);
    if (writes.length === 1) {
      await new Promise<void>((resolve) => {
        release = resolve;
      });
      throw new Error('storage failed');
    }
    await update(id, patch);
  };
  t.mock.method(log, 'update', mockUpdate);
  const first = context();
  first.feedback.excluded_frames = 1;
  const second = context();
  second.feedback.excluded_frames = 2;
  const rejected = assert.rejects(writer.update({ context: first }), /storage failed/);
  const next = writer.update({ context: second });
  await new Promise(setImmediate);
  assert.deepEqual(writes, [1]);
  release();
  await rejected;
  await next;
  assert.equal((await log.read(writer.id)).record!.context!.feedback.excluded_frames, 2);
  await writer.remove();
});

test('failed removal retains ownership and retries deletion', async (t) => {
  const log = await openTakeLog({ indexedDB: new IDBFactory(), locks: memoryLocks() });
  t.after(() => log.close());
  const writer = await log.open(
    context(),
    { sampleRate: 8000, maxSamples: 80000, settings: {}, label: null },
    failOnTakeError
  );
  const transaction = log.database.transaction.bind(log.database);
  let fail = true;
  t.mock.method(log.database, 'transaction', (...args: Parameters<typeof transaction>) => {
    if (fail && args[1] === 'readwrite') throw new Error('delete failed');
    return transaction(...args);
  });
  await assert.rejects(writer.remove(), /delete failed/);
  assert.equal((await log.list()).length, 0);
  await assert.rejects(
    log.withLock(writer.id, async () => {}),
    { code: 'TAKE_BUSY' }
  );
  fail = false;
  await writer.remove();
  assert.equal((await log.list(true)).length, 0);
});

test('a hung context update times out in ten seconds; retry persists and late completion cannot overwrite it', async (t) => {
  const log = await openTakeLog({ indexedDB: new IDBFactory(), locks: null });
  const writer = await log.open(
    context(),
    { sampleRate: 8000, maxSamples: 80000, settings: {}, label: null },
    failOnTakeError
  );
  writer.append(new ArrayBuffer(48000));
  await writer.flush();
  const update = log.update.bind(log);
  let release!: () => void, late!: Promise<void>;
  const mockUpdate: typeof update = (id, patch, signal) => {
    if (!patch.practice) return update(id, patch, signal);
    return (late = new Promise<void>((resolve) => {
      release = resolve;
    }).then(() => update(id, patch, signal)));
  };
  t.mock.method(log, 'update', mockUpdate);
  t.after(async () => {
    release();
    await late.catch(() => {});
    await writer.close().catch(() => {});
    log.close();
  });
  t.mock.timers.enable({ apis: ['setTimeout'] });
  let failure = '';
  void writer.update({ practice: { self_rating: 1 } }).catch((error) => {
    failure = error.message;
  });
  await new Promise(setImmediate);
  t.mock.timers.tick(10000);
  await new Promise(setImmediate);
  assert.match(failure, /10 seconds/);
  await writer.update({ context: context() });
  await writer.flush();
  const lateRejected = assert.rejects(late);
  release();
  await lateRejected;
  assert.equal((await log.read(writer.id)).record!.practice, undefined);
  assert.equal((await log.read(writer.id)).chunks[0].byteLength, 48000);
  await writer.remove();
});
