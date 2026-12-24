// Undoing a restored backup in the browser version (web/app/storage/restore.ts).
import assert from 'node:assert/strict';
import test from 'node:test';
import { jobProvenance, pitchBand, saved, setup } from './browser-store-fixture';
import { practiceRecord } from './practice-record-fixture';
import { openBrowserStore } from '../../web/app/storage/store';
import { restoreArchive, undoRestore } from '../../web/app/storage/restore';
import { request, transaction } from '../../web/app/storage/database';
import { validate } from '../../web/app/application/contracts';
import catalogs from '../../web/app/application/catalog.json';

const practice = (id: string) => validate('PracticeRecord', practiceRecord(id));

test('undo removes every added item and leaves no tombstone, so the backup restores again', async () => {
  const source = await setup();
  await saved(source.store);
  await source.store.createJob(
    { id: 'failed', status: 'queued' },
    new Blob(['failed audio'], { type: 'audio/wav' }),
    jobProvenance
  );
  await source.store.cancelJob('failed');
  await source.store.createPracticeRecord(practice('drill'));
  await source.store.putSetting('speaker-references', [
    { name: 'me', created_at: '2026-09-22T00:00:00Z', speaker: { embedding: [1] } },
  ]);
  await source.store.putSetting('speaker-embeddings', [
    { session_id: 'one', speaker: { embedding: [2] } },
  ]);
  const backup = await source.store.exportArchive();
  const target = await setup();
  await target.store.putSetting('speaker-references', [
    { name: 'here', created_at: '2026-09-01T00:00:00Z', speaker: { embedding: [3] } },
  ]);

  const added = { sessions: 1, unfinished_analyses: 1, practice_records: 1, speaker_references: 1 };
  const restored = await restoreArchive(target.store, backup);
  assert.deepEqual(restored.added, added);
  assert.deepEqual(await target.store.getSetting('speaker-embeddings'), [
    { session_id: 'one', speaker: { embedding: [2] } },
  ]);
  assert.deepEqual(await undoRestore(target.store, restored.restore_id!), {
    removed: { recordings: 2, practice_records: 1, speaker_references: 1 },
    kept: [],
  });
  assert.deepEqual(await target.store.listSessionSummaries(), []);
  assert.deepEqual(await target.store.listJobs(), []);
  assert.deepEqual(await target.store.listPracticeRecords(), []);
  assert.deepEqual(await target.store.getSetting('speaker-references'), [
    { name: 'here', created_at: '2026-09-01T00:00:00Z', speaker: { embedding: [3] } },
  ]);
  assert.deepEqual(await target.store.getSetting('speaker-embeddings'), []);
  assert.equal(target.blobs.files.size, 0);

  assert.deepEqual((await restoreArchive(target.store, backup)).added, added);
  assert.equal(await (await target.store.sessionAudio('one')).text(), 'recording');
  source.store.close();
  target.store.close();
});

test('a recording deleted after the restore stays deleted, and the undo counts only what it removed', async () => {
  const source = await setup();
  for (const id of ['one', 'two']) await saved(source.store, id);
  const target = await setup();
  const restored = await restoreArchive(target.store, await source.store.exportArchive());
  await target.store.deleteSession('one');
  assert.deepEqual((await undoRestore(target.store, restored.restore_id!)).removed, {
    recordings: 1,
    practice_records: 0,
    speaker_references: 0,
  });
  await assert.rejects(restoreArchive(target.store, await source.store.exportArchive()), {
    code: 'SESSION_DELETED',
  });
  source.store.close();
  target.store.close();
});

test("undo in one tab leaves another tab's later restore alone", async () => {
  const firstBackup = await setup();
  await saved(firstBackup.store, 'first');
  const secondBackup = await setup();
  await saved(secondBackup.store, 'second');
  const target = await setup();
  const otherTab = await openBrowserStore(target.options);
  const ids = async () =>
    (await target.store.listSessionSummaries()).map((row) => row.summary.id).sort();

  const first = await restoreArchive(target.store, await firstBackup.store.exportArchive());
  const second = await restoreArchive(otherTab, await secondBackup.store.exportArchive());
  await assert.rejects(undoRestore(target.store, first.restore_id!), {
    code: 'RESTORE_UNDO_UNAVAILABLE',
    status: 409,
  });
  assert.deepEqual(await ids(), ['first', 'second']);

  assert.equal((await undoRestore(otherTab, second.restore_id!)).removed.recordings, 1);
  assert.deepEqual(await ids(), ['first']);
  for (const { store } of [firstBackup, secondBackup, target]) store.close();
  otherTab.close();
});

