import assert from 'node:assert/strict';
import test from 'node:test';
import type { ReadingVowels } from '../../web/app/application/generated';
import { setup, terminal } from './browser-application-fixture';
import { createBrowserApplication } from '../../web/app/application/browser';
import catalog from '../../web/app/application/catalog.json';
import { restoreArchive } from '../../web/app/storage/restore';

test('the goal profile counts as chosen only once an update names it', async () => {
  const { context } = await setup();
  const app = createBrowserApplication(context);
  assert.equal((await app.getConfig()).goal_profile_chosen, false);
  await app.updateConfig({ show_classification: false });
  assert.equal((await app.getConfig()).goal_profile_chosen, false);
  assert.equal((await app.getConfig()).analysis_settings.pitch_floor, 75);
  await app.updateConfig({ pitch_floor: 65 });
  assert.equal((await app.getConfig()).analysis_settings.pitch_floor, 65);
  assert.equal((await app.getConfig()).goal_profile_chosen, false);
  await app.updateConfig({ goal_profile: 'custom_tracking_only' });
  const config = await app.getConfig();
  assert.equal(config.goal_profile_chosen, true);
  assert.equal(config.goal_profile, 'custom_tracking_only');
  const { goal_profile_chosen: _, ...legacy } = catalog.config;
  await context.store.putSetting('app-config', legacy);
  assert.equal(
    (await app.getConfig()).goal_profile_chosen,
    true,
    'a config saved before the flag existed holds a choice'
  );
  app.dispose();
  context.store.close();
});

test('a person with no recordings starts on tracking only, and their first recording keeps it', async () => {
  const { context } = await setup();
  const app = createBrowserApplication(context);
  const first = await app.getConfig();
  assert.deepEqual(
    [
      first.goal_profile,
      first.goal_profile_chosen,
      first.goal_profile_origin,
      first.analysis_settings.goal_profile,
    ],
    ['custom_tracking_only', false, 'tracking_default', 'custom_tracking_only']
  );
  assert.deepEqual((await app.getTargets()).targets, {
    pitch: null,
    resonance: null,
    expressiveness: null,
  });
  const accepted = await app.startAnalysis(
    new File(['source'], 'voice.wav', { type: 'audio/wav' }),
    {}
  );
  assert.equal(await terminal(app, accepted.job_id), 'done');
  const later = await createBrowserApplication(context).getConfig();
  assert.deepEqual(
    [later.goal_profile, later.goal_profile_chosen, later.goal_profile_origin],
    ['custom_tracking_only', false, 'tracking_default']
  );
  app.dispose();
  context.store.close();
});

test('settled configs survive backup export and import before a Settings save', async () => {
  for (const legacy of [false, true]) {
    const { context } = await setup();
    if (legacy)
      await context.store.putSetting('app-config', { goal_profile: 'feminine_reference' });
    const app = createBrowserApplication(context);
    await app.getConfig();
    const backup = await context.store.exportArchive();
    const destination = await setup();
    await restoreArchive(destination.context.store, backup);
    const restored = createBrowserApplication(destination.context);
    const config = await restored.getConfig();
    assert.equal(config.goal_profile, legacy ? 'feminine_reference' : 'custom_tracking_only');
    assert.equal(config.goal_profile_origin, legacy ? 'legacy_default' : 'tracking_default');
    assert.equal(config.goal_profile_chosen, legacy);
    assert.equal(config.show_classification, true);
    assert.equal(config.analysis_settings.pitch_floor, 75);
    app.dispose();
    context.store.close();
    restored.dispose();
    destination.context.store.close();
  }
});

test('a person with recordings and no chosen goal keeps the old feminine default until they choose', async () => {
  const { context } = await setup();
  const writer = createBrowserApplication(context);
  const accepted = await writer.startAnalysis(
    new File(['source'], 'voice.wav', { type: 'audio/wav' }),
    {}
  );
  assert.equal(await terminal(writer, accepted.job_id), 'done');
  writer.dispose();
  // An unchosen config from before tracking only, as the old Settings saved it.
  await context.store.putSetting('app-config', {
    goal_profile: 'feminine_reference',
    goal_profile_chosen: false,
  });
  const app = createBrowserApplication(context);
  const settled = await app.getConfig();
  assert.deepEqual(
    [
      settled.goal_profile,
      settled.goal_profile_chosen,
      settled.goal_profile_origin,
      settled.analysis_settings.goal_profile,
    ],
    ['feminine_reference', true, 'legacy_default', 'feminine_reference']
  );
  assert.deepEqual((await app.getTargets()).targets, {
    pitch: { low: 165, high: 255 },
    resonance: { low: 1175, high: 1300 },
    expressiveness: { low: 3, high: 6 },
  });
  await app.updateConfig({ goal_profile: 'feminine_reference' });
  const kept = await app.getConfig();
  assert.deepEqual(
    [kept.goal_profile, kept.goal_profile_chosen, kept.goal_profile_origin],
    ['feminine_reference', true, null]
  );
  app.dispose();
  context.store.close();
});

