import assert from 'node:assert/strict';
import test from 'node:test';
import { provenance, session, setup } from './browser-store-fixture';
import type { BrowserStore } from '../../web/app/storage/types';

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

const edited = {
  schema: 1 as const,
  edited_at: '2026-11-08T09:00:00+00:00',
  whisper_words: [{ text: 'hello', start: 0, end: 0.8 }],
  words: [{ text: 'hello', start: 0, end: 0.4, changed: false }, { text: 'there', start: 0.4, end: 0.8, changed: true }],
  consumed_by: null,
};

/** A practice take saved as session `source`, whose words the person edited to "hello there". */
async function practiceTake(store: BrowserStore) {
  await store.createJob({ id: 'source', status: 'queued', input: { record_id: 'take' } }, new Blob(['recording']), provenance);
  const claim = await store.claimJob('source', 'tab-a');
  assert.equal(await store.completeJob('source', claim!.generation, 'tab-a', session('source')), true);
  await store.putEditedTranscript('source', edited);
}

/** Requests rerun `id` of `source` at `requestedAt` and claims it; returns the claim's generation. */
async function requestRerun(store: BrowserStore, id: string, requestedAt: string): Promise<number> {
  await store.createJob({ id, status: 'queued', created_at: requestedAt, updated_at: requestedAt }, new Blob([id]), { ...provenance, rerun_of: 'source' });
  return (await store.claimJob(id, 'tab-a'))!.generation;
}

async function sessionIds(store: BrowserStore) {
  return (await store.listSessionSummaries()).map(row => row.summary.id);
}

async function assertDeleted(store: BrowserStore, id: string) {
  await assert.rejects(store.getSession(id), { code: 'NOT_FOUND' });
  await assert.rejects(store.createJob({ id, status: 'queued' }, new Blob(['again']), provenance), { code: 'SESSION_DELETED' });
}

for (const order of [['first', 'second'], ['second', 'first']]) {
  test(`two reruns finishing ${order.join(' then ')} leave the later request`, async () => {
    const { store, blobs } = await setup();
    await practiceTake(store);
    const generations: Record<string, number> = {
      first: await requestRerun(store, 'first', '2026-11-08T10:00:00.000Z'),
      second: await requestRerun(store, 'second', '2026-11-08T10:01:00.000Z'),
    };

    for (const id of order) assert.equal(await store.completeJob(id, generations[id], 'tab-a', session(id)), true);

    assert.deepEqual(await sessionIds(store), ['second']);
    const kept = await store.getSessionRecord('second');
    assert.equal(kept.recordId, 'take');
    assert.deepEqual(kept.editedTranscript?.words.map(word => word.text), ['hello', 'there']);
    await assertDeleted(store, 'source');
    await assertDeleted(store, 'first');
    assert.deepEqual(await Promise.all([...blobs.files.values()].map(blob => blob.text())), ['second']);
    store.close();
  });
}

test('a rerun of a recording deleted while it was queued is discarded', async () => {
  const { store, blobs } = await setup();
  await practiceTake(store);
  const generation = await requestRerun(store, 'rerun', '2026-11-08T10:00:00.000Z');
  await store.deleteSession('source');

  assert.equal(await store.completeJob('rerun', generation, 'tab-a', session('rerun')), true);

  assert.deepEqual(await sessionIds(store), []);
  assert.deepEqual(await store.listJobs(), []);
  await assertDeleted(store, 'rerun');
  assert.equal(blobs.files.size, 0);
  store.close();
});

test('completing a handled rerun again changes nothing', async () => {
  const { store } = await setup();
  await practiceTake(store);
  const first = await requestRerun(store, 'first', '2026-11-08T10:00:00.000Z');
  const second = await requestRerun(store, 'second', '2026-11-08T10:01:00.000Z');
  assert.equal(await store.completeJob('first', first, 'tab-a', session('first')), true);
  assert.equal(await store.completeJob('second', second, 'tab-a', session('second')), true);
  const kept = await store.getSessionRecord('second');

  assert.equal(await store.completeJob('second', second, 'tab-a', session('second')), false);
  assert.equal(await store.completeJob('first', first, 'tab-a', session('first')), false);

  assert.deepEqual(await sessionIds(store), ['second']);
  assert.deepEqual(await store.getSessionRecord('second'), kept);
  store.close();
});
