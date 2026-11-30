// Preferences in the browser application, and the preference and practice-record
// rules it shares with the Python API.
import assert from 'node:assert/strict';
import test from 'node:test';
import { agree, setup } from './browser-application-fixture';
import { createBrowserApplication } from '../../web/app/application/browser';
import { openBrowserStore } from '../../web/app/storage/store';
import ruleCases from '../fixtures/web/contract_rule_cases.json';
import catalogs from '../../web/app/application/catalog.json';
import { ApplicationError, validate } from '../../web/app/application/contracts';

test('browser preferences enforce catalog rules and revision conflicts; practice save is idempotent', async () => {
  const { context } = await setup();
  const first = createBrowserApplication(context),
    second = createBrowserApplication(context);
  await first.getPreferences();
  await second.getPreferences();
  await first.patchPreferences({ display: { resonance_unit: 'vtl_cm' } });
  await assert.rejects(second.patchPreferences({ display: { resonance_unit: 'dispersion_hz' } }), {
    code: 'PREFERENCES_CONFLICT',
  });
  await assert.rejects(
    first.patchPreferences({ layout: { practice: [{ id: 'x', type: 'unknown' }] } })
  );
  const record = { duration_seconds: 3, record_id: '57ab1e00-0000-4000-8000-000000000001' };
  assert.equal(
    (await first.createPracticeRecord(record)).id,
    '57ab1e00-0000-4000-8000-000000000001'
  );
  await first.createPracticeRecord(record);
  assert.equal((await first.listPracticeRecords()).items.length, 1);
  await first.deletePracticeRecord('57ab1e00-0000-4000-8000-000000000001');
  assert.equal((await first.listPracticeRecords()).items.length, 0);
  first.dispose();
  second.dispose();
  context.store.close();
});

test('reading targets or exercises does not make a stale preference edit current', async () => {
  const { context, options } = await setup();
  const tab = createBrowserApplication(context);
  const store = await openBrowserStore(options);
  const other = createBrowserApplication({ ...context, store });
  await tab.getPreferences();
  await other.patchPreferences({ display: { resonance_unit: 'vtl_cm' } });
  await tab.getTargets();
  await tab.getExercises(agree);
  await assert.rejects(tab.patchPreferences({ display: { resonance_unit: 'dispersion_hz' } }), {
    code: 'PREFERENCES_CONFLICT',
  });
  assert.equal((await tab.getPreferences()).display?.resonance_unit, 'vtl_cm');
  assert.equal(
    (await tab.patchPreferences({ display: { resonance_unit: 'dispersion_hz' } })).display
      ?.resonance_unit,
    'dispersion_hz'
  );
  tab.dispose();
  other.dispose();
  context.store.close();
  store.close();
});

test('browser preference and practice-record rules accept and reject the same inputs as the Python API', async () => {
  const { context } = await setup();
  const app = createBrowserApplication(context);
  const verdict = (attempt: Promise<unknown>) =>
    attempt.then(
      () => true,
      (error: unknown) => {
        assert.ok(error instanceof ApplicationError, String(error));
        return false;
      }
    );
  for (const { name, patch, valid } of ruleCases.preferences_patch) {
    assert.equal(await verdict(app.patchPreferences(patch as never)), valid, name);
  }
  for (const { name, record, valid } of ruleCases.practice_record_create) {
    assert.equal(await verdict(app.createPracticeRecord(record as never)), valid, name);
  }
  app.dispose();
  context.store.close();
});

test('with no recordings, a saved pitch anchor builds the exercise list through the runtime', async () => {
  const { context } = await setup();
  const prefsSeen: unknown[] = [];
  const library = validate('ExerciseLibrary', catalogs.exercises.feminine_reference);
  const app = createBrowserApplication({
    ...context,
    exercises: async (_reports, request) => {
      prefsSeen.push(request.preferences.target_overrides);
      return library;
    },
  });
  await app.patchPreferences({ target_overrides: { pitch: { anchor: 120 } } });
  await app.getExercises(agree);
  assert.deepEqual(prefsSeen, [{ pitch: { anchor: 120 } }]);
  app.dispose();
  context.store.close();
});
