import assert from 'node:assert/strict';
import test from 'node:test';
import cases from '../fixtures/web/goal_fingerprint_cases.json';
import definition from '../fixtures/web/digest_definition.json';
import {
  canonicalDefinition,
  definitionDigest,
  effectiveGoalFingerprint,
} from '../../web/app/application/targets';

for (const row of cases)
  test(`goal fingerprint: ${row.name}`, async () => {
    const args = row.args as Parameters<typeof effectiveGoalFingerprint>;
    if (row.error) await assert.rejects(effectiveGoalFingerprint(...args), /finite/);
    else assert.equal(await effectiveGoalFingerprint(...args), row.expected);
  });
test('definition digest sorts keys by code point and keeps full-precision numbers', async () => {
  const payload = {
    b: 1e21,
    g: [true, null, 'x'],
    a: 0.25,
    c: 8.0,
    d: -0,
    e: 1e-7,
    f: 1000000000000000128,
    '😀': 1,
    '\ufffd': 2,
  };
  assert.equal(
    canonicalDefinition(payload),
    '{"a":0.25,"b":1e+21,"c":8,"d":0,"e":1e-7,"f":1000000000000000100,"g":[true,null,"x"],"\ufffd":2,"😀":1}'
  );
  assert.equal(await definitionDigest(payload), 'd18d9b429dca3864');
  assert.notEqual(
    await definitionDigest({ time_s: 0.21 }),
    await definitionDigest({ time_s: 0.24 })
  );
  await assert.rejects(definitionDigest({ value: Number.POSITIVE_INFINITY }), /finite/);
});
test('definition digest of an exercise definition', async () => {
  assert.equal(await definitionDigest(definition), '022bc25f298329b5');
});
