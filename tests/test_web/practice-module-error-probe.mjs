// Run by practice-registry-host.test.mjs in a child test runner; its name keeps it out of `make web-test`.
import test from 'node:test';
import { boot } from './practice-registry-fixture.mjs';

test('a module throws in onActivate', async t => {
  const c = await boot(t);
  if (process.env.EXPECT_MODULE_ERROR) c.expectModuleError();
  c.hooks.registry.registerPracticeModule({ id: 'probe', feature: 'Probe', onActivate() { throw new Error('activation bug'); } });
  await c.activate();
});
