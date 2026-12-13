// A re-analysis keeps the date of the take it re-ran, in the browser version.
import assert from 'node:assert/strict';
import test, { mock } from 'node:test';
import { setup, terminal } from './browser-application-fixture';
import { report, rewriteArchive, session, setup as storeSetup } from './browser-store-fixture';
import { request, transaction } from '../../web/app/storage/database';
import type { StoredSession } from '../../web/app/storage/types';
import { practiceRecord } from './practice-record-fixture';
import { validate } from '../../web/app/application/contracts';
import { createBrowserApplication } from '../../web/app/application/browser';

test('a take re-run two days later keeps its date in the list, the reading and the backup', async (t) => {
  mock.timers.enable({ apis: ['Date'], now: Date.parse('2026-10-28T20:14:00.000Z') });
  t.after(() => mock.timers.reset());
  const { context } = await setup();
  const app = createBrowserApplication(context);
  const { job_id: take } = await app.finalizeRecording(
    new File(['source'], 'take.wav'),
    {},
    'analyze',
    'Morning siren'
  );
  assert.equal(await terminal(app, take), 'done');
  mock.timers.setTime(Date.parse('2026-10-30T19:53:00.000Z'));
  const { job_id: first } = await app.rerunSession(take, {});
  assert.equal(await terminal(app, first), 'done');
  mock.timers.setTime(Date.parse('2026-11-02T09:00:00.000Z'));

  const { job_id: second } = await app.rerunSession(first, {});
  assert.equal(await terminal(app, second), 'done');

  assert.deepEqual(
    (await app.listSessions()).items.map((item) => [item.id, item.timestamp]),
    [[second, '2026-10-28T20:14:00.000Z']]
  );
  assert.equal((await app.getSession(second)).timestamp, '2026-10-28T20:14:00.000Z');
  let exported: Array<[string, string]> = [];
  await rewriteArchive(await context.store.exportArchive(), (manifest) => {
    exported = manifest.sessions.map((row: { session: { id: string; timestamp: string } }) => [
      row.session.id,
      row.session.timestamp,
    ]);
  });
  assert.deepEqual(exported, [[second, '2026-10-28T20:14:00.000Z']]);
  app.dispose();
  context.store.close();
});

// An installed backup whose re-run could not delete its source restores both sessions with one record.
test('a record links the analysis made later when two analyses of it share a recording date', async () => {
  const { store } = await storeSetup();
  await transaction(store.database, ['sessions'], 'readwrite', async (tx) => {
    for (const [id, analyzed] of [
      ['b-source', '2026-10-28T20:15:00Z'],
      ['a-rerun', '2026-10-30T19:55:00Z'],
    ]) {
      const result = { ...report, analysis: { ...report.analysis, timestamp: analyzed } };
      const row: StoredSession = {
        session: { ...session(id), timestamp: '2026-10-28T20:14:00Z', result },
        audioId: null,
        audioType: null,
        models: [],
        recordId: 'take',
      };
      await request(tx.objectStore('sessions').put(row, id));
    }
  });

  const created = await store.createPracticeRecord(
    validate('PracticeRecord', practiceRecord('take'))
  );
  assert.equal(created.session_id, 'a-rerun');

  assert.deepEqual(
    (await store.listPracticeRecords()).map((row) => [row.id, row.session_id]),
    [['take', 'a-rerun']]
  );
  store.close();
});