test('undo refuses a journal of a newer version and changes nothing', async () => {
  const source = await setup();
  await source.store.patchPreferences({ target_overrides: { pitch: { low: 160, high: 220 } } }, 0);
  const target = await setup();
  const restored = await restoreArchive(target.store, await source.store.exportArchive());
  await transaction(
    target.store.database,
    ['preferences'],
    'readwrite',
    async (tx: IDBTransaction) => {
      const journal = await request(tx.objectStore('preferences').get('last-restore'));
      assert.equal(journal.version, 2);
      await request(tx.objectStore('preferences').put({ ...journal, version: 3 }, 'last-restore'));
    }
  );
  await assert.rejects(undoRestore(target.store, restored.restore_id!), {
    code: 'RESTORE_UNDO_UNAVAILABLE',
    status: 409,
  });
  assert.deepEqual(await pitchBand(target.store), { low: 160, high: 220 });
  source.store.close();
  target.store.close();
});

test("undo reads a journal written in version 2's shape", async () => {
  const source = await setup();
  await saved(source.store);
  await source.store.patchPreferences({ target_overrides: { pitch: { low: 160, high: 220 } } }, 0);
  const target = await setup();
  await target.store.patchPreferences({ target_overrides: { pitch: { low: 170, high: 230 } } }, 0);
  await restoreArchive(target.store, await source.store.exportArchive());
  // Version 2, written out by hand: a change to the journal's fields fails this test until it
  // gets a version of its own. applied_at is the store clock's time of the restore.
  const journal = {
    version: 2,
    restore_id: 'this restore',
    created_at: '2026-11-01T12:00:00.000Z',
    applied_at: new Date(1000).toISOString(),
    sessions: ['one'],
    jobs: [],
    practice_records: [],
    references: [],
    replaced: ['preferences.target_overrides'],
    preferences: {
      before: { schema_version: 2, target_overrides: { pitch: { low: 170, high: 230 } } },
      after: { schema_version: 2, target_overrides: { pitch: { low: 160, high: 220 } } },
    },
    config: { stored: false, before: catalogs.config, after: catalogs.config },
  };
  await transaction(target.store.database, ['preferences'], 'readwrite', async (tx) => {
    await request(tx.objectStore('preferences').put(journal, 'last-restore'));
  });
  assert.deepEqual(await undoRestore(target.store, 'this restore'), {
    removed: { recordings: 1, practice_records: 0, speaker_references: 0 },
    kept: [],
  });
  assert.deepEqual(await pitchBand(target.store), { low: 170, high: 230 });
  assert.deepEqual(await target.store.listSessionSummaries(), []);
  source.store.close();
  target.store.close();
});

/** A device with a backup of one saved session and one practice record restored on it. */
async function restoredDevice() {
  const source = await setup();
  await saved(source.store);
  await source.store.createPracticeRecord(practice('drill'));
  const target = await setup();
  const { restore_id } = await restoreArchive(target.store, await source.store.exportArchive());
  source.store.close();
  return { ...target, restoreId: restore_id! };
}
const listed = async (store: Awaited<ReturnType<typeof setup>>['store']) => [
  ...(await store.listSessionSummaries()).map((row) => row.summary.id),
  ...(await store.listPracticeRecords()).map((row) => row.id),
];
const journalRow = (store: Awaited<ReturnType<typeof setup>>['store']) =>
  transaction(store.database, ['preferences'], 'readonly', (tx) =>
    request(tx.objectStore('preferences').get('last-restore'))
  );
const expired = {
  code: 'RESTORE_UNDO_UNAVAILABLE',
  status: 409,
  message: 'This restore is kept and can no longer be undone.',
};

test('undo 30 s after the restore removes what it added', async () => {
  const target = await restoredDevice();
  target.advance(30_000);
  assert.deepEqual((await undoRestore(target.store, target.restoreId)).removed, {
    recordings: 1,
    practice_records: 1,
    speaker_references: 0,
  });
  assert.deepEqual(await listed(target.store), []);
  target.store.close();
});

test('undo 61 s after the restore is refused, keeps the restore and removes the journal', async () => {
  const target = await restoredDevice();
  target.advance(61_000);
  await assert.rejects(undoRestore(target.store, target.restoreId), expired);
  assert.deepEqual(await listed(target.store), ['one', 'drill']);
  assert.equal(await journalRow(target.store), undefined);
  target.store.close();
});

test('undo of a journal written without applied_at is refused', async () => {
  const target = await restoredDevice();
  await transaction(
    target.store.database,
    ['preferences'],
    'readwrite',
    async (tx: IDBTransaction) => {
      const prefs = tx.objectStore('preferences');
      const { applied_at: _, ...journal } = await request(prefs.get('last-restore'));
      await request(prefs.put(journal, 'last-restore'));
    }
  );
  await assert.rejects(undoRestore(target.store, target.restoreId), expired);
  assert.deepEqual(await listed(target.store), ['one', 'drill']);
  assert.equal(await journalRow(target.store), undefined);
  target.store.close();
});
