// The cents recap of a held-note take on the Practice surface: which takes show its lines, and the
// offset statistics the saved record and the take log row carry.
import assert from 'node:assert/strict';
import test from 'node:test';
import { storedTake } from './practice-registry-fixture.mjs';
import { numbers, reveal, setup, sing } from './practice-pitch-target-fixture.mjs';

const CENTS_LINES = /Median|Middle half of offsets|within ±|of clear voicing/;
const offsets = (record) => ({
  error_unit: record.error_unit,
  median_offset: record.median_offset,
  offset_iqr: record.offset_iqr,
  scored_seconds: record.scored_seconds,
});

test('a take scored in Hz shows none of the cents recap lines and saves no offsets', async (t) => {
  const c = await setup(t, {
    edit(lib) {
      const chant = lib.items.find((item) => item.id === 'chant');
      Object.assign(chant, { tolerance: 20, tolerance_unit: 'hz' });
    },
  });
  await c.start();
  assert.equal(c.hooks.state.take.score_method.error_unit, 'hz');
  sing(c, [150, 0, true]);
  await c.stop('hz-take');
  await reveal(c);
  assert.doesNotMatch(numbers(c), CENTS_LINES);
  await c.click(c.hooks.ui.saveBtn);
  // The module adds no field; the host's body leaves error_unit out and the offsets null.
  assert.deepEqual(offsets(c.creates[0]), {
    error_unit: undefined,
    median_offset: null,
    offset_iqr: null,
    scored_seconds: null,
  });
});

test('a cents take with no scored frame shows none of the cents recap lines and saves no offsets', async (t) => {
  const c = await setup(t);
  await c.start();
  // Voiced frames the exercise does not score: each carries a reason and no verdict.
  for (let i = 0; i < 150; i++) {
    c.clients.at(-1).cb.onPacket({
      frame: { voiced: true, f0_hz: 180, duration_s: 0.02, rms_dbfs: -20, timestamp_s: i * 0.02 },
      exercise: {
        exercise_id: 'chant',
        metric: 'pitch_hz',
        observed_value: 180,
        target_value: 180,
        error: null,
        error_unit: 'cents',
        reason: 'steps too close to score',
        reasons: [],
        timestamp_s: i * 0.02,
      },
    });
  }
  await c.stop('unscored-take');
  await reveal(c);
  assert.doesNotMatch(numbers(c), CENTS_LINES);
  assert.match(numbers(c), /No voiced frames were scored/);
  await c.click(c.hooks.ui.saveBtn);
  // The module adds no field; the host's body leaves error_unit out and the offsets null.
  assert.deepEqual(offsets(c.creates[0]), {
    error_unit: undefined,
    median_offset: null,
    offset_iqr: null,
    scored_seconds: null,
  });
});

// 100 frames at +50 cents and 100 at −50, sorted: indexes 0–99 hold −50, 100–199 hold +50.
// Median of an even count: the mean of the two middle values, (−50 + 50) / 2 = 0.
// Spread: the 75th minus the 25th percentile, each at index p · (n − 1) with linear interpolation:
// 0.25 · 199 = 49.75 lies between two −50s, 0.75 · 199 = 149.25 between two +50s, so 50 − (−50) = 100.
// Scored time: 200 frames of 20 ms, 4,000 ms, saved as exactly 4 s (a float sum of 0.02 s gives 4.000000000000003).
test('a split take saves median 0 and spread 100 in the record and in the take log row a reload recovers', async (t) => {
  const c = await setup(t);
  await c.start();
  sing(c, [100, 50, true], [100, -50, true]);
  await c.stop('split-take');
  await reveal(c);
  const row = offsets((await storedTake(c.window, c.hooks.state.take.record_id)).practice);
  await c.click(c.hooks.ui.saveBtn);
  const saved = offsets(c.creates[0]);
  for (const record of [row, saved]) {
    assert.equal(record.error_unit, 'cents');
    assert.equal(record.median_offset, 0);
    assert.equal(record.offset_iqr, 100);
    assert.equal(record.scored_seconds, 4);
  }
  assert.deepEqual(row, saved);
});

// The production replay (#950): 198 frames at −294.4777 cents and 198 at +303.5011, about ±300.
// Median: indexes 197 and 198 of 396 straddle the two runs, (−294.4777 + 303.5011) / 2 = 4.5117.
// Spread: 0.25 · 395 = 98.75 lies inside the low run and 0.75 · 395 = 296.25 inside the high run,
// so 303.5011 − (−294.4777) = 597.9788. Scored time: 396 · 0.02 s = 7.92 s.
test('the bimodal replay saves the centered median and the wide spread in the record and the take log row', async (t) => {
  const c = await setup(t);
  await c.start();
  sing(c, [198, -294.4777, false], [198, 303.5011, false]);
  await c.stop('replay-take');
  await reveal(c);
  assert.match(
    numbers(c),
    /Median centered \(within 15 cents\)Middle half of offsets spans 598 cents0% within ±95 cents/
  );
  const row = offsets((await storedTake(c.window, c.hooks.state.take.record_id)).practice);
  await c.click(c.hooks.ui.saveBtn);
  const saved = offsets(c.creates[0]);
  for (const record of [row, saved]) {
    assert.deepEqual(
      [
        record.error_unit,
        record.median_offset.toFixed(4),
        record.offset_iqr.toFixed(4),
        record.scored_seconds.toFixed(2),
      ],
      ['cents', '4.5117', '597.9788', '7.92']
    );
  }
  assert.deepEqual(row, saved);
});
