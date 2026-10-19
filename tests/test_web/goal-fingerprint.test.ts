import assert from 'node:assert/strict';
import test from 'node:test';
import cases from '../fixtures/web/goal_fingerprint_cases.json';
import definition from '../fixtures/web/digest_definition.json';
import { effectiveGoalFingerprint, definitionDigest } from '../../web/app/application/targets';

for (const row of cases) test(`goal fingerprint: ${row.name}`, async () => {
  const args = row.args as Parameters<typeof effectiveGoalFingerprint>;
  if (row.error) await assert.rejects(effectiveGoalFingerprint(...args), /finite/);
  else assert.equal(await effectiveGoalFingerprint(...args), row.expected);
});
test('definition digest uses sorted keys and numeric tenths', async () => {
  assert.equal(await definitionDigest(definition), '6a646c5a75ec529a');
});
