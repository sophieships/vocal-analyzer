import assert from 'node:assert/strict';
import test from 'node:test';
import takeContext from '../fixtures/web/take_context.json';
import { createBrowserApplication } from '../../web/app/application/browser';
import { setup } from './browser-application-fixture';
import { corruptPracticeDetails, practiceRecord } from './practice-record-fixture';

test('browser practice save stamps the live resonance estimator when a dispersion median is present', async () => {
  const { context } = await setup();
  const app = createBrowserApplication(context);
  const voiced = await app.createPracticeRecord({
    record_id: 'e5717a7e-0000-4000-8000-000000000001',
    duration_seconds: 12,
    median_dispersion_hz: 1105.5,
  });
  assert.equal(voiced.dispersion_estimator, 'live_lpc_f1_f3_v1');
  const silent = await app.createPracticeRecord({
    record_id: 'e5717a7e-0000-4000-8000-000000000002',
    duration_seconds: 4,
    median_pitch_hz: 180,
  });
  assert.equal(silent.dispersion_estimator, null);
  app.dispose();
  context.store.close();
});

for (const started_at of ['yesterday', '2026-10-19T10:00:00'])
  test(`practice create rejects timestamp ${started_at} before storing`, async () => {
    const { context } = await setup();
    const app = createBrowserApplication(context);
    await assert.rejects(
      app.createPracticeRecord({
        duration_seconds: 5,
        record_id: 'c0ffee00-0000-4000-8000-00000000000c',
        context: { ...takeContext, started_at },
      } as never),
      { code: 'CONTRACT_INVALID' }
    );
    assert.deepEqual((await app.listPracticeRecords()).items, []);
    assert.equal(
      await context.store.getSetting('practice-record:c0ffee00-0000-4000-8000-00000000000c'),
      undefined
    );
    app.dispose();
    context.store.close();
  });

for (const { name, field, value } of corruptPracticeDetails)
  test(`practice listing nulls ${name} while writes reject it`, async () => {
    const { context } = await setup();
    const app = createBrowserApplication(context);
    await app.createPracticeRecord({
      duration_seconds: 7,
      record_id: 'c0ffee00-0000-4000-8000-00000000000a',
    });
    await assert.rejects(
      app.createPracticeRecord({
        duration_seconds: 5,
        record_id: 'c0ffee00-0000-4000-8000-00000000000b',
        [field]: value,
      } as never),
      { code: 'CONTRACT_INVALID' }
    );
    await assert.rejects(
      context.store.createPracticeRecord({
        ...practiceRecord('c0ffee00-0000-4000-8000-00000000000b'),
        [field]: value,
      } as never),
      { code: 'CONTRACT_INVALID' }
    );
    await context.store.putSetting('practice-record:c0ffee00-0000-4000-8000-00000000000b', {
      ...practiceRecord('c0ffee00-0000-4000-8000-00000000000b'),
      [field]: value,
    });
    const { items } = await app.listPracticeRecords();
    assert.deepEqual(items.map((row) => row.id).sort(), [
      'c0ffee00-0000-4000-8000-00000000000a',
      'c0ffee00-0000-4000-8000-00000000000b',
    ]);
    assert.equal(
      items.find((row) => row.id === 'c0ffee00-0000-4000-8000-00000000000b')![field],
      null
    );
    assert.equal(
      items.find((row) => row.id === 'c0ffee00-0000-4000-8000-00000000000b')!.duration_seconds,
      5
    );
    assert.equal(
      items.find((row) => row.id === 'c0ffee00-0000-4000-8000-00000000000a')!.duration_seconds,
      7
    );
    app.dispose();
    context.store.close();
  });
