// The take log a live capture writes and the recovery of takes whose tab closed before Stop saved
// them: the recording limit, write interval, page-hide writes, storage failures, unreadable logs
// and saves from two tabs.
import assert from 'node:assert/strict';
import test, { mock } from 'node:test';
import { IDBFactory, IDBKeyRange } from 'fake-indexeddb';
import { ApplicationError } from '../../web/app/application/contracts';
import { maxRecordingSamples } from '../../web/app/worker/live-capture';
import { createTakeRecovery } from '../../web/app/application/take-recovery';
import { openTakeLog } from '../../web/app/storage/takes';
import { request, transaction } from '../../web/app/storage/database';
import { openBrowserStore } from '../../web/app/storage/store';
import { createBrowserApplication } from '../../web/app/application/browser';
import { profileCore, unexpectedTranscriptEdit } from './browser-application-fixture';
import { memoryLocks } from './web-locks-fixture';
import { flush, logged, recording, settle, twoSeconds, wavReport } from './browser-live-fixture';

// The take log reads key ranges through the global IDBKeyRange, as a browser provides it.
globalThis.IDBKeyRange = IDBKeyRange;

async function browserApplication(factory: IDBFactory, locks: LockManager) {
  const files = new Map<string, Blob>();
  const store = await openBrowserStore({
    indexedDB: factory,
    channel: null,
    locks,
    blobs: {
      async put(id, blob) {
        files.set(id, blob);
      },
      async get(id) {
        return files.get(id)!;
      },
      async remove(id) {
        files.delete(id);
      },
      async keys() {
        return [...files.keys()];
      },
    },
  });
  return createBrowserApplication({
    core: profileCore,
    store,
    identity: { id: 'test-runtime', version: '1' },
    runtime: {
      async analyze(task) {
        return wavReport(await task.file.arrayBuffer());
      },
      cancel() {},
      dispose() {},
    },
    editTranscript: unexpectedTranscriptEdit,
  });
}
const voice = (i: number) =>
  new Float32Array(1600).map((_, j) => Math.sin((i * 1600 + j) / 7) * 0.8);

test('a take interrupted by closing the tab is offered on the next start and saves as a session of its length', async (t) => {
  mock.timers.enable({ apis: ['setInterval'] });
  t.after(() => mock.timers.reset());
  const factory = new IDBFactory();
  // The first tab records 2.5 s before the log's timer writes it, then 0.3 s more, and is killed
  // before the next write: the log keeps what was written.
  const firstTab = memoryLocks();
  const { capture } = await recording({
    takes: await openTakeLog({ indexedDB: factory, locks: firstTab }),
  });
  for (let i = 0; i < 25; i++) capture.sendAudio(voice(i).buffer);
  mock.timers.tick(500);
  for (let i = 25; i < 28; i++) capture.sendAudio(voice(i).buffer);
  await logged(factory, [40000]);
  const sameBrowser = await openTakeLog({ indexedDB: factory, locks: firstTab });
  assert.deepEqual(
    await sameBrowser.list(),
    [],
    'a take another tab is still recording is not offered'
  );

  // The next start of the application.
  const locks = memoryLocks();
  const app = await browserApplication(factory, locks);
  const takes = await openTakeLog({ indexedDB: factory, locks });
  const recovery = createTakeRecovery(takes, (file, settings, mode, label) =>
    app.finalizeRecording(file, settings, mode, label)
  );
  const [offered, ...others] = await recovery.list();
  assert.equal(others.length, 0);
  assert.deepEqual(
    { ...offered, id: '', startedAt: '' },
    {
      id: '',
      startedAt: '',
      durationSeconds: 2.5,
      label: 'Practice',
      savable: true,
      deleted: false,
    }
  );

  // The recovered file is the file Stop saves for the same audio.
  const normal = await recording();
  for (let i = 0; i < 25; i++) normal.capture.sendAudio(voice(i).buffer);
  normal.capture.stop();
  await flush();
  assert.deepEqual(
    new Uint8Array(await (await recovery.file(offered.id)).arrayBuffer()),
    new Uint8Array(await normal.saves[0].file.arrayBuffer())
  );

  const { job_id } = await recovery.save(offered.id);
  await settle(async () => (await app.getJob(job_id)).status === 'done');
  const [session] = (await app.listSessions()).items;
  assert.equal(session.id, job_id);
  assert.equal(session.duration_seconds, 2.5);
  assert.equal(session.label, 'Practice');
  assert.deepEqual(await recovery.list(), [], 'a saved take is no longer offered');
  app.dispose();
  capture.close();
});

