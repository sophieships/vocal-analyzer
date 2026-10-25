// Settings' device operations over the browser store: unindexed files and backup import.
import assert from 'node:assert/strict';
import test from 'node:test';
import { IDBFactory } from 'fake-indexeddb';
import { saved, setup } from './browser-store-fixture';
import { openBrowserStore } from '../../web/app/storage/store';
import { createDeviceOperations } from '../../web/app/application/device';
import type { PackageInstaller } from '../../web/app/packages/installer';
import type { TakeRecovery } from '../../web/app/worker/take-recovery';

function deviceFor(store: Awaited<ReturnType<typeof openBrowserStore>>) {
  return createDeviceOperations({ store, packages: {} as PackageInstaller, watchRuntimeDownload: () => () => {}, takes: {} as TakeRecovery,
    release: { runtimeId: 'runtime', runtimeManifestUrl: '/m', runtimeManifestSha256: '0'.repeat(64), noticesUrl: '/n', sourcesUrl: '/s' } });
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

test('settings backup import skips recordings already here instead of failing', async () => {
  const source = await setup();
  for (const id of ['one', 'two']) await saved(source.store, id);
  const target = await setup();
  await saved(target.store, 'one');
  const device = deviceFor(target.store);
  assert.deepEqual(await device.importBackup(await source.store.exportArchive()), { imported: 1, skipped: 1 });
  assert.deepEqual((await target.store.listSessionSummaries()).map(row => row.summary.id).sort(), ['one', 'two']);
  const restored = await setup();
  assert.deepEqual(await deviceFor(restored.store).importBackup(await device.exportBackup()), { imported: 2, skipped: 0 });
  source.store.close(); target.store.close(); restored.store.close();
});
