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

const job = (change: object) => (row: object) => ({
  ...row,
  job: { ...(row as { job: object }).job, ...change },
});
for (const [name, damage, label] of [
  ['no job', withoutJob, null],
  ['a status this build does not know', job({ status: 'paused' }), 'Warm-up'],
  ['an incomplete error', job({ status: 'error', error: { code: 'X' } }), 'Warm-up'],
  ['a queued job with a malformed input', job({ status: 'queued', input: 'x' }), 'Warm-up'],
] as const)
  test(`a job row with ${name} is listed as a failure, keeps its audio and is named by a failed export`, async () => {
    const { store } = await setup();
    await saved(store, 'one');
    for (const id of ['good', 'bad'])
      await store.createJob(
        { id, status: 'held', label: 'Warm-up', created_at: '2026-10-01T00:00:00Z' },
        new Blob([`${id} recording`]),
        provenance
      );
    await damageJob(store, 'good', job({ status: 'error', error: { code: 'X', message: 'Y' } }));
    await damageJob(store, 'bad', damage);
    const row = await storedJob(store, 'bad');
    const entry = {
      id: 'bad',
      status: 'error',
      filename: null,
      label,
      timestamp: label ? '2026-10-01T00:00:00Z' : '',
      error: {
        code: 'DETAILS_UNREADABLE',
        message:
          'The saved details of this recording cannot be read, so it cannot be analyzed. Nothing was deleted.',
      },
    };
    assert.deepEqual(
      (await store.listJobs()).find(({ id }) => id === 'bad'),
      entry
    );
    assert.deepEqual(
      (await store.listJobs()).map(({ id }) => id),
      ['bad', 'good', 'one']
    );
    const failed = await store.listJobs('error');
    assert.deepEqual(failed[0], entry);
    assert.deepEqual(
      failed.map(({ id }) => id),
      ['bad', 'good']
    );
    assert.deepEqual(await store.listJobs('queued'), []);
    assert.equal(await (await store.jobAudio('bad')).text(), 'bad recording');
    await assert.rejects(store.exportArchive(), {
      code: 'CONTRACT_INVALID',
      message: `Nothing was exported, because the saved details of “${label ?? 'bad'}” cannot be read.`,
    });
    assert.ok((await store.exportArchive(['one'])).size);
    assert.deepEqual(await storedJob(store, 'bad'), row);
    store.close();
  });

test('job rows from older versions, which have fewer fields, are listed and exported as saved', async () => {
  const { store } = await setup();
  for (const id of ['failed', 'waiting'])
    await store.createJob({ id, status: 'held' }, new Blob([id]), provenance);
  // No input hashes, no rerun source, no record id and no creation time.
  const old = {
    settings: {},
    config: {},
    profile: {},
    runtime: { id: 'p', version: '1' },
    models: [],
  };
  const error = { code: 'INVALID_AUDIO', message: 'Too short.' };
  await damageJob(store, 'failed', (row) => ({
    ...row,
    provenance: old,
    job: { id: 'failed', status: 'error', error },
  }));
  await damageJob(store, 'waiting', (row) => ({
    ...row,
    provenance: old,
    job: { id: 'waiting', status: 'held' },
  }));
  assert.deepEqual(await store.listJobs(), [
    { id: 'failed', status: 'error', error },
    { id: 'waiting', status: 'held' },
  ]);
  assert.deepEqual(await store.listJobs('error'), [{ id: 'failed', status: 'error', error }]);
  assert.ok((await store.exportArchive()).size);
  store.close();
});
