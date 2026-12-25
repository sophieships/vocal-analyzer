// Which tab may analyze a job, for how long, and what a refused or failed claim leaves behind.
import assert from 'node:assert/strict';
import test from 'node:test';
import type { TestContext } from 'node:test';
import { openBrowserStore } from '../../web/app/storage/store';
import { provenance, session, setup } from './browser-store-fixture';

/** Two tabs of a browser without Web Locks, where only the lease says that a claimant is alive. */
async function tabsWithoutLocks(t: TestContext) {
  const { store, options, advance } = await setup();
  store.close();
  const unlocked = { ...options, locks: null };
  const open = async () => {
    const tab = await openBrowserStore(unlocked);
    t.after(() => tab.close());
    return tab;
  };
  const owner = await open();
  const other = await open();
  await owner.createJob({ id: 'one', status: 'queued' }, new Blob(['recording']), provenance);
  return { owner, other, open, advance };
}

test('without Web Locks, a second tab cannot take over a job until its lease ends', async (t) => {
  const { owner, other, advance } = await tabsWithoutLocks(t);
  const claim = await owner.claimJob('one', 'tab-a', 100);
  assert.ok(claim);
  // 99 of the 100 ms have passed.
  advance(99);
  assert.equal(await other.claimJob('one', 'tab-b', 100), null);
  // The lease has now run its full 100 ms.
  advance(1);
  const takeover = await other.claimJob('one', 'tab-b', 100);
  assert.ok(takeover);
  assert.equal(await owner.completeJob('one', claim.generation, 'tab-a', session('one')), false);
  assert.equal(await other.completeJob('one', takeover.generation, 'tab-b', session('one')), true);
});

test('without Web Locks, a claim of the usual length lasts past the 20 seconds between renewals', async (t) => {
  const { owner, other, advance } = await tabsWithoutLocks(t);
  const claim = await owner.claimJob('one', 'tab-a');
  assert.ok(claim);
  advance(20_000);
  assert.equal(await other.claimJob('one', 'tab-b'), null);
  assert.equal(await owner.renewClaim('one', claim.generation, 'tab-a'), true);
  advance(20_000);
  assert.equal(await other.claimJob('one', 'tab-b'), null);
});

test('without Web Locks, renewing a claim keeps other tabs off the job for a whole new lease', async (t) => {
  const { owner, other, advance } = await tabsWithoutLocks(t);
  const claim = await owner.claimJob('one', 'tab-a', 100);
  assert.ok(claim);
  advance(90);
  assert.equal(await owner.renewClaim('one', claim.generation, 'tab-a', 100), true);
  // Renewed at 90 ms for 100 ms, the lease ends at 190 ms; the first one would have ended at 100.
  advance(99);
  assert.equal(await other.claimJob('one', 'tab-b', 100), null);
  await other.recover();
  assert.equal((await owner.getJobRecord('one')).job.status, 'analyzing');
  advance(1);
  assert.ok(await other.claimJob('one', 'tab-b', 100));
});

test('without Web Locks, a tab that wakes after its lease ended and renews it keeps its job', async (t) => {
  const { owner, other, advance } = await tabsWithoutLocks(t);
  const claim = await owner.claimJob('one', 'tab-a', 100);
  assert.ok(claim);
  // Asleep until 500 ms, 400 ms past the lease. The renewal counts from then, so it ends at 600 ms.
  advance(500);
  assert.equal(await owner.renewClaim('one', claim.generation, 'tab-a', 100), true);
  advance(99);
  assert.equal(await other.claimJob('one', 'tab-b', 100), null);
  assert.equal(await owner.completeJob('one', claim.generation, 'tab-a', session('one')), true);
});

