import assert from 'node:assert/strict';
import test from 'node:test';
import { provenance, session, setup } from './browser-store-fixture';
import { openBrowserStore } from '../../web/app/storage/store';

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
