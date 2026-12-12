import assert from 'node:assert/strict';
import test from 'node:test';
import { IDBObjectStore } from 'fake-indexeddb';
import { openBrowserStore } from '../../web/app/storage/store';
import { provenance, saved, session, setup } from './browser-store-fixture';

test('an aborted job write removes only its own audio and allows another save', async (t) => {
  const { store, blobs } = await setup();
  t.after(() => store.close());
  await saved(store);
  const original = IDBObjectStore.prototype.add;
  const interrupted = t.mock.method(
    IDBObjectStore.prototype,
    'add',
    function (this: IDBObjectStore, ...args: Parameters<IDBObjectStore['add']>) {
      const written = original.apply(this, args);
      if (this.name === 'jobs') written.addEventListener('success', () => this.transaction.abort());
      return written;
    }
  );
  const save = () =>
    store.createJob({ id: 'new', status: 'queued' }, new Blob(['new audio']), provenance);
  await assert.rejects(save(), { code: 'STORAGE_ABORTED' });
  interrupted.mock.restore();
  assert.equal(await store.hasAnalysis('new'), false);
  assert.equal(await (await store.sessionAudio('one')).text(), 'recording');
  assert.equal(blobs.files.size, 1);
  await save();
  assert.equal(await (await store.jobAudio('new')).text(), 'new audio');
});

test('a failed notification after commit leaves the job playable after reopening', async (t) => {
  const { store, options } = await setup();
  store.subscribe(() => {
    throw new Error('notification failed');
  });
  await assert.rejects(
    store.createJob({ id: 'new', status: 'queued' }, new Blob(['audio']), provenance),
    /notification failed/
  );
  store.close();
  const reopened = await openBrowserStore(options);
  t.after(() => reopened.close());
  assert.equal((await reopened.getJob('new')).status, 'queued');
  assert.equal(await (await reopened.jobAudio('new')).text(), 'audio');
});

test('recovering a take already saved before interruption needs no extra storage', async (t) => {
  const { store, blobs, options } = await setup();
  const input = { record_id: 'take' };
  await saved(store, 'original', { input });
  store.close();
  const reopened = await openBrowserStore(options);
  t.after(() => reopened.close());
  blobs.quota = 0;
  assert.equal(
    await reopened.createJob(
      { id: 'retry', status: 'queued', input },
      new Blob(['recording']),
      provenance
    ),
    'original'
  );
  assert.equal(await (await reopened.sessionAudio('original')).text(), 'recording');
  assert.equal(await reopened.hasAnalysis('retry'), false);
});

test('two tabs resuming the same job keep only the first committed copy', async (t) => {
  const { store, blobs, options } = await setup();
  const other = await openBrowserStore(options);
  t.after(() => store.close());
  t.after(() => other.close());
  const job = { id: 'resume', status: 'held' as const, input: { record_id: 'take' } };
  const audio = new Blob(['recording']);
  const put = blobs.put.bind(blobs);
  blobs.put = async (id, blob) => {
    blobs.put = put;
    await other.createJob(job, audio, provenance);
    await put(id, blob);
  };
  assert.equal(await store.createJob(job, audio, provenance), 'resume');
  assert.equal(await (await store.jobAudio('resume')).text(), 'recording');
  assert.equal(blobs.files.size, 1);
  assert.deepEqual(await store.all('staging'), []);
});

test('quota exhaustion while replacing a report preserves the source and retry audio', async (t) => {
  const { store, options } = await setup();
  await saved(store, 'source');
  await store.patchPreferences({ reference_recordings: { feminine_reference: 'source' } }, 0);
  await store.createJob({ id: 'rerun', status: 'queued' }, new Blob(['copy']), {
    ...provenance,
    rerun_of: 'source',
  });
  const claim = await store.claimJob('rerun', 'first');
  assert.ok(claim);
  const original = IDBObjectStore.prototype.put;
  const full = t.mock.method(
    IDBObjectStore.prototype,
    'put',
    function (this: IDBObjectStore, ...args: Parameters<IDBObjectStore['put']>) {
      if (this.name === 'session_summaries') throw new DOMException('Full', 'QuotaExceededError');
      return original.apply(this, args);
    }
  );
  await assert.rejects(store.completeJob('rerun', claim.generation, 'first', session('rerun')), {
    code: 'STORAGE_QUOTA',
  });
  full.mock.restore();
  await store.failJob('rerun', claim.generation, 'first', {
    code: 'STORAGE_QUOTA',
    message: 'Full',
  });
  await claim.release();
  store.close();
  const reopened = await openBrowserStore(options);
  t.after(() => reopened.close());
  assert.deepEqual(await reopened.listSessionIds(), ['source']);
  assert.equal((await reopened.getJob('rerun')).status, 'error');
  assert.equal(await (await reopened.sessionAudio('source')).text(), 'recording');
  assert.equal(
    (await reopened.getPreferences()).value.reference_recordings?.feminine_reference,
    'source'
  );
  await reopened.submitHeldJob('rerun');
  const retry = await reopened.claimJob('rerun', 'second');
  assert.ok(retry);
  t.after(retry.release);
  assert.equal(await retry.audio.text(), 'copy');
  await reopened.completeJob('rerun', retry.generation, 'second', session('rerun'));
  assert.deepEqual(await reopened.listSessionIds(), ['rerun']);
  assert.equal((await reopened.getJob('rerun')).status, 'done');
});