test('practice-only history keeps the feminine default and asks for a choice', async () => {
  const { context } = await setup();
  const writer = createBrowserApplication(context);
  await writer.createPracticeRecord({
    duration_seconds: 30,
    record_id: 'e5717a7e-0000-4000-8000-00000000f001',
  });
  writer.dispose();
  const app = createBrowserApplication(context);
  const config = await app.getConfig();
  assert.deepEqual(
    [
      config.goal_profile,
      config.goal_profile_chosen,
      config.goal_profile_origin,
      config.analysis_settings.goal_profile,
    ],
    ['feminine_reference', true, 'legacy_default', 'feminine_reference']
  );
  assert.deepEqual((await app.getTargets()).targets, {
    pitch: { low: 165, high: 255 },
    resonance: { low: 1175, high: 1300 },
    expressiveness: { low: 3, high: 6 },
  });
  app.dispose();
  context.store.close();
});

test('a pre-flag feminine config without history keeps legacy provenance until confirmed', async () => {
  const { context } = await setup();
  await context.store.putSetting('app-config', { goal_profile: 'feminine_reference' });
  const app = createBrowserApplication(context);
  const config = await app.getConfig();
  assert.deepEqual(
    [
      config.goal_profile,
      config.goal_profile_chosen,
      config.goal_profile_origin,
      config.analysis_settings.goal_profile,
    ],
    ['feminine_reference', true, 'legacy_default', 'feminine_reference']
  );
  assert.deepEqual((await app.getTargets()).targets, {
    pitch: { low: 165, high: 255 },
    resonance: { low: 1175, high: 1300 },
    expressiveness: { low: 3, high: 6 },
  });
  await app.updateConfig({ goal_profile: 'feminine_reference' });
  app.dispose();
  const reopened = createBrowserApplication(context);
  const confirmed = await reopened.getConfig();
  assert.deepEqual(
    [confirmed.goal_profile, confirmed.goal_profile_chosen, confirmed.goal_profile_origin],
    ['feminine_reference', true, null]
  );
  reopened.dispose();
  context.store.close();
});

test('explicit feminine stays feminine without a choice prompt', async () => {
  const { context } = await setup();
  const writer = createBrowserApplication(context);
  await writer.updateConfig({ goal_profile: 'feminine_reference' });
  writer.dispose();
  const app = createBrowserApplication(context);
  const config = await app.getConfig();
  assert.deepEqual(
    [
      config.goal_profile,
      config.goal_profile_chosen,
      config.goal_profile_origin,
      config.analysis_settings.goal_profile,
    ],
    ['feminine_reference', true, null, 'feminine_reference']
  );
  assert.deepEqual((await app.getTargets()).targets, {
    pitch: { low: 165, high: 255 },
    resonance: { low: 1175, high: 1300 },
    expressiveness: { low: 3, high: 6 },
  });
  app.dispose();
  context.store.close();
});

test('explicit tracking stays tracking without a choice prompt', async () => {
  const { context } = await setup();
  const writer = createBrowserApplication(context);
  await writer.updateConfig({ goal_profile: 'custom_tracking_only' });
  await writer.createPracticeRecord({
    duration_seconds: 30,
    record_id: 'e5717a7e-0000-4000-8000-00000000f002',
  });
  writer.dispose();
  const app = createBrowserApplication(context);
  const config = await app.getConfig();
  assert.deepEqual(
    [
      config.goal_profile,
      config.goal_profile_chosen,
      config.goal_profile_origin,
      config.analysis_settings.goal_profile,
    ],
    ['custom_tracking_only', true, null, 'custom_tracking_only']
  );
  assert.deepEqual((await app.getTargets()).targets, {
    pitch: null,
    resonance: null,
    expressiveness: null,
  });
  app.dispose();
  context.store.close();
});

test('a pre-flag masculine config counts as chosen', async () => {
  const { context } = await setup();
  const app = createBrowserApplication(context);
  await context.store.putSetting('app-config', { goal_profile: 'masculine_reference' });
  const masculine = await app.getConfig();
  assert.deepEqual(
    [masculine.goal_profile, masculine.goal_profile_chosen, masculine.goal_profile_origin],
    ['masculine_reference', true, null]
  );
  app.dispose();
  context.store.close();
});

test('saved analysis defaults persist beside later config changes, and an invalid pair is refused', async () => {
  const { context } = await setup();
  const app = createBrowserApplication(context);
  await app.updateConfig({
    pitch_floor: 90,
    pitch_ceiling: 450,
    formant_mode: 'whole',
    sibilant_method: 'off',
  });
  await app.updateConfig({ goal_profile: catalog.config.goal_profile });
  const settings = (await app.getConfig()).analysis_settings;
  assert.deepEqual(
    [settings.pitch_floor, settings.pitch_ceiling, settings.formant_mode, settings.sibilant_method],
    [90, 450, 'whole', 'off']
  );
  await assert.rejects(app.updateConfig({ pitch_floor: 500 }), { code: 'CONTRACT_INVALID' });
  assert.equal(
    (await app.getConfig()).analysis_settings.pitch_floor,
    90,
    'a rejected update leaves the saved value'
  );
  app.dispose();
  context.store.close();
});

