import assert from 'node:assert/strict';
import test from 'node:test';
import takeContext from '../fixtures/web/take_context.json';
import takeContext from '../fixtures/web/take_context.json';
import { malformedPracticeDetails, practiceRecord, unreadablePracticeDetails } from './practice-record-fixture';
import { rewriteArchive, setup } from './browser-store-fixture';
import { openBrowserStore } from '../../web/app/storage/store';
import { ApplicationError, validate } from '../../web/app/application/contracts';
import { createHttpApplication } from '../../web/app/application/http';

test('practice records use independent transactional keys across tabs and survive backup', async () => {
  const { store, options } = await setup();
  const other = await openBrowserStore(options);
  const record = {
    id: 'practice-one', timestamp: '2026-09-22T00:00:00Z', duration_seconds: 5,
    median_pitch_hz: 200, percent_in_target: null, target_low: null, target_high: null,
    feedback_mode: 'guide', self_rating: null, session_id: null, plan_id: null, exercise_id: null,
    stage_kind: null, exercise: null, exercise_adherence: null, median_dispersion_hz: null,
    dispersion_estimator: null, retention_dropped_count: 0,
  };
  await Promise.all([
    store.createPracticeRecord(validate('PracticeRecord', record)),
    other.createPracticeRecord(validate('PracticeRecord', { ...record, id: 'practice-two' })),
  ]);
  assert.equal((await store.listPracticeRecords()).length, 2);
  const target = await setup();
  await target.store.importArchive(await store.exportArchive());
  assert.deepEqual(await target.store.listPracticeRecords(), await store.listPracticeRecords());
  await other.deletePracticeRecord('practice-one');
  assert.deepEqual((await store.listPracticeRecords()).map(row => row.id), ['practice-two']);
  store.close(); other.close(); target.store.close();
});

test('offset units and unknown legacy context survive reopening and export/import', async () => {
  const {store, options} = await setup();
  await store.putSetting('practice-record:old', practiceRecord('old'));
  for (const unit of ['hz', 'cents']) await store.createPracticeRecord(validate('PracticeRecord', {
    ...practiceRecord(unit), median_offset: 10, error_unit: unit,
  }));
  store.close();
  const reopened = await openBrowserStore(options);
  const target = await setup();
  await target.store.importArchive(await reopened.exportArchive());
  for (const source of [reopened, target.store]) {
    const rows = await source.listPracticeRecords();
    assert.deepEqual(rows.map(row => [row.id, row.median_offset, row.error_unit]), [
      ['cents', 10, 'cents'], ['hz', 10, 'hz'], ['old', null, null],
    ]);
    const old = rows[2];
    assert.equal(old.context, null);
    assert.equal(old.offset_iqr, null);
    assert.equal(old.scored_seconds, null);
    assert.equal(old.segment_scores, null);
    assert.equal(old.phrase_text, null);
    assert.equal(old.chain_vowel, null);
    assert.equal(old.chain_index, null);
    assert.equal(old.chain_step, null);
  }
  reopened.close(); target.store.close();
});

test('practice writes reject nested nonfinite values without changing stored rows', async () => {
  const {store} = await setup();
  await store.createPracticeRecord(validate('PracticeRecord', practiceRecord('kept')));
  const context = {feedback: {extra: {start_s: NaN}}};
  await assert.rejects(store.createPracticeRecord({...practiceRecord('invalid'), context} as never),
    /finite/);
  assert.deepEqual((await store.listPracticeRecords()).map(row => [row.id, row.duration_seconds]),
    [['kept', 5]]);
  store.close();
});

for (const {name, fields} of malformedPracticeDetails) test(`practice import rejects ${name} before writes`, async () => {
  const source = await setup();
  const target = await setup();
  await target.store.createPracticeRecord(validate('PracticeRecord', practiceRecord('kept')));
  const archive = await rewriteArchive(await source.store.exportArchive(), manifest => {
    manifest.settings.push({key: 'practice-record:invalid', value: {...practiceRecord('invalid'), ...fields}});
  }, manifest => JSON.stringify(manifest, (_key, value) =>
    typeof value === 'number' && !Number.isFinite(value) ? 'NONFINITE' : value).replaceAll('"NONFINITE"', '1e999'));
  await assert.rejects(target.store.importArchive(archive), ApplicationError);
  const [kept] = await target.store.listPracticeRecords();
  assert.equal(kept.id, 'kept');
  assert.equal(kept.duration_seconds, 5);
  assert.equal((await target.store.listPracticeRecords()).length, 1);
  source.store.close(); target.store.close();
});

