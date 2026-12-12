import assert from 'node:assert/strict';
import test from 'node:test';
import { report, setup, terminal } from './browser-application-fixture';
import { bandStatus } from '../../web/app/band-status';
import { createBrowserApplication } from '../../web/app/application/browser';
import { validate } from '../../web/app/application/contracts';
import catalog from '../../web/app/application/catalog.json';

test('targets resolve without the analysis runtime; exercises ask for it only once recordings exist', async () => {
  const { context } = await setup();
  const personal = validate('ExerciseLibrary', {
    ...catalog.exercises.feminine_reference,
    items: catalog.exercises.feminine_reference.items.slice(0, 1),
  });
  const runtimeReports: unknown[] = [];
  const app = createBrowserApplication({
    ...context,
    exercises: async (reports) => {
      runtimeReports.push(reports);
      return personal;
    },
  });
  await app.updateConfig({ goal_profile: 'feminine_reference' });
  await app.patchPreferences({ target_overrides: { pitch: { low: 170, high: 240 } } });
  const profile = catalog.profiles.profiles.find((item) => item.key === 'feminine_reference')!;
  const { resonance, expressiveness } = profile.target_bands;
  const near_margins = { pitch: 1, resonance: 0.5, expressiveness: 0.5 };
  const expected = {
    targets: { pitch: { low: 170, high: 240 }, resonance, expressiveness },
    target_directions: profile.target_directions,
    near_margins,
  };
  assert.deepEqual(await app.getTargets(), expected);
  const sessions = validate('SessionList', await app.listSessions());
  assert.deepEqual(sessions.targets, expected.targets);
  assert.deepEqual(sessions.near_margins, near_margins);
  const questions: string[] = [];
  const answer = (yes: boolean) => async () => {
    questions.push('asked');
    return yes;
  };
  assert.deepEqual(await app.getExercises(answer(false)), catalog.exercises.feminine_reference);
  assert.deepEqual(questions, []);
  assert.deepEqual(runtimeReports, []);
  const accepted = await app.startAnalysis(
    new File(['source'], 'voice.wav', { type: 'audio/wav' }),
    {}
  );
  assert.equal(await terminal(app, accepted.job_id), 'done');
  await assert.rejects(app.getExercises(answer(false)), { code: 'CANCELLED' });
  assert.deepEqual(runtimeReports, []);
  assert.deepEqual(await app.getExercises(answer(true)), personal);
  assert.deepEqual(questions, ['asked', 'asked']);
  assert.deepEqual(runtimeReports, [[{ analysis: report.analysis }]]);
  app.dispose();
  context.store.close();
});

test('tracking-only targets stay null and produce no near classification', async () => {
  const { context } = await setup();
  const app = createBrowserApplication(context);
  await app.updateConfig({ goal_profile: 'custom_tracking_only' });
  const { targets, near_margins } = await app.getTargets();
  assert.deepEqual(targets, { pitch: null, resonance: null, expressiveness: null });
  assert.equal(bandStatus('pitch', 137, targets.pitch, near_margins.pitch), null);
  assert.equal(bandStatus('resonance', 1069, targets.resonance, near_margins.resonance), null);
  assert.equal(
    bandStatus('expressiveness', 2.5, targets.expressiveness, near_margins.expressiveness),
    null
  );
  app.dispose();
  context.store.close();
});

test('Recordings keeps saved rows without bands when the core fails but Practice reports the failure', async (t) => {
  const { context } = await setup();
  const failure = new Error('WebAssembly unavailable');
  const warn = t.mock.method(console, 'warn', () => {});
  const app = createBrowserApplication({ ...context, core: () => Promise.reject(failure) });
  t.after(() => {
    app.dispose();
    context.store.close();
  });
  await app.updateConfig({ goal_profile: 'feminine_reference' });
  const { job_id } = await app.startAnalysis(new File(['source'], 'voice.wav'), {});
  assert.equal(await terminal(app, job_id), 'done');

  const sessions = validate('SessionList', await app.listSessions());
  assert.deepEqual(
    sessions.items.map((item) => item.id),
    [job_id]
  );
  assert.deepEqual(sessions.targets, { pitch: null, resonance: null, expressiveness: null });
  assert.deepEqual(sessions.target_directions, {});
  assert.deepEqual(sessions.near_margins, { pitch: 1, resonance: 0.5, expressiveness: 0.5 });
  assert.equal(warn.mock.calls[0].arguments[1], failure);
  await assert.rejects(app.getTargets(), failure);
});
