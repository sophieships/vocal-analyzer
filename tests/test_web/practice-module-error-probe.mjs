// Run by practice-registry-host.test.mjs in a child test runner; its name keeps it out of `make web-test`.
// Every test but the last breaks the harness's rule; the parent reads how the child reported each one.
import test from 'node:test';
import { boot, deferred, drain } from './practice-registry-fixture.mjs';

async function bootWithDeferredRecords(t) {
  const c = await boot(t);
  const records = deferred();
  c.M.application.listPracticeRecords = () => records.promise;
  c.hooks.registry.registerPracticeModule({
    id: 'probe',
    feature: 'Probe',
    onRecordsLoaded() {
      throw new Error('records bug');
    },
  });
  await c.activate();
  return {
    c,
    release: async () => {
      records.resolve({ items: [] });
      await drain();
    },
  };
}

test('a module throws in onRecordsLoaded after the test body ends', async (t) => {
  const { release } = await bootWithDeferredRecords(t);
  t.after(release);
});

test('a module throws in onRecordsLoaded as the process exits', async (t) => {
  const { release } = await bootWithDeferredRecords(t);
  process.once('exit', release);
});

test('a module throws in onRecordsLoaded during the test body', async (t) => {
  const { release } = await bootWithDeferredRecords(t);
  await release();
});

test('a test expects an error from a module that never stops', async (t) => {
  const c = await boot(t);
  c.expectModuleError('ghost');
});

test('a test expects an error that a later teardown hook logs', async (t) => {
  const { c, release } = await bootWithDeferredRecords(t);
  c.expectModuleError('probe');
  t.after(release);
});