test('a take log never holds more than the recording limit', async (t) => {
  mock.timers.enable({ apis: ['setInterval'] });
  t.after(() => mock.timers.reset());
  const factory = new IDBFactory();
  const log = await openTakeLog({ indexedDB: factory, locks: null });
  const failures: unknown[] = [];
  const writer = log.begin(
    { sampleRate: 8000, maxSamples: 1000, settings: {}, label: null },
    (error) => failures.push(error)
  );
  writer.append(new Int16Array(800).buffer);
  writer.append(new Int16Array(100).buffer);
  await writer.close();
  const refused = log.begin(
    { sampleRate: 8000, maxSamples: 1000, settings: {}, label: null },
    (error) => failures.push(error)
  );
  refused.append(new Int16Array(600).buffer);
  mock.timers.tick(500);
  await logged(factory, [600, 900]);
  refused.append(new Int16Array(600).buffer);
  await refused.close();
  assert.deepEqual(
    failures.map((error) => (error as ApplicationError).code),
    ['RESOURCE_EXHAUSTED']
  );
  assert.deepEqual((await log.list()).map((take) => take.record?.sampleCount).sort(), [600, 900]);

  // A capture that reaches the limit logs exactly the limit. Its save fails here, so the log stays.
  const sampleRate = 8000;
  const { capture } = await recording({
    sampleRate,
    takes: log,
    save: async () => {
      throw new ApplicationError('STORAGE_QUOTA', 'Browser storage is full.');
    },
  });
  while (capture.isOpen()) capture.sendAudio(new Float32Array(700000).fill(0.5).buffer);
  await logged(factory, [600, 900, maxRecordingSamples(sampleRate)]);
});

test('the take log is deleted once the take is saved or discarded, and kept when the save fails', async () => {
  const factory = new IDBFactory();
  const log = await openTakeLog({ indexedDB: factory, locks: null });
  const saved = await recording({ takes: log });
  twoSeconds(saved.capture);
  saved.capture.stop();
  const discarded = await recording({ takes: log });
  twoSeconds(discarded.capture);
  discarded.capture.discard();
  const failed = await recording({
    takes: log,
    save: async () => {
      throw new ApplicationError('STORAGE_QUOTA', 'Browser storage is full.');
    },
  });
  twoSeconds(failed.capture);
  failed.capture.stop();
  const tooShort = await recording({ takes: log });
  tooShort.capture.sendAudio(new Float32Array(1600).buffer);
  tooShort.capture.stop();
  await logged(factory, [32000]);
  assert.equal(failed.events.at(-1)?.type, 'error');
});

const take = { sampleRate: 8000, maxSamples: 8000 * 60, settings: {}, label: null };
const packet = () => new Int16Array(160).buffer;

test('a take log writes on an interval, not per packet, and keeps every packet', async (t) => {
  mock.timers.enable({ apis: ['setInterval'] });
  t.after(() => mock.timers.reset());
  const factory = new IDBFactory();
  const log = await openTakeLog({ indexedDB: factory, locks: null });
  let writes = 0;
  const transaction = log.database.transaction.bind(log.database);
  mock.method(
    log.database,
    'transaction',
    (names: string[], mode: IDBTransactionMode, options?: IDBTransactionOptions) => {
      if (mode === 'readwrite') writes += 1;
      return transaction(names, mode, options);
    }
  );
  const failures: unknown[] = [];
  const writer = log.begin(take, (error) => failures.push(error));
  // Two seconds of 20 ms packets, with the event loop running between packets as it does while recording.
  for (let i = 1; i <= 100; i++) {
    writer.append(packet());
    mock.timers.tick(20);
    await flush();
    if (i % 25 === 0) await logged(factory, [i * 160]);
  }
  await writer.close();
  assert.ok(writes <= 5, `${writes} writes in 2 s`);
  assert.deepEqual(failures, []);
  const [{ id }] = await log.list();
  assert.equal((await log.read(id)).chunks.length, 100);
});

