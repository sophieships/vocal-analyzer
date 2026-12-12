import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { profileCore } from './browser-application-fixture';
import { catalogDefaults } from '../../web/app/application/catalog-defaults';
import { effectiveBand, resolveTargets } from '../../web/app/application/targets';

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
    const profile = catalogDefaults.profiles.profiles.find(
      (p) => p.key === item.config.goal_profile
    );
    assert.ok(profile);
    for (const [metric, expected] of Object.entries(item.expected.targets)) {
      const base: typeof expected = profile.target_bands[metric];
      const override = item.preferences.target_overrides?.[metric];
      assert.deepEqual(base ? effectiveBand(base, override) : null, expected, metric);
    }
  });
}

test('an unknown goal profile is rejected', async () => {
  const core = await profileCore();
  assert.throws(() => resolveTargets({ goal_profile: 'unknown_profile' as never }, {}, core), {
    code: 'PROFILE_INVALID',
  });
});
