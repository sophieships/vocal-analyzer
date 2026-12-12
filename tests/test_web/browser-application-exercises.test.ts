import assert from 'node:assert/strict';
import test from 'node:test';
import { setup, terminal } from './browser-application-fixture';
import { createBrowserApplication } from '../../web/app/application/browser';

test('the plan follows the selected goal, saved pitch, anchor and partial band edits', async (t) => {
  const { context } = await setup();
  const app = createBrowserApplication(context);
  t.after(() => {
    app.dispose();
    context.store.close();
  });
  const plan = async () => (await app.getExercises()).session_plan.plan_id;
  await app.updateConfig({ goal_profile: 'feminine_reference' });
  assert.equal(await plan(), 'guided-lift');
  await app.updateConfig({ goal_profile: 'masculine_reference' });
  assert.equal(await plan(), 'guided-settle');
  await app.updateConfig({ goal_profile: 'androgynous_reference' });
  assert.equal(await plan(), 'guided-balanced');
  const accepted = await app.startAnalysis(new File(['source'], 'voice.wav'), {});
  assert.equal(await terminal(app, accepted.job_id), 'done');
  assert.equal(await plan(), 'guided-settle');
  await app.patchPreferences({ target_overrides: { pitch: { anchor: 160 } } });
  assert.equal(await plan(), 'guided-balanced');
  await app.patchPreferences({ target_overrides: { pitch: { anchor: 160, low: 165 } } });
  assert.equal(await plan(), 'guided-lift');
  await app.updateConfig({ goal_profile: 'custom_tracking_only' });
  assert.equal(await plan(), 'guided-balanced');
});

test('the library is cached until saved summaries change and receives only pitch statistics', async (t) => {
  const { context } = await setup();
  const core = await context.core();
  const calls = t.mock.method(core, 'exerciseLibraryJson');
  const app = createBrowserApplication({ ...context, core: async () => core });
  const histories = () =>
    calls.mock.calls.map(({ arguments: [request] }) => JSON.parse(request).pitches);
  const first = await app.startAnalysis(
    new File(['source'], 'voice.wav', { type: 'audio/wav' }),
    {}
  );
  assert.equal(await terminal(app, first.job_id), 'done');
  const [firstRead, concurrent] = await Promise.all([app.getExercises(), app.getExercises()]);
  assert.deepEqual(firstRead.profile, {
    pitch_anchor_hz: 200,
    pitch_low_hz: 180,
    pitch_high_hz: 220,
    history_count: 1,
    pitch_anchor_source: 'history',
  });
  assert.deepEqual(concurrent, firstRead);
  assert.deepEqual(await app.getExercises(), firstRead);
  assert.deepEqual(histories(), [[{ median: 200, min: 180, max: 220 }]]);
  const second = await app.startAnalysis(
    new File(['source'], 'voice.wav', { type: 'audio/wav' }),
    {}
  );
  assert.equal(await terminal(app, second.job_id), 'done');
  await app.getExercises();
  await app.deleteSession(first.job_id);
  await app.getExercises();
  assert.deepEqual(
    histories().map((pitches) => pitches.length),
    [1, 2, 1]
  );
  app.dispose();
  await assert.rejects(app.getExercises(), { code: 'APPLICATION_CLOSED' });
  context.store.close();
});
