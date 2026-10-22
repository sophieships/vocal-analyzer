import assert from 'node:assert/strict';
import test from 'node:test';
import { setup } from './browser-application-fixture';
import { createBrowserApplication } from '../../web/app/application/browser';
import catalog from '../../web/app/application/catalog.json';

test('the goal profile counts as chosen only once an update names it', async () => {
  const {context} = await setup();
  const app = createBrowserApplication(context);
  assert.equal((await app.getConfig()).goal_profile_chosen, false);
  await app.updateConfig({show_classification: false});
  assert.equal((await app.getConfig()).goal_profile_chosen, false);
  assert.equal((await app.getConfig()).analysis_settings.pitch_floor, 75);
  await app.updateConfig({pitch_floor: 65});
  assert.equal((await app.getConfig()).analysis_settings.pitch_floor, 65);
  assert.equal((await app.getConfig()).goal_profile_chosen, false);
  await app.updateConfig({goal_profile: 'custom_tracking_only'});
  const config = await app.getConfig();
  assert.equal(config.goal_profile_chosen, true);
  assert.equal(config.goal_profile, 'custom_tracking_only');
  const {goal_profile_chosen: _, ...legacy} = catalog.config;
  await context.store.putSetting('app-config', legacy);
  assert.equal((await app.getConfig()).goal_profile_chosen, true, 'a config saved before the flag existed holds a choice');
  app.dispose(); context.store.close();
});

test('saved analysis defaults persist beside later config changes, and an invalid pair is refused', async () => {
  const {context} = await setup();
  const app = createBrowserApplication(context);
  await app.updateConfig({pitch_floor: 90, pitch_ceiling: 450, formant_mode: 'whole', sibilant_method: 'off'});
  await app.updateConfig({goal_profile: catalog.config.goal_profile});
  const settings = (await app.getConfig()).analysis_settings;
  assert.deepEqual([settings.pitch_floor, settings.pitch_ceiling, settings.formant_mode, settings.sibilant_method],
    [90, 450, 'whole', 'off']);
  await assert.rejects(app.updateConfig({pitch_floor: 500}), {code: 'CONTRACT_INVALID'});
  assert.equal((await app.getConfig()).analysis_settings.pitch_floor, 90, 'a rejected update leaves the saved value');
  app.dispose(); context.store.close();
});
