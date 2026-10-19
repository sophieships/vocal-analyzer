import assert from 'node:assert/strict';
import test from 'node:test';
import { setup, terminal } from './browser-application-fixture';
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

test('a person with no recordings starts on tracking only, and their first recording keeps it', async () => {
  const {context} = await setup();
  const app = createBrowserApplication(context);
  const first = await app.getConfig();
  assert.deepEqual([first.goal_profile, first.goal_profile_chosen, first.goal_profile_origin, first.analysis_settings.goal_profile],
    ['custom_tracking_only', false, 'tracking_default', 'custom_tracking_only']);
  const accepted = await app.startAnalysis(new File(['source'], 'voice.wav', {type: 'audio/wav'}), {});
  assert.equal(await terminal(app, accepted.job_id), 'done');
  const later = await createBrowserApplication(context).getConfig();
  assert.deepEqual([later.goal_profile, later.goal_profile_chosen, later.goal_profile_origin],
    ['custom_tracking_only', false, 'tracking_default']);
  app.dispose(); context.store.close();
});

test('a person with recordings and no chosen goal keeps the old feminine default until they choose', async () => {
  const {context} = await setup();
  const writer = createBrowserApplication(context);
  const accepted = await writer.startAnalysis(new File(['source'], 'voice.wav', {type: 'audio/wav'}), {});
  assert.equal(await terminal(writer, accepted.job_id), 'done');
  writer.dispose();
  // An unchosen config from before tracking only, as the old Settings saved it.
  await context.store.putSetting('app-config', {goal_profile: 'feminine_reference', goal_profile_chosen: false});
  const app = createBrowserApplication(context);
  const settled = await app.getConfig();
  assert.deepEqual([settled.goal_profile, settled.goal_profile_chosen, settled.goal_profile_origin, settled.analysis_settings.goal_profile],
    ['feminine_reference', true, 'legacy_default', 'feminine_reference']);
  await app.updateConfig({goal_profile: 'feminine_reference'});
  const kept = await app.getConfig();
  assert.deepEqual([kept.goal_profile, kept.goal_profile_chosen, kept.goal_profile_origin], ['feminine_reference', true, null]);
  app.dispose(); context.store.close();
});

test('a config saved before the chosen flag counts as chosen unless it holds the old feminine default', async () => {
  const {context} = await setup();
  const app = createBrowserApplication(context);
  await context.store.putSetting('app-config', {goal_profile: 'masculine_reference'});
  const masculine = await app.getConfig();
  assert.deepEqual([masculine.goal_profile, masculine.goal_profile_chosen, masculine.goal_profile_origin],
    ['masculine_reference', true, null]);
  await context.store.putSetting('app-config', {goal_profile: 'feminine_reference'});
  const feminine = await app.getConfig();
  assert.deepEqual([feminine.goal_profile, feminine.goal_profile_chosen, feminine.goal_profile_origin],
    ['custom_tracking_only', false, 'tracking_default']);
  app.dispose(); context.store.close();
});
