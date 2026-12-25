// Where the next take's pitch target stops moving, and which measured anchors are offered.
import assert from 'node:assert/strict';
import test from 'node:test';
import type { TakeTarget } from '../../web/app/application/generated';
import {
  nextAnchor,
  offeredAnchor,
  savedInitial,
  stepContext,
  type TakeEvidence,
} from '../../web/app/practice/adaptive-target';

const TOLERANCE = 95;
// A steady 3 s take, every 20 ms frame `cents` away from the target.
const steady = (cents: number): TakeEvidence => ({
  errors: Array<number>(150).fill(cents),
  within: Math.abs(cents) <= TOLERANCE ? 150 : 0,
  scoredMs: 3000,
  intervalMs: 3000,
  qualityFine: true,
});
const near = (actual: number, expected: number) =>
  assert.ok(Math.abs(actual - expected) < 0.01, `${actual} is not ${expected}`);

test('a target exactly on either edge of the goal is inside it and stays', () => {
  const goal = { low: 165, high: 255 };
  for (const edge of [165, 255])
    assert.deepEqual(nextAnchor(edge, 180, goal, TOLERANCE, steady(0)), {
      action: 'hold',
      nextHz: edge,
      reason: 'inside',
    });
});

test('a take needs 2 s of scored sound, not 2 s from its first frame to its last', () => {
  // 1,600 ms scored over 2,000 ms is exactly 4/5 covered, but under the 2 s needed.
  const short = { ...steady(0), scoredMs: 1600, intervalMs: 2000 };
  assert.deepEqual(nextAnchor(180, 180, { low: 200, high: 260 }, TOLERANCE, short), {
    action: 'hold',
    nextHz: 180,
    reason: 'unusable',
  });
});

test('a retreat may go one tolerance beyond the goal, and stops there', () => {
  // One tolerance is a ratio of 2^(95/1200) = 1.05641; a 50-cent step is 2^(50/1200) = 1.02930.
  // Down from 180: the step reaches 174.88, the limit is 185 / 1.05641 = 175.12.
  const down = nextAnchor(180, 180, { low: 185, high: 255 }, TOLERANCE, steady(-200));
  assert.equal(down.action, 'down');
  near(down.nextHz, 175.12);
  // Up from 260: the step reaches 267.62, the limit is 250 * 1.05641 = 264.10.
  const up = nextAnchor(260, 260, { low: 165, high: 250 }, TOLERANCE, steady(200));
  assert.equal(up.action, 'up');
  near(up.nextHz, 264.1);
});

test('a step cut short by the limit counts as a move only from 0.1 Hz', () => {
  // The limit is 175.12, shown as 175.1. From 175.4 that is still a move; from 175.1 it is not.
  const goal = { low: 185, high: 255 };
  const last = nextAnchor(175.4, 180, goal, TOLERANCE, steady(-200));
  assert.equal(last.action, 'down');
  near(last.nextHz, 175.12);
  assert.deepEqual(nextAnchor(175.1, 180, goal, TOLERANCE, steady(-200)), {
    action: 'hold',
    nextHz: 175.1,
    reason: 'edge',
  });
});

test('no step leaves 60 to 700 Hz', () => {
  // 61 / 1.02930 = 59.26 and 690 * 1.02930 = 710.2, both past the bounds.
  const low = nextAnchor(61, 61, { low: 62, high: 90 }, TOLERANCE, steady(-200));
  assert.deepEqual(low, { action: 'down', nextHz: 60 });
  const high = nextAnchor(690, 690, { low: 500, high: 680 }, TOLERANCE, steady(200));
  assert.deepEqual(high, { action: 'up', nextHz: 700 });
});

test('a measured anchor is offered to the tenth, from 60 to 700 Hz inclusive', () => {
  // 100 cents above 180 is 180 * 1.059463 = 190.703.
  assert.equal(offeredAnchor(180, steady(100)), 190.7);
  // An octave is 1200 cents, so 120 down is 60 and 350 up is 700.
  assert.equal(offeredAnchor(120, steady(-1200)), 60);
  assert.equal(offeredAnchor(119.8, steady(-1200)), null);
  assert.equal(offeredAnchor(350, steady(1200)), 700);
  assert.equal(offeredAnchor(350.1, steady(1200)), null);
});

test('the first anchor is saved to the tenth and dropped once any part of the goal changes', () => {
  const target: TakeTarget = {
    anchor_hz: 173.4,
    anchor_source: 'history',
    anchor_source_record_id: null,
    goal_fingerprint: 'goal',
    goal_low_hz: 165,
    goal_high_hz: 255,
    goal_direction: 'up',
  };
  const saved = JSON.stringify(stepContext(173.44, target));
  assert.equal(savedInitial(saved, target), 173.4);
  assert.equal(savedInitial(saved, { ...target, goal_low_hz: 170 }), null);
  assert.equal(savedInitial(saved, { ...target, goal_high_hz: 260 }), null);
  assert.equal(savedInitial(saved, { ...target, goal_direction: 'down' }), null);
  assert.equal(savedInitial(saved, { ...target, goal_fingerprint: 'other' }), null);
});
