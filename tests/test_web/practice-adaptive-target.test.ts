// The adaptive pitch target's step rule and the cents recap, with hand-worked values.
import assert from 'node:assert/strict';
import test from 'node:test';
import { nextAnchor, offeredAnchor, savedInitial, stepContext, type TakeEvidence } from '../../web/app/practice/adaptive-target';
import { centsRecapLines, centsSummary } from '../../web/app/practice/cents-scoring';

const frames = (...runs: Array<[number, number]>) => runs.flatMap(([count, cents]) => Array(count).fill(cents) as number[]);
// 20 ms frames with no gaps; `within` is how many sat inside the tolerance.
function take(errors: number[], within: number, frameMs = 20, qualityFine = true): TakeEvidence {
  return { errors, within, scoredMs: errors.length * frameMs, intervalMs: errors.length * frameMs, qualityFine };
}
const GOAL = { low: 165, high: 255 };

test('a centred take advances only when 4 in 5 scored frames are within tolerance, counted raw', () => {
  const advance = nextAnchor(180, 180, GOAL, 95, take(frames([320, 0], [80, 200]), 320));
  assert.equal(advance.action, 'hold');
  assert.deepEqual(nextAnchor(180, 180, { low: 200, high: 260 }, 95, take(frames([320, 0], [80, 200]), 320)).action, 'up');
  const up = nextAnchor(180, 180, { low: 200, high: 260 }, 95, take(frames([320, 0], [80, 200]), 320));
  assert.equal(Number(up.nextHz.toFixed(4)), 185.2744);
  assert.deepEqual(nextAnchor(180, 180, { low: 200, high: 260 }, 95, take(frames([319, 0], [81, 200]), 319)),
    { action: 'hold', nextHz: 180, reason: 'spread' });
  assert.deepEqual(nextAnchor(180, 180, { low: 200, high: 260 }, 95, take(frames([150, 0], [100, 200]), 150)),
    { action: 'hold', nextHz: 180, reason: 'spread' });
});

test('a bimodal take with a centred median holds the target', () => {
  assert.deepEqual(nextAnchor(180, 180, { low: 200, high: 260 }, 95, take(frames([200, -300], [200, 300]), 0)),
    { action: 'hold', nextHz: 180, reason: 'spread' });
  const replay = take(frames([198, -294.4777], [198, 303.5011]), 0);
  assert.deepEqual(nextAnchor(180, 180, { low: 200, high: 260 }, 115, replay), { action: 'hold', nextHz: 180, reason: 'spread' });
  assert.deepEqual(centsRecapLines(centsSummary(replay), 115), [
    'Median centred (within 15 cents)',
    'Middle half of offsets spans 598 cents',
    '0% within ±115 cents of the target',
    'Scored 7.9 s of clear voicing; silence and uncertain frames are left out',
  ]);
});

test('a take needs 2 s scored over 4/5 of its held-note interval and a clean recording', () => {
  // 99 frames of 20 ms are 1,980 ms; 100 frames are exactly 2,000 ms.
  assert.deepEqual(nextAnchor(180, 180, { low: 200, high: 260 }, 95, take(frames([99, 0]), 99)),
    { action: 'hold', nextHz: 180, reason: 'unusable' });
  assert.equal(nextAnchor(180, 180, { low: 200, high: 260 }, 95, take(frames([100, 0]), 100)).action, 'up');
  // 150 frames are 3,000 ms scored; 3,000 · 5 = 15,000 = 3,750 · 4, so 3,750 ms is the widest interval covered 4/5.
  const gappy = { ...take(frames([150, 0]), 150), intervalMs: 3751 };
  assert.deepEqual(nextAnchor(180, 180, { low: 200, high: 260 }, 95, gappy), { action: 'hold', nextHz: 180, reason: 'unusable' });
  assert.equal(nextAnchor(180, 180, { low: 200, high: 260 }, 95, { ...gappy, intervalMs: 3750 }).action, 'up');
  assert.equal(nextAnchor(180, 180, { low: 200, high: 260 }, 95, take(frames([150, 0]), 150, 20, false)).action, 'hold');
});

test('a retreat needs a stable miss away from the goal', () => {
  const below = nextAnchor(180, 170, { low: 200, high: 260 }, 95, take(frames([150, -100]), 0));
  assert.equal(below.action, 'down');
  assert.equal(Number(below.nextHz.toFixed(4)), 174.8757);
  assert.deepEqual(nextAnchor(180, 170, { low: 200, high: 260 }, 95, take(frames([110, -100], [40, -60]), 0)),
    { action: 'hold', nextHz: 180, reason: 'unsteady' });
  assert.deepEqual(nextAnchor(180, 170, { low: 200, high: 260 }, 95, take(frames([150, 100]), 0)),
    { action: 'hold', nextHz: 180, reason: 'overshoot' });
});