for (const {name, field, fields} of unreadablePracticeDetails) test(`practice import keeps ${name} as exported and lists it as empty`, async () => {
  const source = await setup();
  const row = {...practiceRecord('unreadable'), ...fields};
  await source.store.putSetting('practice-record:unreadable', row);
  const target = await setup();
  const warn = console.warn;
  console.warn = () => {};
  try {
    await target.store.importArchive(await source.store.exportArchive());
  } finally {
    console.warn = warn;
  }
  const [listed] = await target.store.listPracticeRecords();
  assert.equal(listed.id, 'unreadable');
  assert.equal(listed[field as 'context' | 'segment_scores'], null);
  assert.deepEqual(await target.store.getSetting('practice-record:unreadable'), row);
  source.store.close(); target.store.close();
});

test('a practice row whose context this build cannot read survives export and import unchanged', async () => {
  const source = await setup();
  const later = {...practiceRecord('later'), context: {...takeContext, context_version: 'take-context-v2', chant: {level: 2}}};
  await source.store.putSetting('practice-record:later', later);
  const target = await setup();
  const warnings: string[] = [];
  const warn = console.warn;
  console.warn = (...args: unknown[]) => { warnings.push(args.join(' ')); };
  try {
    await target.store.importArchive(await source.store.exportArchive());
    assert.deepEqual((await target.store.listPracticeRecords()).map(row => [row.id, row.context]), [['later', null]]);
  } finally {
    console.warn = warn;
  }
  assert.deepEqual(await target.store.getSetting('practice-record:later'), later);
  assert.ok(warnings.some(line => line.includes('later') && line.includes('context')), warnings.join('\n'));
  source.store.close(); target.store.close();
});

test('a record id sent again with the same take returns the stored row; with a different take it is refused', async () => {
  const {store} = await setup();
  const first = await store.createPracticeRecord(validate('PracticeRecord', {...practiceRecord('stable'), median_pitch_hz: 200}));
  const retry = await store.createPracticeRecord(validate('PracticeRecord', {...practiceRecord('stable'), median_pitch_hz: 200, timestamp: '2026-10-19T00:00:05Z', session_id: null}));
  assert.deepEqual(retry, first);
  await assert.rejects(store.createPracticeRecord(validate('PracticeRecord', {...practiceRecord('stable'), median_pitch_hz: 200, session_id: 'other-analysis'})),
    (error: unknown) => error instanceof ApplicationError && error.code === 'PRACTICE_RECORD_CONFLICT');
  await assert.rejects(store.createPracticeRecord(validate('PracticeRecord', {...practiceRecord('stable'), median_pitch_hz: 180})),
    (error: unknown) => error instanceof ApplicationError && error.code === 'PRACTICE_RECORD_CONFLICT' && error.status === 409 && error.message.includes('stable'));
  assert.deepEqual((await store.listPracticeRecords()).map(row => [row.id, row.median_pitch_hz, row.timestamp]), [['stable', 200, '2026-10-19T00:00:00Z']]);
  store.close();
});

test('the HTTP client raises the browser store conflict code when the server answers 409', async () => {
  const server: typeof fetch = async () => Response.json(
    {code: 'practice_record_conflict', message: 'Practice record stable already holds a different take.'}, {status: 409});
  const app = createHttpApplication({fetch: server, origin: 'http://localhost:8642', authKey: () => null, authError: () => null,
    eventSource: () => new EventTarget() as EventSource, webSocket: () => { throw new Error('Unexpected socket'); }});
  await assert.rejects(app.createPracticeRecord({duration_seconds: 5, record_id: 'stable'}),
    (error: unknown) => error instanceof ApplicationError && error.code === 'PRACTICE_RECORD_CONFLICT' && error.status === 409);
});
