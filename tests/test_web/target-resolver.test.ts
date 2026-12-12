import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { profileCore } from './browser-application-fixture';
import { resolveTargets } from '../../web/app/application/targets';

// tests/test_web/test_target_resolver.py writes these cases from the Python resolution
// and runs this file; `make web-test` runs only the tests that need no cases.
interface TargetCase {
  name: string;
  config: Parameters<typeof resolveTargets>[0];
  preferences: Parameters<typeof resolveTargets>[1];
  expected: ReturnType<typeof resolveTargets>;
}
const cases: TargetCase[] = process.env.VA_TARGET_CASES
  ? JSON.parse(readFileSync(process.env.VA_TARGET_CASES, 'utf8'))
  : [];

for (const item of cases) {
  test(`targets match Python for ${item.name}`, async () => {
    assert.deepStrictEqual(
      resolveTargets(item.config, item.preferences, await profileCore()),
      item.expected
    );
  });
}

test('an unknown goal profile is rejected', async () => {
  const core = await profileCore();
  assert.throws(() => resolveTargets({ goal_profile: 'unknown_profile' as never }, {}, core), {
    code: 'PROFILE_INVALID',
  });
});
