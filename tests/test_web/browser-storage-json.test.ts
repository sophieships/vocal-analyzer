import assert from 'node:assert/strict';
import test from 'node:test';
import vm from 'node:vm';
import { setup } from './browser-store-fixture';

// The jsdom harnesses run the application with Node's structuredClone, so the
// objects it clones belong to another realm than the application's code.
test('a setting whose objects were made in another realm is stored and read back', async () => {
  const { store } = await setup();
  const foreign = vm.runInNewContext(
    '({analysis_settings: {goal_profile: "custom_tracking_only"}, tags: [{a: 1}]})'
  );
  assert.notEqual(Object.getPrototypeOf(foreign), Object.prototype);
  await store.putSetting('app-config', foreign);
  assert.deepEqual(await store.getSetting('app-config'), {
    analysis_settings: { goal_profile: 'custom_tracking_only' },
    tags: [{ a: 1 }],
  });
});

test('a setting holding a class instance or a non-finite number is rejected', async () => {
  const { store } = await setup();
  class Profile {
    key = 'feminine_reference';
  }
  await assert.rejects(store.putSetting('app-config', { profile: new Profile() }), {
    code: 'ARCHIVE_INVALID',
  });
  await assert.rejects(store.putSetting('app-config', { pitch: Number.NaN }), {
    code: 'ARCHIVE_INVALID',
  });
  assert.equal(await store.getSetting('app-config'), undefined);
});
