// A re-analysis keeps the date of the take it re-ran (#1334), in the browser version.
import assert from 'node:assert/strict';
import test, { mock } from 'node:test';
import { setup, terminal } from './browser-application-fixture';
import { rewriteArchive } from './browser-store-fixture';
import { createBrowserApplication } from '../../web/app/application/browser';

test('a take re-run two days later keeps its date in the list, the reading and the backup', async t => {
  mock.timers.enable({ apis: ['Date'], now: Date.parse('2026-10-28T20:14:00.000Z') });
  t.after(() => mock.timers.reset());
  const { context } = await setup();
  const app = createBrowserApplication(context);
  const { job_id: take } = await app.finalizeRecording(new File(['source'], 'take.wav'), {}, 'analyze', 'Morning siren');
  assert.equal(await terminal(app, take), 'done');
  mock.timers.setTime(Date.parse('2026-10-30T19:53:00.000Z'));
  const { job_id: first } = await app.rerunSession(take, {});
  assert.equal(await terminal(app, first), 'done');
  mock.timers.setTime(Date.parse('2026-11-02T09:00:00.000Z'));

  const { job_id: second } = await app.rerunSession(first, {});
  assert.equal(await terminal(app, second), 'done');

  assert.deepEqual((await app.listSessions()).items.map(item => [item.id, item.timestamp]), [[second, '2026-10-28T20:14:00.000Z']]);
  assert.equal((await app.getSession(second)).timestamp, '2026-10-28T20:14:00.000Z');
  let exported: Array<[string, string]> = [];
  await rewriteArchive(await context.store.exportArchive(), manifest => {
    exported = manifest.sessions.map((row: { session: { id: string; timestamp: string } }) => [row.session.id, row.session.timestamp]);
  });
  assert.deepEqual(exported, [[second, '2026-10-28T20:14:00.000Z']]);
  app.dispose(); context.store.close();
});