test('without Web Locks, opening another tab interrupts only a job whose lease has ended', async (t) => {
  const { owner, open, advance } = await tabsWithoutLocks(t);
  assert.ok(await owner.claimJob('one', 'tab-a', 100));
  advance(99);
  await (await open()).recover();
  assert.equal((await owner.getJobRecord('one')).job.status, 'analyzing');
  advance(1);
  await (await open()).recover();
  const { job } = await owner.getJobRecord('one');
  assert.equal(job.status, 'error');
  assert.equal(job.error?.code, 'INTERRUPTED');
});

test('an interrupted job keeps its name, label and Practice record for the retry', async (t) => {
  const { store, advance } = await setup();
  t.after(() => store.close());
  const details = {
    id: 'one',
    filename: 'morning.wav',
    label: 'Morning',
    created_at: '2026-09-22T08:00:00Z',
    input: { record_id: 'take' },
  };
  await store.createJob({ ...details, status: 'queued' }, new Blob(['recording']), provenance);
  await (await store.claimJob('one', 'closed-tab', 100))!.release();
  advance(100);
  await store.recover();
  const { status, error, ...kept } = await store.getJob('one');
  assert.equal(status, 'error');
  assert.equal(error?.code, 'INTERRUPTED');
  assert.deepEqual(kept, details);
  await store.submitHeldJob('one');
  const retry = await store.claimJob('one', 'tab-a');
  assert.ok(retry);
  t.after(retry.release);
  assert.deepEqual(retry.job, { ...details, status: 'analyzing' });
});

test('a job canceled before its analysis starts is not claimed, and any tab can retry it', async (t) => {
  const { store, options } = await setup();
  const other = await openBrowserStore(options);
  t.after(() => store.close());
  t.after(() => other.close());
  await store.createJob({ id: 'one', status: 'queued' }, new Blob(['recording']), provenance);
  await other.cancelJob('one');
  assert.equal(await store.claimJob('one', 'tab-a'), null);
  assert.equal((await store.getJob('one')).error?.code, 'CANCELLED');
  await other.submitHeldJob('one');
  const retry = await other.claimJob('one', 'tab-b');
  assert.ok(retry, 'the refused claim must not keep the job locked');
  assert.equal(await other.completeJob('one', retry.generation, 'tab-b', session('one')), true);
  await retry.release();
});

test('a recording that could not be read once fails its job and can be retried from another tab', async (t) => {
  const { store, options, blobs } = await setup();
  const other = await openBrowserStore(options);
  t.after(() => store.close());
  t.after(() => other.close());
  await store.createJob({ id: 'one', status: 'queued' }, new Blob(['recording']), provenance);
  const unreadable = t.mock.method(blobs, 'get', async () => {
    throw new DOMException('The file could not be read', 'NotReadableError');
  });
  await assert.rejects(store.claimJob('one', 'tab-a'), { code: 'RECORDING_UNREADABLE' });
  unreadable.mock.restore();
  const failed = await store.getJob('one');
  assert.equal(failed.status, 'error');
  assert.equal(failed.error?.code, 'RECORDING_UNREADABLE');
  await other.submitHeldJob('one');
  const retry = await other.claimJob('one', 'tab-b');
  assert.ok(retry, 'the failed claim must not keep the job locked');
  assert.equal(await retry.audio.text(), 'recording');
  await retry.release();
});

test('a tab analyzing a job hears at its next renewal that another tab canceled it', async (t) => {
  const { store, options } = await setup();
  const other = await openBrowserStore(options);
  t.after(() => store.close());
  t.after(() => other.close());
  await store.createJob({ id: 'one', status: 'queued' }, new Blob(['recording']), provenance);
  const claim = await store.claimJob('one', 'tab-a');
  assert.ok(claim);
  t.after(claim.release);
  assert.equal(await store.renewClaim('one', claim.generation, 'tab-a'), true);
  await other.cancelJob('one');
  assert.equal(await store.renewClaim('one', claim.generation, 'tab-a'), false);
  assert.equal((await store.getJob('one')).error?.code, 'CANCELLED');
});
