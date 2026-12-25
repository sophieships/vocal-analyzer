/** Checks the study's own arithmetic: TZ=UTC node_modules/.bin/tsx --test <this file> */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { loadVocalCore } from '../../../web/vocal-core/vocal-core';
import { lineAndTruth, percentages } from './checks';
import { DAY_MS, DAYS, simulateLearner, trueChange, YEAR_START } from './learners';
import { captures, changeInShare, setupChanges } from './rules';

const at = (day: number) => new Date(YEAR_START + day * DAY_MS).toISOString();

test('each history ends where its name says', () => {
  assert.equal(trueChange('no change', 4, 300), 0);
  assert.equal(trueChange('steady gain', 4, DAYS), 4);
  assert.equal(trueChange('gain that fades', 4, 150), 4);
  assert.equal(trueChange('gain that fades', 4, 310), 0);
  assert.equal(trueChange('plateau', 4, 120), 4);
  assert.equal(trueChange('plateau', 4, 360), 4);
  assert.equal(trueChange('month off', 4, 180), 2);
  assert.equal(trueChange('month off', 4, 210), 1);
  assert.equal(trueChange('month off', 4, DAYS), 4);
  assert.deepEqual(
    [199, 200, 213, 214].map((day) => trueChange('illness', 4, day)),
    [0, -2, -2, 0]
  );
});

test('a line that rises while the voice stays the same is a contradiction', () => {
  const points = [
    { t: at(0), v: 150 },
    { t: at(10), v: 165 },
  ];
  // 15 of 270 Hz is above a twentieth of the height; 13 of 270 is below it.
  assert.deepEqual(
    lineAndTruth(points, () => 150, 270),
    { drawn: 'up', known: 'flat' }
  );
  assert.equal(lineAndTruth([points[0], { t: at(10), v: 163 }], () => 150, 270).drawn, 'flat');
});

test('only a summary with three percentages gives a trend', () => {
  assert.deepEqual(percentages('Blind carryover · oldest first · 26%, 30%, 100%.'), [26, 30, 100]);
  assert.equal(percentages('Blind carryover · 4 takes. Too few comparable days.'), null);
});

test('the change in share compares the middles of the first and last days', () => {
  const days = [10, 90, 20, 60, 50, 70].map((share) => ({ share }));
  assert.equal(changeInShare(days, 3), 40);
  assert.equal(changeInShare(days, 4), null);
});

test('a steady room is never a new setup, and one quiet day long ago ends a run only today', () => {
  assert.equal(setupChanges(captures(1, 100, 0, 0), 'any earlier'), 0);
  const levels = [-52, -60, -60, -68].map((noise) => ({
    ...captures(1, 1, 0, 0)[0],
    noise_floor_dbfs: noise,
    estimated_snr_db: 30,
  }));
  // 16 dB separates the first from the last, which is within 8 dB of the other two.
  assert.equal(setupChanges(levels, 'any earlier'), 1);
  assert.equal(setupChanges(levels, 'most earlier'), 0);
});

test('the same seed gives the same year, with targets from the shipped exercise library', async () => {
  const wasm = new URL('../../../web/vocal-core/vocal_core_wasm.wasm', import.meta.url);
  const core = await loadVocalCore(new WebAssembly.Module(readFileSync(wasm)));
  const [a, b] = [await simulateLearner(core, 1, 7), await simulateLearner(core, 1, 7)];
  assert.deepEqual(a.sessions, b.sessions);
  assert.deepEqual(a.practice, b.practice);
  assert.equal(a.history, 'steady gain');
  assert.equal(a.practice[0].context!.target.anchor_source, 'history');
  assert.ok(a.sessions.every((row, i) => !i || row.timestamp < a.sessions[i - 1].timestamp));
});