test('a take stopped before its first interval writes its log before closing', async () => {
  const factory = new IDBFactory();
  const log = await openTakeLog({ indexedDB: factory, locks: null });
  const writer = log.begin(take, (error) => assert.fail(String(error)));
  writer.append(packet());
  await writer.close();
  assert.deepEqual(
    (await log.list()).map((logged) => logged.record?.sampleCount),
    [160]
  );
});

test('hiding or leaving the page writes the queued audio at once', async (t) => {
  const page = new EventTarget();
  const document = Object.assign(new EventTarget(), { visibilityState: 'visible' });
  Object.assign(globalThis, {
    document,
    addEventListener: page.addEventListener.bind(page),
    removeEventListener: page.removeEventListener.bind(page),
  });
  t.after(() => {
    for (const key of ['document', 'addEventListener', 'removeEventListener'])
      delete (globalThis as Record<string, unknown>)[key];
  });
  const factory = new IDBFactory();
  const log = await openTakeLog({ indexedDB: factory, locks: null });
  const writer = log.begin(take, (error) => assert.fail(String(error)));
  writer.append(packet());
  document.visibilityState = 'hidden';
  document.dispatchEvent(new Event('visibilitychange'));
  await logged(factory, [160]);
  writer.append(packet());
  page.dispatchEvent(new Event('pagehide'));
  await logged(factory, [320]);
  // Leaving the page while a write runs writes the audio queued behind it once that write ends.
  writer.append(packet());
  page.dispatchEvent(new Event('pagehide'));
  writer.append(packet());
  page.dispatchEvent(new Event('pagehide'));
  await logged(factory, [640]);
  await writer.close();
});

test('a storage failure during a write stops the take and saves the audio recorded so far', async (t) => {
  mock.timers.enable({ apis: ['setInterval'] });
  t.after(() => mock.timers.reset());
  const factory = new IDBFactory();
  const log = await openTakeLog({ indexedDB: factory, locks: null });
  // The browser aborts the first write's transaction after its requests succeed.
  let aborted = false;
  const transaction = log.database.transaction.bind(log.database);
  mock.method(
    log.database,
    'transaction',
    (names: string[], mode: IDBTransactionMode, options?: IDBTransactionOptions) => {
      const tx = transaction(names, mode, options);
      if (mode !== 'readwrite' || aborted) return tx;
      aborted = true;
      const objectStore = tx.objectStore.bind(tx);
      tx.objectStore = (name) => {
        const store = objectStore(name);
        if (name === 'takes') {
          const put = store.put.bind(store);
          store.put = (...args) => {
            const written = put(...args);
            written.addEventListener('success', () => tx.abort());
            return written;
          };
        }
        return store;
      };
      return tx;
    }
  );
  const { events, saves, capture } = await recording({ takes: log });
  twoSeconds(capture);
  mock.timers.tick(500);
  await settle(async () => !capture.isOpen() && events.at(-1)?.type === 'stopped');
  const interrupted = events.find((event) => event.type === 'interrupted');
  assert.ok(interrupted?.type === 'interrupted');
  assert.equal(interrupted.error.code, 'RECORDING_STORAGE_FAILED');
  assert.match(interrupted.error.message, /Storage transaction was interrupted/);
  assert.equal(saves[0].file.size, 44 + 32000 * 2);
  await logged(factory, []);
});

test('audio queued behind a stalled write fails the take instead of growing without limit', async (t) => {
  mock.timers.enable({ apis: ['setInterval'] });
  t.after(() => mock.timers.reset());
  const factory = new IDBFactory();
  // The first write waits for the capture's lock, which the browser withholds.
  let grant!: () => void;
  const granted = new Promise<void>((resolve) => {
    grant = resolve;
  });
  const locks = {
    async request<T>(
      name: string,
      optionsOrCallback: LockOptions | LockGrantedCallback<T>,
      callback?: LockGrantedCallback<T>
    ): Promise<Awaited<T>> {
      const grant = typeof optionsOrCallback === 'function' ? optionsOrCallback : callback;
      assert.ok(grant);
      await granted;
      return await grant({ name, mode: 'exclusive' });
    },
    async query() {
      throw new Error('Unexpected lock query');
    },
  } satisfies LockManager;
  const log = await openTakeLog({ indexedDB: factory, locks });
  const failures: unknown[] = [];
  const writer = log.begin(take, (error) => failures.push(error));
  writer.append(packet());
  mock.timers.tick(500);
  for (let i = 0; i < 10 * 50; i++) writer.append(packet());
  await flush();
  assert.deepEqual(failures, []);
  writer.append(packet());
  await flush();
  assert.deepEqual(
    failures.map((error) => (error as ApplicationError).code),
    ['RESOURCE_EXHAUSTED']
  );
  grant();
  await writer.close();
  assert.equal(failures.length, 1);
  await logged(factory, [160]);
});

