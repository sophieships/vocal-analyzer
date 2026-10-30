// Preferences saved while Home had a layout editor, read back from the device and from a backup.
import assert from 'node:assert/strict';
import test from 'node:test';
import { rewriteArchive, saved, setup } from './browser-store-fixture';
import { request, transaction } from '../../web/app/storage/database';

test('preferences saved with a Home layout read and save without it', async () => {
  const { store } = await setup();
  const value = { schema_version: 2, layout: { home: [{ id: 'hero', type: 'hero' }], practice: [{ id: 'ring', type: 'ring', fields: ['f0'] }] } };
  await transaction(store.database, ['preferences'], 'readwrite', async tx => request(tx.objectStore('preferences').put({ revision: 4, value }, 'current')));
  assert.deepEqual((await store.getPreferences()).value.layout, { practice: [{ id: 'ring', type: 'ring', fields: ['f0'] }] });
  const patched = await store.patchPreferences({ display: { resonance_unit: 'vtl_cm' } }, 4);
  assert.deepEqual(patched.value.layout, { practice: [{ id: 'ring', type: 'ring', fields: ['f0'] }] });
  store.close();
});

test('a backup whose preferences carry a Home layout imports its other preferences', async () => {
  const source = await setup();
  await saved(source.store);
  const archive = await rewriteArchive(await source.store.exportArchive(), (manifest: any) => {
    manifest.preferences.layout = { home: [{ id: 'hero', type: 'hero' }], practice: [{ id: 'ring', type: 'ring', fields: ['formant_dispersion'] }] };
  });
  const target = await setup();
  assert.deepEqual(await target.store.importArchive(archive), { imported: 1, skipped: 0 });
  assert.deepEqual((await target.store.getPreferences()).value.layout, { practice: [{ id: 'ring', type: 'ring', fields: ['formant_dispersion'] }] });
  source.store.close(); target.store.close();
});
