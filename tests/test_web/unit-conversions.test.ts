import assert from 'node:assert/strict';
import test from 'node:test';
import {
  bandError,
  diffOverrides,
  dispersionHz,
  pitchRangeError,
  resonanceBand,
  resonanceReading,
  vtlCm,
  vtlCmValues,
} from '../../web/app/settings-logic';

// Apparent tract length in cm is 35000 / (2 * dispersion in Hz), so
// 1000 Hz is 17.5 cm and 1250 Hz is 14 cm.

test('a tract length edited in centimeters converts back to the exact dispersion', () => {
  // 35000 / (2 * 12.8) = 1367.1875
  assert.ok(Math.abs(dispersionHz(12.8) - 1367.1875) < 1e-9);
  assert.equal(vtlCm(dispersionHz(12.8)), 12.8);
  assert.ok(Number.isNaN(dispersionHz(-14)));
});

test('a series in centimeters keeps each missing frame in its place', () => {
  // 35000 / (2 * 1200) = 14.583, shown to two decimals.
  assert.deepEqual(vtlCmValues([1250, null, 1200]), [14, null, 14.58]);
});

test('a resonance band swaps its edges in centimeters and keeps them in Hz', () => {
  const band = { low: 1000, high: 1250 };
  assert.deepEqual(resonanceBand(band, 'vtl_cm'), { low: 14, high: 17.5 });
  assert.deepEqual(resonanceBand(band, 'dispersion_hz'), band);
  assert.deepEqual(resonanceBand(band), band);
});

test('a resonance band with one edge is not shown in either unit', () => {
  for (const unit of ['dispersion_hz', 'vtl_cm'])
    for (const band of [{ low: 1000 }, { high: 1250 }, { low: null, high: 1250 }])
      assert.equal(resonanceBand(band, unit), null);
});

test('a resonance reading is in Hz until centimeters are chosen, and never NaN', () => {
  assert.deepEqual(resonanceReading(1250), { value: 1250, unit: 'Hz', digits: 0 });
  assert.deepEqual(resonanceReading(1250, 'vtl_cm'), { value: 14, unit: 'cm', digits: 1 });
  assert.equal(resonanceReading(Number.NaN).value, null);
});

test('moving one edge of a band, even slightly, saves the edited band', () => {
  const defaults = { expressiveness: { low: 3, high: 6 }, pitch: { low: 145, high: 175 } };
  assert.deepEqual(
    diffOverrides(defaults, {
      expressiveness: { low: 3.1, high: 6 },
      pitch: { low: 145, high: 176 },
    }),
    { expressiveness: { low: 3.1, high: 6 }, pitch: { low: 145, high: 176 } }
  );
  assert.deepEqual(diffOverrides(defaults, { pitch: { low: 145, high: 175 } }), { pitch: null });
  assert.deepEqual(diffOverrides(defaults, { pitch: { low: null, high: 180 } }), {});
});

test('an exercise anchor stays with its own metric', () => {
  const edited = { pitch: { low: 150, high: 180 }, resonance: { low: 1100, high: 1200 } };
  assert.deepEqual(diffOverrides({}, edited, { pitch: { anchor: 165 }, resonance: null }), {
    pitch: { low: 150, high: 180, anchor: 165 },
    resonance: { low: 1100, high: 1200 },
  });
  assert.deepEqual(diffOverrides({}, edited, { pitch: { anchor: null } }), edited);
});

test('an incomplete band or pitch range asks for both numbers', () => {
  assert.equal(bandError('pitch', 145, null), 'Enter two numbers.');
  assert.equal(pitchRangeError(75, Number.NaN), 'Enter a pitch floor and a pitch ceiling.');
});

test('a pitch range outside the limits names the edge and the limit it crossed', () => {
  // The floor may be 40 to 600 Hz and the ceiling 100 to 1200 Hz.
  assert.equal(pitchRangeError(700, 800), 'The pitch floor must be at most 600 Hz.');
  assert.equal(pitchRangeError(75, 90), 'The pitch ceiling must be at least 100 Hz.');
});
