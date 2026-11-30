// Keep today's target on the Practice recap (#932, D1 save-only stepping): before the rating or
// Skip it reads the same whatever the take earned, and kept, the take's Save writes no step. After
// the reveal the line names the next take's actual target, and focus follows each choice.
import assert from 'node:assert/strict';
import test from 'node:test';
import { drain } from './practice-registry-fixture.mjs';
import {
  button,
  extras,
  decision,
  numbers,
  qualifyingTake,
  recapText,
  reveal,
  setup,
  sing,
} from './practice-pitch-target-fixture.mjs';

const focused = (c) => c.window.document.activeElement;

test('Keep before the rating shows no outcome, and the take then saves with no step', async (t) => {
  const c = await setup(t);
  await qualifyingTake(c, 'take-1');
  assert.equal(decision(c), "Saving can move the next take's target.Keep today's target");
  await c.click(button(c, "Keep today's target"));
  assert.equal(focused(c).textContent, "The next take keeps today's target.");
  assert.equal(button(c, "Keep today's target"), undefined);
  assert.doesNotMatch(recapText(c), /185\.3|\d%|cents/);
  await reveal(c);
  assert.match(numbers(c), /80% within ±95 cents of the target/);
  assert.equal(decision(c), "Next take: target stays at 180 Hz (you kept today's target)");
  await c.click(c.hooks.ui.saveBtn);
  await drain();
  assert.equal(c.creates.length, 1);
  assert.deepEqual(c.patches, []);
  await c.start();
  assert.equal(c.hooks.state.take.target.anchor_hz, 180);
});

test('a holding take offers the same Keep, and kept it names the target rather than the hold reason', async (t) => {
  const c = await setup(t);
  await c.start();
  // Half at −300 and half at +300 cents: centered, but none within ±95, so the target holds.
  sing(c, [200, -300, false], [200, 300, false]);
  await c.stop('take-1');
  assert.equal(decision(c), "Saving can move the next take's target.Keep today's target");
  await c.click(button(c, "Keep today's target"));
  await reveal(c);
  assert.equal(decision(c), "Next take: target stays at 180 Hz (you kept today's target)");
  await c.discard();
  await c.start();
  sing(c, [200, -300, false], [200, 300, false]);
  await c.stop('take-2');
  await reveal(c);
  assert.equal(
    decision(c),
    'Next take: target stays at 180 Hz; moving it needs 4 in 5 scored frames within ±95 cents'
  );
  assert.deepEqual(c.patches, []);
});

test('Keep after the reveal moves focus to the line, and another rating does not undo it', async (t) => {
  const c = await setup(t);
  await qualifyingTake(c, 'take-1');
  await c.click(c.hooks.ui.main.querySelector('input[type="radio"][value="4"]'));
  await drain();
  const line = c.hooks.ui.recapDecision.firstElementChild;
  assert.equal(
    decision(c),
    "Next take: target steps up to 185.3 Hz when you saveKeep today's target"
  );
  await c.click(button(c, "Keep today's target"));
  assert.equal(
    focused(c).textContent,
    "Next take: target stays at 180 Hz (you kept today's target)"
  );
  await c.click(c.hooks.ui.main.querySelector('input[type="radio"][value="2"]'));
  await drain();
  assert.equal(
    c.hooks.ui.recapDecision.firstElementChild,
    line,
    'the decision is the same node after a re-rating'
  );
  assert.equal(decision(c), "Next take: target stays at 180 Hz (you kept today's target)");
  assert.equal(
    c.hooks.ui.recapNumbers.querySelectorAll('.va-step-results__step').length,
    1,
    'the step results show once'
  );
  await c.click(c.hooks.ui.saveBtn);
  await drain();
  assert.deepEqual(c.patches, []);
});

test('declining the starting target keeps 180 Hz under a 200–260 Hz goal and focuses the line that says so', async (t) => {
  const c = await setup(t, { source: 'default', goal: [200, 260] });
  await c.start();
  // 3 s centered 701.955 cents under 180 Hz: 120 Hz.
  sing(c, [150, -701.955, false]);
  await c.stop('take-1');
  assert.equal(
    c.hooks.ui.recapDecision.firstElementChild.hidden,
    true,
    'a default anchor has nothing to keep before the reveal'
  );
  await reveal(c);
  await c.click(button(c, 'Keep the default 180 Hz'));
  assert.equal(focused(c).textContent, 'Next take: target stays at 180 Hz (you kept the default)');
  await c.click(c.hooks.ui.saveBtn);
  await drain();
  assert.deepEqual(c.patches, []);
  assert.match(extras(c), /Default anchor \(180 Hz\)/);
  await c.start();
  assert.equal(c.hooks.state.take.target.anchor_hz, 180);
});

test('accepting the starting target focuses the line that names it', async (t) => {
  const c = await setup(t, { source: 'default', goal: [165, 255] });
  await c.start();
  sing(c, [150, -701.955, false]);
  await c.stop('take-1');
  await reveal(c);
  await c.click(button(c, 'Use 120 Hz as my starting target'));
  assert.equal(focused(c).textContent, 'Next take: target 120 Hz');
});
