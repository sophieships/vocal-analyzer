// Preferences saved while Home and Studio had saved layouts, read back from the device and from a backup.
import assert from 'node:assert/strict';
import test from 'node:test';
import {
  rewriteArchive,
  saved,
  setup,
  restoredRecordings,
  session,
  provenance,
} from './browser-store-fixture';
import { setup as applicationSetup } from './browser-application-fixture';
import { createBrowserApplication } from '../../web/app/application/browser';
import type { PrefsStore } from '../../web/app/prefs';
import { openBrowserStore } from '../../web/app/storage/store';
import { request, transaction } from '../../web/app/storage/database';
import { restoreArchive, undoRestore } from '../../web/app/storage/restore';

test('replacing a goal reference preserves others and deleting a recording clears all its links', async (t) => {
  const { store } = await setup();
  t.after(() => store.close());
  await saved(store, 'one');
  await saved(store, 'two');
  await store.patchPreferences(
    { reference_recordings: { feminine_reference: 'one', androgynous_reference: 'one' } },
    0
  );
  const changed = await store.patchPreferences(
    { reference_recordings: { feminine_reference: 'two', custom_tracking_only: 'one' } },
    1
  );
  assert.deepEqual(changed.value.reference_recordings, {
    androgynous_reference: 'one',
    custom_tracking_only: 'one',
    feminine_reference: 'two',
  });
  let notifications = 0;
  store.subscribe((change) => {
    if (change.kind === 'preferences') notifications++;
  });
  await store.patchPreferences({ reference_recordings: { feminine_reference: 'two' } }, 2);
  await store.deleteSession('one');
  assert.equal(notifications, 1);
  const remaining = await store.getPreferences();
  assert.deepEqual(remaining.value.reference_recordings, { feminine_reference: 'two' });
  await assert.rejects(
    store.patchPreferences({ reference_recordings: { feminine_reference: null } }, 2),
    { code: 'PREFERENCES_CONFLICT' }
  );
  await store.patchPreferences(
    { reference_recordings: { feminine_reference: null } },
    remaining.revision
  );
  assert.deepEqual((await store.getPreferences()).value.reference_recordings, {});
});

test('a moved or deleted reference refreshes the editing cache in both tabs', {
  timeout: 5000,
}, async (t) => {
  Object.assign(globalThis, { window: { location: { origin: 'http://localhost' } } });
  t.after(() => {
    Reflect.deleteProperty(globalThis, 'window');
  });
  const { createStore } = await import('../../web/app/prefs');
  const { context, options } = await applicationSetup();
  context.store.close();
  const channel = crypto.randomUUID();
  async function tab() {
    const store = await openBrowserStore({ ...options, channel: new BroadcastChannel(channel) });
    const operations = createBrowserApplication({ ...context, store });
    const prefs = createStore({ operations });
    t.after(() => {
      operations.dispose();
      store.close();
    });
    return { store, prefs };
  }
  const first = await tab();
  const other = await tab();
  await saved(first.store, 'one');
  await first.store.patchPreferences({ reference_recordings: { feminine_reference: 'one' } }, 0);
  const caches = [first.prefs, other.prefs];
  await Promise.all(caches.map((prefs) => prefs.load()));

  function waitForReference(prefs: PrefsStore, expected: string | undefined) {
    return new Promise<void>((resolve) => {
      const unsubscribe = prefs.subscribe((value) => {
        if (value?.reference_recordings?.feminine_reference !== expected) return;
        unsubscribe();
        resolve();
      });
    });
  }
  const moved = caches.map((prefs) => waitForReference(prefs, 'two'));
  await first.store.createJob({ id: 'two', status: 'queued' }, new Blob(['recording']), {
    ...provenance,
    rerun_of: 'one',
  });
  const claim = await first.store.claimJob('two', 'owner');
  assert.ok(claim);
  await first.store.completeJob('two', claim.generation, 'owner', session('two'));
  await Promise.all(moved);
  await other.prefs.patch({ display: { resonance_unit: 'vtl_cm' } });

  const cleared = caches.map((prefs) => waitForReference(prefs, undefined));
  await other.store.deleteSession('two');
  await Promise.all(cleared);
  await first.prefs.patch({ reading_passage: { mode: 'custom', text: 'A new passage.' } });
  const current = await other.store.getPreferences();
  assert.deepEqual(current.value.reference_recordings, {});
  assert.equal(current.value.display?.resonance_unit, 'vtl_cm');
  assert.equal(current.value.reading_passage?.text, 'A new passage.');
});

test('restore skips a deleted reference and undo drops the imported link', async (t) => {
  const source = await setup();
  const target = await setup();
  t.after(() => {
    source.store.close();
    target.store.close();
  });
  await saved(source.store);
  await saved(source.store, 'removed');
  await source.store.patchPreferences(
    {
      reference_recordings: { androgynous_reference: 'one', masculine_reference: 'removed' },
    },
    0
  );
  await saved(target.store, 'removed');
  await target.store.deleteSession('removed');
  const restored = await restoreArchive(target.store, await source.store.exportArchive(), {
    duplicates: 'skip',
  });
  assert.deepEqual((await target.store.getPreferences()).value.reference_recordings, {
    androgynous_reference: 'one',
  });
  await undoRestore(target.store, restored.restore_id!);
  assert.deepEqual((await target.store.getPreferences()).value.reference_recordings ?? {}, {});
});

test('backup references to local recordings must identify the same take', async (t) => {
  const source = await setup();
  const target = await setup();
  t.after(() => {
    source.store.close();
    target.store.close();
  });
  await saved(source.store);
  await saved(source.store, 'two');
  await saved(target.store);
  await saved(target.store, 'two');
  await saved(target.store, 'local');
  await target.store.patchPreferences(
    { reference_recordings: { masculine_reference: 'local' } },
    0
  );
  const archive = await rewriteArchive(await source.store.exportArchive(), (manifest) => {
    manifest.preferences.reference_recordings = {
      androgynous_reference: 'one',
      masculine_reference: 'two',
      feminine_reference: 'local',
    };
    const other = manifest.sessions.find((row) => row.session.id === 'two');
    assert.ok(other);
    other.session.timestamp = '2020-01-01T12:00:00Z';
  });
  await restoredRecordings(target.store, archive, { duplicates: 'skip' });
  assert.deepEqual((await target.store.getPreferences()).value.reference_recordings, {
    masculine_reference: 'local',
    androgynous_reference: 'one',
  });
});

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
  const archive = await rewriteArchive(await source.store.exportArchive(), (manifest) => {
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
