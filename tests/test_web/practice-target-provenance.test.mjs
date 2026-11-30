// Where Practice's targets come from, named under the stage (#954, X04/F18): the goal band, this
// exercise's target and the anchor it was set from, side by side, in idle, recording and the recap,
// with a profile goal, a custom goal and tracking only. The served goal band, the exercise list's
// target and tolerance are the fixture's; the "about" range is worked out by hand from them, and
// the saved record carries the same goal and anchor.
import assert from 'node:assert/strict';
import test from 'node:test';
import { drain } from './practice-registry-fixture.mjs';
import { extras, reveal, setup, sing } from './practice-pitch-target-fixture.mjs';

// The target block at idle, while recording, in the recap before and after the reveal; then the saved record's target.
async function throughATake(c) {
  const seen = [extras(c)];
  await c.start();
  seen.push(extras(c));
  sing(c, [150, 0, true]);
  await c.stop('take-1');
  seen.push(extras(c));
  await reveal(c);
  seen.push(extras(c));
  await c.click(c.hooks.ui.saveBtn);
  await drain();
  return { seen, target: c.creates[0].context.target };
}

const pick = ({ goal_low_hz, goal_high_hz, anchor_hz, anchor_source }) => ({
  goal_low_hz,
  goal_high_hz,
  anchor_hz,
  anchor_source,
});

test("a feminine goal reads as the goal band and a 180 Hz Chant as this exercise's target, about 170–190 Hz", async (t) => {
  const c = await setup(t, { goal: [165, 255] });
  assert.equal(
    c.hooks.ui.gaugesRow.querySelector('.va-band-line__value').textContent,
    '165–255 Hz'
  );
  // ±95 cents is a factor of 2^(95/1200) = 1.0564: 180 / 1.0564 = 170.4 and 180 × 1.0564 = 190.2.
  const { seen, target } = await throughATake(c);
  for (const text of seen) {
    assert.match(
      text,
      /Your band165–255 HzThis exercise's target180 Hz ±95 cents, about 170–190 HzAnchor from your recordings \(180 Hz\)/
    );
  }
  assert.deepEqual(pick(target), {
    goal_low_hz: 165,
    goal_high_hz: 255,
    anchor_hz: 180,
    anchor_source: 'history',
  });
});

test('a custom goal with a saved anchor reads as the goal band beside the saved practice anchor', async (t) => {
  const c = await setup(t, {
    exercise: 'constant-pitch',
    goal: [150, 200],
    anchor: 185.3,
    source: 'saved',
    pitch: { low: 150, high: 200, anchor: 185.3 },
  });
  assert.equal(
    c.hooks.ui.gaugesRow.querySelector('.va-band-line__label').textContent,
    'Your custom band'
  );
  // ±115 cents is a factor of 2^(115/1200) = 1.0687: 185.3 / 1.0687 = 173.4 and 185.3 × 1.0687 = 198.0.
  const { seen, target } = await throughATake(c);
  for (const text of seen) {
    assert.match(
      text,
      /Your band150–200 HzThis exercise's target185\.3 Hz ±115 cents, about 173–198 HzSaved practice anchor \(185\.3 Hz\)/
    );
  }
  assert.deepEqual(pick(target), {
    goal_low_hz: 150,
    goal_high_hz: 200,
    anchor_hz: 185.3,
    anchor_source: 'saved',
  });
});

test('tracking only has no goal band, and the exercise keeps its target from the default 180 Hz', async (t) => {
  const c = await setup(t, { goal: null, source: 'default' });
  assert.equal(c.hooks.ui.gaugesRow.querySelector('.va-band-line__value').textContent, 'No band');
  const { seen, target } = await throughATake(c);
  for (const text of seen) {
    assert.match(
      text,
      /Your bandNo bandThis exercise's target180 Hz ±95 cents, about 170–190 HzDefault anchor \(180 Hz\)/
    );
  }
  assert.deepEqual(pick(target), {
    goal_low_hz: null,
    goal_high_hz: null,
    anchor_hz: 180,
    anchor_source: 'default',
  });
});

test("the goal band follows a goal edit at idle, and keeps the take's goal band through a take", async (t) => {
  const c = await setup(t, { goal: [165, 255] });
  c.bodies.sessions.targets.pitch = { low: 160, high: 250 };
  await c.activate();
  assert.match(extras(c), /Your band160–250 Hz/);
  await c.start();
  c.bodies.sessions.targets.pitch = { low: 170, high: 260 };
  await c.activate();
  sing(c, [150, 0, true]);
  assert.match(extras(c), /Your band160–250 Hz/);
  await c.stop('take-1');
  await reveal(c);
  assert.match(extras(c), /Your band160–250 Hz/);
  await c.discard();
  assert.match(extras(c), /Your band170–260 Hz/);
});
