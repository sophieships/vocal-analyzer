// The trend's value axis (web/app/progress/trend.ts trendDomain), worked by hand on the demo profile:
// 165-255 Hz, 1175-1300 Hz and 3.0-6.0 ST.
import assert from 'node:assert/strict';
import test from 'node:test';
import { trendDomain } from '../../web/app/progress/trend';

test('a band draws the band plus one band width on each side, whatever the values', () => {
  // 1 ST of near margin: 165 / 2^(1/12) = 155.74 and 255 * 2^(1/12) = 270.16, both inside 75-345.
  assert.deepEqual(
    trendDomain([150, 190, 360], { low: 165, high: 255 }, { low: 155.74, high: 270.16 }),
    { min: 75, max: 345 }
  );
  assert.deepEqual(trendDomain([1200], { low: 1175, high: 1300 }, { low: 1141.1, high: 1338.6 }), {
    min: 1050,
    max: 1425,
  });
});

test('the band domain never goes below zero', () => {
  assert.deepEqual(trendDomain([4], { low: 3, high: 6 }, { low: 2.5, high: 6.5 }), {
    min: 0,
    max: 9,
  });
});

test("a narrow band's near boundary widens the domain", () => {
  // 145-146 Hz is 1 Hz wide; its near boundary 136.86-154.68 reaches past 144-147.
  assert.deepEqual(trendDomain([145], { low: 145, high: 146 }, { low: 136.86, high: 154.68 }), {
    min: 136.86,
    max: 154.68,
  });
});

test('without a band the domain spans the values plus a tenth of their spread', () => {
  const domain = trendDomain([212, 223], null, null);
  assert.equal(domain.min.toFixed(1), '210.9');
  assert.equal(domain.max.toFixed(1), '224.1');
});

test('one value without a band still spans a range', () => {
  // A twentieth of 200 Hz, 10 Hz, on each side.
  assert.deepEqual(trendDomain([200, 200], null, null), { min: 190, max: 210 });
});