test('steps stay between 60 and 700 Hz and inside the corridor from the initial anchor', () => {
  assert.deepEqual(nextAnchor(60, 60, GOAL, 115, take(frames([150, -100]), 0)), { action: 'hold', nextHz: 60, reason: 'edge' });
  assert.deepEqual(nextAnchor(700, 700, GOAL, 115, take(frames([150, 100]), 0)), { action: 'hold', nextHz: 700, reason: 'edge' });
  assert.deepEqual(nextAnchor(150, 150, GOAL, 115, take(frames([150, -100]), 0)), { action: 'hold', nextHz: 150, reason: 'edge' });
  assert.equal(nextAnchor(150, 150, GOAL, 115, take(frames([150, 0]), 150)).nextHz.toFixed(4), '154.3953');
  assert.deepEqual(nextAnchor(300, 300, GOAL, 115, take(frames([150, 100]), 0)), { action: 'hold', nextHz: 300, reason: 'edge' });
  assert.equal(nextAnchor(300, 300, GOAL, 115, take(frames([150, 0]), 150)).nextHz.toFixed(4), '291.4596');
  // From a saved 154.4 Hz whose initial anchor was 150 Hz, a retreat stops at 150 Hz.
  const back = nextAnchor(154.4, 150, GOAL, 115, take(frames([150, -100]), 0));
  assert.deepEqual([back.action, back.nextHz.toFixed(1)], ['down', '150.0']);
  assert.deepEqual(nextAnchor(200, 150, GOAL, 115, take(frames([150, 0]), 150)), { action: 'hold', nextHz: 200, reason: 'inside' });
});

test('the first-use offer is the measured median, only from a usable take', () => {
  // 120 Hz against a 180 Hz default: 1200 * log2(120 / 180) = -701.955 cents.
  assert.equal(offeredAnchor(180, take(frames([150, -701.955]), 0)), 120);
  assert.equal(offeredAnchor(180, take(frames([99, -701.955]), 0)), null);
  assert.equal(offeredAnchor(180, take(frames([150, -701.955]), 0, 20, false)), null);
  assert.equal(offeredAnchor(180, take(frames([150, -2000]), 0)), null);
  // An accepted 120 Hz under 165–255 Hz: the next centred take steps 50 cents, 120 × 2^(50/1200) = 123.5163 Hz.
  const next = nextAnchor(120, 120, GOAL, 95, take(frames([150, 0]), 150));
  assert.deepEqual([next.action, next.nextHz.toFixed(4)], ['up', '123.5163']);
});

test('a saved step context applies only to the goal it was saved for', () => {
  const target = { anchor_hz: 154.4, anchor_source: 'saved', anchor_source_record_id: null, goal_low_hz: 165, goal_high_hz: 255,
    goal_direction: 'raise', goal_fingerprint: 'goal-a' } as const;
  const saved = JSON.stringify(stepContext(150, target));
  assert.equal(savedInitial(saved, target), 150);
  assert.equal(savedInitial(saved, { ...target, goal_low_hz: 160 }), null);
  assert.equal(savedInitial(saved, { ...target, goal_fingerprint: 'goal-b' }), null);
  assert.equal(savedInitial('not json', target), null);
  assert.equal(savedInitial(null, target), null);
});

test('offset wording names the side and the size in semitones', () => {
  const lines = (errors: number[]) => centsRecapLines(centsSummary(take(errors, 0)), 95)[0];
  assert.equal(lines([-100, -100, -100]), 'Median 100 cents below target, about 1 semitone');
  assert.equal(lines([60, 60]), 'Median 60 cents above target, about half a semitone');
  assert.equal(lines([20]), 'Median 20 cents above target, less than half a semitone');
  assert.equal(centsRecapLines(centsSummary(take(frames([100, -200], [100, 200]), 0)), 95)[1], 'Middle half of offsets spans 400 cents');
  assert.deepEqual(centsRecapLines(null, 95), ['No voiced frames were scored']);
});

test('the recap statistics take the median of an even count as the mean of its middle pair', () => {
  // 100 at +50 and 100 at −50: median (−50 + 50) / 2 = 0; quartiles at indexes 49.75 and 149.25 of
  // the sorted 200 sit inside each run, so the spread is 50 − (−50) = 100.
  assert.deepEqual(centsSummary(take(frames([100, 50], [100, -50]), 200)),
    { medianOffsetCents: 0, offsetIqrCents: 100, scoredMs: 4000, percentWithin: 100 });
  // Exactly ±300 cents, 198 of each: median 0 and spread 600. The replay's 4.5117 and 597.9788 come
  // from its measured offsets, −294.4777 and +303.5011, not from ±300.
  const exact = centsSummary(take(frames([198, -300], [198, 300]), 0))!;
  assert.deepEqual([exact.medianOffsetCents, exact.offsetIqrCents, exact.percentWithin], [0, 600, 0]);
  const replay = centsSummary(take(frames([198, -294.4777], [198, 303.5011]), 0))!;
  assert.deepEqual([replay.medianOffsetCents.toFixed(4), replay.offsetIqrCents.toFixed(4)], ['4.5117', '597.9788']);
});
