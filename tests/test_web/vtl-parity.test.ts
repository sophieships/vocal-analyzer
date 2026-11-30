// The browser's vocal-tract-length conversion returns the engine's number for
// the same dispersion, row for row of tests/fixtures/web/vtl-parity.json, which
// tests/test_models/test_vtl_parity_fixture.py writes from
// models.acoustics.vtl_cm_from_dispersion.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { vtlCm } from '../../web/app/settings-logic';

const rows: Array<{ dispersion_hz: number; vtl_cm: number }> = JSON.parse(
  readFileSync(new URL('../fixtures/web/vtl-parity.json', import.meta.url), 'utf8')
);

test('vtlCm equals the Python conversion for every fixture row', () => {
  assert.ok(rows.length > 200, `fixture has ${rows.length} rows`);
  const mismatches = rows
    .filter((row) => vtlCm(row.dispersion_hz) !== row.vtl_cm)
    .map(
      (row) => `${row.dispersion_hz} Hz: browser ${vtlCm(row.dispersion_hz)}, Python ${row.vtl_cm}`
    );
  assert.deepEqual(mismatches, []);
});

test('vtlCm rounds an exact tie at the second decimal to the even hundredth', () => {
  // 17500 / 1120 = 15.625 and 17500 / 800 = 21.875 exactly.
  assert.equal(vtlCm(1120), 15.62);
  assert.equal(vtlCm(800), 21.88);
});

test('vtlCm converts dispersions below 700 Hz past the 25 cm storage cap', () => {
  // 17500 / 500 = 35; 17500 / 600 = 29.1666...
  assert.equal(vtlCm(500), 35);
  assert.equal(vtlCm(600), 29.17);
});

test('vtlCm is null for a non-positive or non-finite dispersion', () => {
  for (const input of [0, -5, Number.NaN, Number.POSITIVE_INFINITY, null, undefined, '1000']) {
    assert.equal(vtlCm(input), null, String(input));
  }
});
