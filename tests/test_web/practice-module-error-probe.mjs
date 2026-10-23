// Run by practice-registry-host.test.mjs in a child test runner; its name keeps it out of `make web-test`.
import test from 'node:test';
import { boot, deferred, drain } from './practice-registry-fixture.mjs';

test('a module throws in onRecordsLoaded after the test body ends', async t => {
  const c = await boot(t);
  const records = deferred();
  c.M.application.listPracticeRecords = () => records.promise;
  c.hooks.registry.registerPracticeModule({ id: 'probe', feature: 'Probe', onRecordsLoaded() { throw new Error('records bug'); } });
  await c.activate();
  t.after(async () => { records.resolve({ items: [] }); await drain(); });
});
