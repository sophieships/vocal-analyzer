// Preferences saved while Home and Studio had saved layouts, read back from the device and from a backup.
import assert from 'node:assert/strict';
import test from 'node:test';
import { rewriteArchive, saved, setup, restoredRecordings } from './browser-store-fixture';
import { request, transaction } from '../../web/app/storage/database';

test('switching to Standard keeps the custom passage in browser preferences', async () => {
  const { store } = await setup();
  await store.patchPreferences(
    { reading_passage: { mode: 'custom', text: 'Buses stop here.' } },
    0
  );
  await store.patchPreferences(
    { reading_passage: { mode: 'standard', text: 'Buses stop here.' } },
    1
  );
  await assert.rejects(
    store.patchPreferences({ reading_passage: { mode: 'custom', text: 'a'.repeat(501) } }, 2)
  );
  assert.deepEqual((await store.getPreferences()).value.reading_passage, {
    mode: 'standard',
    text: 'Buses stop here.',
  });
  store.close();
});

test('preferences saved with Home and Studio layouts read and save without them', async () => {
  const { store } = await setup();
  const value = {
    schema_version: 2,
    layout: {
      home: [{ id: 'hero', type: 'hero' }],
      studio: [{ id: 'bay', type: 'patch_bay', fields: ['f0'] }],
      practice: [{ id: 'ring', type: 'ring', fields: ['f0'] }],
    },
  };
  await transaction(store.database, ['preferences'], 'readwrite', async (tx) =>
    request(tx.objectStore('preferences').put({ revision: 4, value }, 'current'))
  );
  assert.deepEqual((await store.getPreferences()).value.layout, {
    practice: [{ id: 'ring', type: 'ring', fields: ['f0'] }],
  });
  const patched = await store.patchPreferences({ display: { resonance_unit: 'vtl_cm' } }, 4);
  assert.deepEqual(patched.value.layout, {
    practice: [{ id: 'ring', type: 'ring', fields: ['f0'] }],
  });
  store.close();
});

test('a backup whose preferences carry Home and Studio layouts imports its other preferences', async () => {
  const source = await setup();
  await saved(source.store);
  const archive = await rewriteArchive(await source.store.exportArchive(), (manifest: any) => {
    manifest.preferences.layout = {
      home: [{ id: 'hero', type: 'hero' }],
      studio: [{ id: 'transcript', type: 'transcript' }],
      practice: [{ id: 'ring', type: 'ring', fields: ['formant_dispersion'] }],
    };
  });
  const target = await setup();
  assert.deepEqual(await restoredRecordings(target.store, archive), { added: 1, skipped: 0 });
  assert.deepEqual((await target.store.getPreferences()).value.layout, {
    practice: [{ id: 'ring', type: 'ring', fields: ['formant_dispersion'] }],
  });
  source.store.close();
  target.store.close();
});
