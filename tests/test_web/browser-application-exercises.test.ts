import assert from 'node:assert/strict';
import test from 'node:test';
import { agree, report, setup, terminal } from './browser-application-fixture';
import { createBrowserApplication } from '../../web/app/application/browser';
import { validate } from '../../web/app/application/contracts';
import type { AnalysisReport } from '../../web/app/application/contracts';
import catalog from '../../web/app/application/catalog.json';

test('the exercise library follows the goal profile with and without saved recordings', async () => {
  const { context } = await setup();
  const goals: string[] = [];
  const app = createBrowserApplication({
    ...context,
    exercises: async (_reports, { config }) => {
      goals.push(config.goal_profile);
      return validate('ExerciseLibrary', catalog.exercises.feminine_reference);
    },
  });
  await app.getExercises(agree);
  await app.updateConfig({ goal_profile: 'masculine_reference' });
  assert.deepEqual(await app.getExercises(agree), catalog.exercises.masculine_reference);
  const accepted = await app.startAnalysis(
    new File(['source'], 'voice.wav', { type: 'audio/wav' }),
    {}
  );
  assert.equal(await terminal(app, accepted.job_id), 'done');
  await app.getExercises(agree);
  await app.updateConfig({ goal_profile: 'androgynous_reference' });
  await app.getExercises(agree);
  assert.deepEqual(goals, ['masculine_reference', 'androgynous_reference']);
  app.dispose();
  context.store.close();
});

test('exercises are built once per saved-session list from the analysis sections only', async () => {
  const { context } = await setup();
  const personal = validate('ExerciseLibrary', {
    ...catalog.exercises.feminine_reference,
    items: catalog.exercises.feminine_reference.items.slice(0, 1),
  });
  const requests: AnalysisReport[][] = [];
  let release = () => {};
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  const app = createBrowserApplication({
    ...context,
    exercises: async (reports) => {
      requests.push(reports);
      await held;
      return personal;
    },
  });
  const first = await app.startAnalysis(
    new File(['source'], 'voice.wav', { type: 'audio/wav' }),
    {}
  );
  assert.equal(await terminal(app, first.job_id), 'done');
  const concurrent = Promise.all([app.getExercises(agree), app.getExercises(agree)]);
  release();
  assert.deepEqual(await concurrent, [personal, personal]);
  assert.deepEqual(await app.getExercises(agree), personal);
  assert.deepEqual(requests, [[{ analysis: report.analysis }]]);
  const second = await app.startAnalysis(
    new File(['source'], 'voice.wav', { type: 'audio/wav' }),
    {}
  );
  assert.equal(await terminal(app, second.job_id), 'done');
  await app.getExercises(agree);
  await app.deleteSession(first.job_id);
  await app.getExercises(agree);
  assert.deepEqual(
    requests.map((reports) => reports.length),
    [1, 2, 1]
  );
  app.dispose();
  await assert.rejects(app.getExercises(agree), { code: 'APPLICATION_CLOSED' });
  context.store.close();
});
