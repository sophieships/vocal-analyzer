// The adaptive pitch target's saved steps on the Practice surface: the values a corridor step saves,
// a retreat after a reload, a band edit during the recap, and Start while a step is being written.
import assert from 'node:assert/strict';
import test from 'node:test';
import { deferred, drain } from './practice-registry-fixture.mjs';
import {
  decision,
  extras,
  library,
  qualifyingTake,
  reveal,
  setup,
  sing,
} from './practice-pitch-target-fixture.mjs';

// Constant pitch scores within ±115 cents; the goal band is 165–255 Hz.
const corridor = (anchor, pitch = { anchor }) => ({
  anchor,
  source: 'saved',
  goal: [165, 255],
  pitch,
  exercise: 'constant-pitch',
});

// Each case: the saved anchor, and the anchor a qualifying take (median 0, 80% within) saves.
// 150 Hz steps up toward the band, 150 · 2^(50/1200) = 154.3953, saved to 0.1 Hz as 154.4.
// 300 Hz steps down toward it, 300 · 2^(−50/1200) = 291.4596, saved as 291.5.
for (const [start, saved] of [
  [150, 154.4],
  [300, 291.5],
]) {
  test(`a qualifying take from ${start} Hz saves the step as ${saved} Hz`, async (t) => {
    const c = await setup(t, corridor(start));
    await qualifyingTake(c, 'take-1');
    await reveal(c);
    c.library = library(saved, 'saved');
    await c.click(c.hooks.ui.saveBtn);
    await drain();
    assert.equal(c.patches.length, 1);
    assert.equal(c.patches[0].target_overrides.pitch.anchor, saved);
    assert.equal(
      JSON.parse(c.patches[0].target_overrides.pitch.step_context).initial_anchor_hz,
      start
    );
  });
}

test('after a reload, a retreat from 154.4 Hz returns to the initial 150 Hz and keeps it as the initial bound', async (t) => {
  const first = await setup(t, corridor(150));
  await qualifyingTake(first, 'take-1');
  await reveal(first);
  assert.match(decision(first), /Next take: target steps up to 154\.4 Hz when you save/);
  first.library = library(154.4, 'saved');
  await first.click(first.hooks.ui.saveBtn);
  await drain();
  const advanced = first.patches[0].target_overrides.pitch;
  assert.equal(advanced.anchor, 154.4);
  assert.equal(JSON.parse(advanced.step_context).initial_anchor_hz, 150);

  // The reload: a fresh page reads the saved override and the exercise list at 154.4 Hz.
  const second = await setup(t, corridor(154.4, advanced));
  assert.match(extras(second), /Saved practice anchor \(154\.4 Hz\)/);
  await second.start();
  // A stable miss away from the goal: every frame 100 cents below the target.
  sing(second, [150, -100, true]);
  await second.stop('take-2');
  await reveal(second);
  assert.match(decision(second), /Next take: target steps down to 150 Hz when you save/);
  second.library = library(150, 'saved');
  await second.click(second.hooks.ui.saveBtn);
  await drain();
  assert.equal(second.patches.length, 1);
  const retreated = second.patches[0].target_overrides.pitch;
  assert.equal(retreated.anchor, 150);
  assert.equal(JSON.parse(retreated.step_context).initial_anchor_hz, 150);
});

test('a band edit during the recap cancels the pending step', async (t) => {
  const c = await setup(t);
  await qualifyingTake(c, 'take-1');
  await reveal(c);
  assert.match(decision(c), /Next take: target steps up to 185\.3 Hz when you save/);
  await c.M.prefs.patch({ target_overrides: { pitch: { low: 210, high: 270 } } });
  await drain();
  assert.match(
    decision(c),
    /Your band or anchor changed during this take, so the next target is not moved/
  );
  await c.click(c.hooks.ui.saveBtn);
  await drain();
  assert.deepEqual(c.patches, [{ target_overrides: { pitch: { low: 210, high: 270 } } }]);
});

test('Start stays locked while the step is being written', async (t) => {
  const c = await setup(t);
  const write = deferred();
  const patch = c.M.application.patchPreferences;
  c.M.application.patchPreferences = async (body) => {
    await write.promise;
    return patch(body);
  };
  await qualifyingTake(c, 'take-1');
  await reveal(c);
  c.library = library(185.3, 'saved');
  await c.click(c.hooks.ui.saveBtn);
  await drain();
  assert.equal(c.patches.length, 0, 'the write is still in flight');
  assert.equal(c.hooks.ui.transportBtn.getAttribute('aria-disabled'), 'true');
  write.resolve();
  await drain();
  assert.equal(c.patches.length, 1);
  assert.notEqual(c.hooks.ui.transportBtn.getAttribute('aria-disabled'), 'true');
  assert.match(extras(c), /Saved practice anchor \(185\.3 Hz\)/);
});