test('a log this version cannot read is offered for download and discard, never saved', async () => {
  const factory = new IDBFactory();
  const log = await openTakeLog({ indexedDB: factory, locks: null });
  await transaction(log.database, ['takes', 'chunks'], 'readwrite', async (tx) => {
    await request(tx.objectStore('takes').put({ version: 9, id: 'future' }, 'future'));
    await request(tx.objectStore('chunks').put(new Uint8Array([1, 2, 3]).buffer, ['future', 0]));
    await request(tx.objectStore('chunks').put(new Uint8Array([4]).buffer, ['orphan', 0]));
  });
  let finalized = false;
  const recovery = createTakeRecovery(log, async () => {
    finalized = true;
    return { job_id: 'x' };
  });
  assert.deepEqual(
    (await recovery.list()).map((take) => [take.id, take.savable, take.durationSeconds]).sort(),
    [
      ['future', false, null],
      ['orphan', false, null],
    ]
  );
  assert.deepEqual(
    [...new Uint8Array(await (await recovery.file('future')).arrayBuffer())],
    [1, 2, 3]
  );
  await assert.rejects(recovery.save('future'), { code: 'TAKE_UNREADABLE' });
  assert.equal(finalized, false);
  await recovery.discard('future');
  await recovery.discard('orphan');
  assert.deepEqual(await recovery.list(), []);
});

test('a take is saved once while two tabs offer it, and not while it is recording', async (t) => {
  mock.timers.enable({ apis: ['setInterval'] });
  t.after(() => mock.timers.reset());
  const factory = new IDBFactory();
  const locks = memoryLocks();
  const recordingTab = await recording({ takes: await openTakeLog({ indexedDB: factory, locks }) });
  twoSeconds(recordingTab.capture);
  mock.timers.tick(500);
  await logged(factory, [32000]);
  const observer = await openTakeLog({ indexedDB: factory, locks: null });
  const [running] = await observer.list();
  const recovery = createTakeRecovery(
    await openTakeLog({ indexedDB: factory, locks }),
    async () => ({ job_id: 'saved' })
  );
  await assert.rejects(recovery.save(running.id), { code: 'TAKE_BUSY' });
  await assert.rejects(recovery.discard(running.id), { code: 'TAKE_BUSY' });
  recordingTab.capture.close();
});

test('without Web Locks, this page leaves out a take it is still writing or saving', async (t) => {
  const factory = new IDBFactory();
  const log = await openTakeLog({ indexedDB: factory, locks: null });
  // Recovery and a live recording open the log apart from each other.
  const recovery = await openTakeLog({ indexedDB: factory, locks: null });
  t.after(() => [log, recovery].forEach((opened) => opened.close()));
  const writer = log.begin(
    { sampleRate: 8000, maxSamples: 80_000, settings: {}, label: null },
    (error) => assert.fail(String(error))
  );
  writer.append(new ArrayBuffer(16_000));
  await writer.flush();
  const busy = (error: unknown) => error instanceof ApplicationError && error.code === 'TAKE_BUSY';
  assert.deepEqual(await recovery.list(), []);
  assert.equal((await recovery.list(true)).length, 1);
  await assert.rejects(recovery.remove(writer.id), busy);

  await writer.close();
  assert.deepEqual(
    (await recovery.list()).map((take) => take.id),
    [writer.id]
  );
  await recovery.withLock(writer.id, async (remove) => {
    assert.deepEqual(await recovery.list(), []);
    await assert.rejects(log.remove(writer.id), busy);
    await remove();
  });
  assert.deepEqual(await recovery.list(true), []);
});
