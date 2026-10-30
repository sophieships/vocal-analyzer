import assert from 'node:assert/strict';
import test from 'node:test';
import { provenance, saved, session, setup } from './browser-store-fixture';

test('a completed rerun replaces its source session and takes over its practice-record link', async () => {
  const { store, blobs } = await setup();
  await store.createJob({ id: 'source', status: 'queued', input: { record_id: 'take' } }, new Blob(['recording']), provenance);
  const first = await store.claimJob('source', 'tab-a');
  assert.equal(await store.completeJob('source', first!.generation, 'tab-a', session('source')), true);
  await store.createJob({ id: 'rerun', status: 'queued' }, new Blob(['copy']), { ...provenance, rerun_of: 'source' });
  const claim = await store.claimJob('rerun', 'tab-a');

  assert.equal(await store.completeJob('rerun', claim!.generation, 'tab-a', session('rerun')), true);

  assert.deepEqual((await store.listSessionSummaries()).map(row => row.summary.id), ['rerun']);
  assert.equal((await store.getSessionRecord('rerun')).recordId, 'take');
  await assert.rejects(store.getSession('source'), { code: 'NOT_FOUND' });
  await assert.rejects(store.createJob({ id: 'source', status: 'queued' }, new Blob(['again']), provenance), { code: 'SESSION_DELETED' });
  assert.deepEqual(await Promise.all([...blobs.files.values()].map(blob => blob.text())), ['copy']);
  store.close();
});

test('a failed rerun leaves its source session as it was', async () => {
  const { store, blobs } = await setup();
  await store.createJob({ id: 'source', status: 'queued', input: { record_id: 'take' } }, new Blob(['recording']), provenance);
  const first = await store.claimJob('source', 'tab-a');
  assert.equal(await store.completeJob('source', first!.generation, 'tab-a', session('source')), true);
  await store.createJob({ id: 'rerun', status: 'queued' }, new Blob(['copy']), { ...provenance, rerun_of: 'source' });
  const claim = await store.claimJob('rerun', 'tab-a');

  assert.equal(await store.failJob('rerun', claim!.generation, 'tab-a', { code: 'ANALYSIS_FAILED', message: 'Analysis failed.' }), true);

  assert.deepEqual((await store.listSessionSummaries()).map(row => row.summary.id), ['source']);
  assert.equal((await store.getSessionRecord('source')).recordId, 'take');
  assert.equal(await (await store.sessionAudio('source')).text(), 'recording');
  assert.equal(blobs.files.size, 2);
  store.close();
});

test('a rerun whose source was deleted meanwhile still completes', async () => {
  const { store } = await setup();
  await saved(store, 'source');
  await store.createJob({ id: 'rerun', status: 'queued' }, new Blob(['copy']), { ...provenance, rerun_of: 'source' });
  const claim = await store.claimJob('rerun', 'tab-a');
  await store.deleteSession('source');

  assert.equal(await store.completeJob('rerun', claim!.generation, 'tab-a', session('rerun')), true);

  assert.deepEqual((await store.listSessionSummaries()).map(row => row.summary.id), ['rerun']);
  assert.equal((await store.getSessionRecord('rerun')).recordId, undefined);
  store.close();
});
