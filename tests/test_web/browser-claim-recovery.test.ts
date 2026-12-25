import assert from 'node:assert/strict';
import test from 'node:test';
import { provenance, restoredRecordings, saved, session, setup } from './browser-store-fixture';
import { openBrowserStore } from '../../web/app/storage/store';
import { request, transaction } from '../../web/app/storage/database';

type Store = Awaited<ReturnType<typeof setup>>['store'];

/** Replaces the stored row of job `id` with what `damage` returns, as another version or a fault could leave it. */
async function damageJob(store: Store, id: string, damage: (row: object) => unknown) {
  await transaction(store.database, ['jobs'], 'readwrite', async (tx) => {
    const jobs = tx.objectStore('jobs');
    await request(jobs.put(damage((await request(jobs.get(id)))!), id));
  });
}
const storedJob = (store: Store, id: string) => store.read<Record<string, unknown>>('jobs', id);
const withoutJob = (row: object) => ({ ...row, job: undefined });

// A tab that sees a job another tab is analyzing moves it on when that tab dies.

/** Lets the store's background work run, for up to 200 turns of the event loop, until `done` holds. */
async function eventually(done: () => Promise<boolean>) {
  for (let i = 0; i < 200 && !(await done()); i++)
    await new Promise((resolve) => setImmediate(resolve));
}

test('a job whose tab closed mid-analysis is interrupted in another open tab once its lease lapses', async () => {
  const { store, options, advance } = await setup();
  const other = await openBrowserStore(options);
  const changes: string[] = [];
  other.subscribe((change) => {
    if (change.kind === 'jobs' && change.id) changes.push(change.id);
  });
  await store.createJob({ id: 'one', status: 'queued' }, new Blob(['recording']), provenance);
  const claim = await store.claimJob('one', 'closed-tab', 100);
  assert.equal((await other.getJob('one')).status, 'analyzing');
  advance(101);
  await claim!.release();
  await eventually(async () => (await other.getJob('one')).status === 'error');
  assert.equal((await other.getJob('one')).error?.code, 'INTERRUPTED');
  assert.deepEqual(changes, ['one']);
  store.close();
  other.close();
});

test('a job whose tab still holds its lock stays analyzing in another tab after the lease lapses', async () => {
  const { store, options, advance } = await setup();
  const other = await openBrowserStore(options);
  await store.createJob({ id: 'one', status: 'queued' }, new Blob(['recording']), provenance);
  const claim = await store.claimJob('one', 'hidden-tab', 100);
  assert.equal((await other.getJob('one')).status, 'analyzing');
  advance(10_000);
  await eventually(async () => false);
  assert.equal((await other.getJob('one')).status, 'analyzing');
  assert.equal(
    await store.completeJob('one', claim!.generation, 'hidden-tab', session('one')),
    true
  );
  await claim!.release();
  await eventually(async () => false);
  assert.equal((await other.getJob('one')).status, 'done');
  store.close();
  other.close();
});

test('without Web Locks, another open tab interrupts a job once its lease lapses', async () => {
  const { store, options, advance } = await setup();
  const unlocked = { ...options, locks: null };
  const owner = await openBrowserStore(unlocked);
  const other = await openBrowserStore(unlocked);
  await owner.createJob({ id: 'one', status: 'queued' }, new Blob(['recording']), provenance);
  await owner.claimJob('one', 'closed-tab', 1);
  assert.equal((await other.getJob('one')).status, 'analyzing');
  advance(1);
  await eventually(async () => (await other.getJob('one')).status === 'error');
  assert.equal((await other.getJob('one')).error?.code, 'INTERRUPTED');
  store.close();
  owner.close();
  other.close();
});

test('a job row that lost its job does not stop the store from opening, saving, rerunning, restoring or deleting', async () => {
  const { store, options } = await setup();
  await saved(store, 'one');
  await store.createJob({ id: 'bad', status: 'held' }, new Blob(['kept recording']), provenance);
  await damageJob(store, 'bad', withoutJob);
  await transaction(store.database, ['analysis_journal'], 'readwrite', async (tx) =>
    request(tx.objectStore('analysis_journal').put({ stage: 'stage1' }, 'bad'))
  );
  const row = await storedJob(store, 'bad');
  store.close();
  const reopened = await openBrowserStore(options);
  await reopened.createJob({ id: 'two', status: 'queued' }, new Blob(['rerun']), {
    ...provenance,
    rerun_of: 'one',
  });
  const claim = await reopened.claimJob('two', 'tab-a');
  assert.ok(claim);
  await reopened.completeJob('two', claim.generation, 'tab-a', session('two'));
  await claim.release();
  assert.deepEqual(await reopened.listSessionIds(), ['two']);
  const source = await setup();
  await saved(source.store, 'three');
  assert.deepEqual(await restoredRecordings(reopened, await source.store.exportArchive()), {
    added: 1,
    skipped: 0,
  });
  await reopened.deleteSession('three');
  assert.deepEqual(await storedJob(reopened, 'bad'), row);
  assert.equal(
    await reopened.read<{ stage: string }>('analysis_journal', 'bad').then((r) => r?.stage),
    'stage1'
  );
  assert.equal(options.blobs.files.size, 2);
  await reopened.deleteSession('bad');
  assert.equal(await storedJob(reopened, 'bad'), undefined);
  assert.equal(options.blobs.files.size, 1);
  source.store.close();
  reopened.close();
});
