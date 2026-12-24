// Settings' device operations over the browser store: unindexed files and backup restore.
import assert from 'node:assert/strict';
import test from 'node:test';
import { IDBFactory } from 'fake-indexeddb';
import { saved, setup } from './browser-store-fixture';
import { openBrowserStore } from '../../web/app/storage/store';
import { createDeviceOperations } from '../../web/app/application/device';
import type { PackageInstaller } from '../../web/app/packages/installer';
import type { BrowserSpeakerInference } from '../../web/app/inference/speaker';

function deviceFor(store: Awaited<ReturnType<typeof openBrowserStore>>) {
  return createDeviceOperations({
    store,
    packages: {} as PackageInstaller,
    speaker: {} as BrowserSpeakerInference,
    release: {
      runtimeId: 'runtime',
      runtimeManifestUrl: '/m',
      runtimeManifestSha256: '0'.repeat(64),
      runtimeTransferBytes: {},
      noticesUrl: '/n',
      sourcesUrl: '/s',
    },
  });
}

test('settings device operations download and delete only files that still have no database entry', async () => {
  const { store, blobs } = await setup();
  await saved(store);
  const recording = [...blobs.files.keys()];
  store.close();
  const rebuilt = await openBrowserStore({ indexedDB: new IDBFactory(), blobs, channel: null });
  await saved(rebuilt, 'kept');
  const device = deviceFor(rebuilt);
  assert.deepEqual(device.unindexedFiles(), recording);
  assert.equal(await (await device.readUnindexedFile(recording[0])).text(), 'recording');
  const keptAudio = (await rebuilt.getSessionRecord('kept')).audioId!;
  await assert.rejects(device.readUnindexedFile(keptAudio), { code: 'NOT_FOUND' });
  await device.removeUnindexedFiles([...recording, keptAudio]);
  assert.deepEqual(device.unindexedFiles(), []);
  assert.deepEqual([...blobs.files.keys()], [keptAudio]);
  assert.equal(await (await rebuilt.sessionAudio('kept')).text(), 'recording');
  rebuilt.close();
});

test('settings backup restore skips recordings already here, checks before it writes, and undoes', async () => {
  const source = await setup();
  for (const id of ['one', 'two']) await saved(source.store, id);
  const target = await setup();
  await saved(target.store, 'one');
  const device = deviceFor(target.store);
  const backup = await source.store.exportArchive();
  const counts = {
    sessions: 1,
    unfinished_analyses: 0,
    practice_records: 0,
    speaker_references: 0,
  };
  const none = { sessions: 0, unfinished_analyses: 0, practice_records: 0, speaker_references: 0 };
  const checked = await device.restoreBackup(backup, { dryRun: true });
  assert.deepEqual(checked, {
    dry_run: true,
    restore_id: null,
    backup_version: 4,
    added: counts,
    skipped: counts,
    replaced: [],
  });
  assert.deepEqual(
    (await target.store.listSessionSummaries()).map((row) => row.summary.id),
    ['one']
  );
  const applied = await device.restoreBackup(backup);
  assert.deepEqual({ ...applied, restore_id: null }, { ...checked, dry_run: false });
  assert.deepEqual(
    (await target.store.listSessionSummaries()).map((row) => row.summary.id).sort(),
    ['one', 'two']
  );
  assert.deepEqual(await device.undoRestore(applied.restore_id!), {
    removed: { recordings: 1, practice_records: 0, speaker_references: 0 },
    kept: [],
  });
  assert.deepEqual(
    (await target.store.listSessionSummaries()).map((row) => row.summary.id),
    ['one']
  );
  await assert.rejects(device.undoRestore(applied.restore_id!), {
    code: 'RESTORE_UNDO_UNAVAILABLE',
  });
  const restored = await setup();
  assert.deepEqual(
    (await deviceFor(restored.store).restoreBackup(await device.exportBackup())).added,
    { ...none, sessions: 1 }
  );
  source.store.close();
  target.store.close();
  restored.store.close();
});
