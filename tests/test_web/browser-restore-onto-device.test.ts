// Restoring a backup in the browser version onto a device that already holds some of it:
// which goal references and recordings the device has afterwards (web/app/storage/restore-plan.ts).
import assert from 'node:assert/strict';
import test from 'node:test';
import { jobProvenance, saved, setup } from './browser-store-fixture';
import { restoreArchive } from '../../web/app/storage/restore';

const none = { sessions: 0, unfinished_analyses: 0, practice_records: 0, speaker_references: 0 };

test('a restore brings back the goal reference of a recording this device already has', async () => {
  const source = await setup();
  await saved(source.store, 'original');
  await source.store.patchPreferences(
    { reference_recordings: { masculine_reference: 'original' } },
    0
  );
  const backup = await source.store.exportArchive();
  source.store.close();
  // The same take: same identity, date and audio, but not chosen as a reference here.
  const { store } = await setup();
  await saved(store, 'original');

  const restored = await restoreArchive(store, backup, { duplicates: 'skip' });

  // The one recording in the backup is skipped, and the reference section is the one thing replaced.
  assert.deepEqual(restored.added, none);
  assert.deepEqual(restored.skipped, { ...none, sessions: 1 });
  assert.deepEqual(restored.replaced, ['preferences.reference_recordings']);
  assert.deepEqual((await store.getPreferences()).value.reference_recordings, {
    masculine_reference: 'original',
  });
  store.close();
});

test("a backup reference to a recording deleted here leaves this device's reference in place", async () => {
  const source = await setup();
  await saved(source.store, 'original');
  await source.store.patchPreferences(
    { reference_recordings: { masculine_reference: 'original' } },
    0
  );
  const backup = await source.store.exportArchive();
  source.store.close();
  const { store } = await setup();
  await saved(store, 'original');
  await store.deleteSession('original');
  await saved(store, 'mine');
  await store.patchPreferences(
    { reference_recordings: { masculine_reference: 'mine' } },
    (await store.getPreferences()).revision
  );

  const restored = await restoreArchive(store, backup, { duplicates: 'skip' });

  assert.deepEqual(restored.replaced, []);
  assert.deepEqual((await store.getPreferences()).value.reference_recordings, {
    masculine_reference: 'mine',
  });
  assert.deepEqual(await store.listSessionIds(), ['mine']);
  store.close();
});

test('a finished recording is not restored beside its own unfinished analysis', async () => {
  const source = await setup();
  await saved(source.store, 'take');
  const backup = await source.store.exportArchive();
  source.store.close();
  const { store } = await setup();
  await store.createJob({ id: 'take', status: 'held' }, new Blob(['recording']), jobProvenance);

  await assert.rejects(restoreArchive(store, backup), { code: 'ARCHIVE_DUPLICATE' });
  const restored = await restoreArchive(store, backup, { duplicates: 'skip' });

  assert.deepEqual(restored.added, none);
  assert.deepEqual(restored.skipped, { ...none, sessions: 1 });
  assert.deepEqual(await store.listSessionIds(), []);
  assert.equal((await store.getJobRecord('take')).job.status, 'held');
  store.close();
});