test('two Settings saves started together both land', async () => {
  const { context } = await setup();
  const app = createBrowserApplication(context);
  await Promise.all([
    app.updateConfig({ formant_mode: 'whole' }),
    app.updateConfig({ pitch_floor: 90 }),
  ]);
  const settings = (await app.getConfig()).analysis_settings;
  assert.deepEqual([settings.formant_mode, settings.pitch_floor], ['whole', 90]);
  app.dispose();
  context.store.close();
});

test('a Settings save stores no capabilities, and the saved config survives backup export and import', async () => {
  const { context } = await setup();
  const app = createBrowserApplication(context);
  await app.updateConfig({ pitch_floor: 90 });
  const stored = await context.store.getSetting<Record<string, unknown>>('app-config');
  assert.ok(stored);
  assert.equal('capabilities' in stored, false);
  const destination = await setup();
  await restoreArchive(destination.context.store, await context.store.exportArchive());
  const restored = createBrowserApplication(destination.context);
  assert.equal((await restored.getConfig()).analysis_settings.pitch_floor, 90);
  app.dispose();
  context.store.close();
  restored.dispose();
  destination.context.store.close();
});

test('a first config read that settles the goal keeps a save that lands while it reads', async () => {
  const lost: number[] = [];
  for (let ticks = 0; ticks < 8; ticks++) {
    const { context } = await setup();
    const app = createBrowserApplication(context);
    const save = app.updateConfig({ pitch_floor: 90 });
    for (let i = 0; i < ticks; i++) await new Promise((resolve) => setImmediate(resolve));
    await Promise.all([save, app.getConfig()]);
    if ((await app.getConfig()).analysis_settings.pitch_floor !== 90) lost.push(ticks);
    app.dispose();
    context.store.close();
  }
  assert.deepEqual(lost, []);
});

test('restored reading medians and goal date reach presentation without an aligner', async () => {
  const source = await setup();
  const writer = createBrowserApplication(source.context);
  await writer.updateConfig({ goal_profile: 'feminine_reference' });
  const started = (await writer.getConfig()).goal_set_at;
  assert.ok(started);
  const reading: ReadingVowels = {
    goal_profile: 'feminine_reference',
    vowels: { AE1: [500, 1500, 2500], IY1: [400, 1700, 2700], OW1: [480, 1450, 2400] },
    passage_id: 'standard',
    token_count: 6,
    formant_mode: 'both',
    max_formant_hz: 4500,
    optimize_formant_ceiling: false,
    method_versions: { formants: '4', reading_vowels: '2', ctc_wav2vec2: '2' },
  };
  const analyze = source.context.runtime.analyze;
  source.context.runtime.analyze = async (...args) => ({
    ...(await analyze(...args)),
    analysis_settings: { passage_text: 'Cat', passage_id: 'standard' },
    reading_vowels: reading,
  });
  const { job_id } = await writer.startAnalysis(
    new File(['source'], 'take.wav', { type: 'audio/wav' }),
    { passage_text: 'Cat' }
  );
  assert.equal(await terminal(writer, job_id), 'done');
  const dest = await setup();
  await restoreArchive(dest.context.store, await source.context.store.exportArchive());
  const app = createBrowserApplication(dest.context);
  assert.equal((await app.getConfig()).goal_set_at, started);
  const { result } = await app.getSession(job_id);
  assert.deepEqual(result?.reading_vowels, reading);
  assert.equal(result?.vowel_baseline?.status, 'building');
  dest.context.runtime.analyze = async (...args) => ({
    ...(await analyze(...args)),
    reading_vowels: { ...reading, vowels: {}, token_count: 0, max_formant_hz: 6500 },
  });
  const rerun = await app.rerunSession(job_id, { max_formant_hz: 6500 });
  assert.equal(await terminal(app, rerun.job_id), 'done');
  assert.deepEqual((await app.getSession(rerun.job_id)).result?.reading_vowels, reading);
  app.dispose();
  writer.dispose();
  source.context.store.close();
  dest.context.store.close();
});

test('an existing goal gets one start date that survives an older same-goal backup', async () => {
  const { context } = await setup();
  const { goal_set_at: _, ...old } = { ...catalog.config, goal_profile_chosen: true };
  await context.store.putSetting('app-config', old);
  const app = createBrowserApplication(context);
  const started = (await app.getConfig()).goal_set_at;
  assert.ok(started);
  const persisted = await context.store.getSetting<{ goal_set_at: number }>('app-config');
  assert.equal(persisted?.goal_set_at, started);
  const source = await setup();
  await source.context.store.putSetting('app-config', old);
  await restoreArchive(context.store, await source.context.store.exportArchive());
  assert.equal((await app.getConfig()).goal_set_at, started);
  source.context.store.close();
  app.dispose();
  context.store.close();
});
