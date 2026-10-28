// The adaptive pitch target on the Practice surface: the next take's target is saved only with the
// take, refreshed before Start unlocks, reset to the recordings' anchor, and offered on first use.
import assert from 'node:assert/strict';
import test from 'node:test';
import { drain } from './practice-registry-fixture.mjs';
import { aside, button, decision, library, numbers, qualifyingTake, recapText, reveal, setup, sing } from './practice-pitch-target-fixture.mjs';

test('a qualifying take proposes the next target and saves it only with the take', async t => {
  const c = await setup(t);
  assert.equal(c.hooks.ui.targetLine.value.textContent, '200–260 Hz');
  assert.match(aside(c), /This exercise's target180 Hz ±95 cents · about 170–190 Hz/);
  assert.match(aside(c), /Anchor from your recordings \(180 Hz\)/);
  await qualifyingTake(c, 'take-1');
  assert.equal(recapText(c).includes('185.3'), false, 'nothing about the outcome before the rating');
  await reveal(c);
  assert.match(numbers(c), /80% within ±95 cents of the target/);
  assert.match(decision(c), /Next take: target steps up to 185\.3 Hz when you save/);
  assert.deepEqual(c.patches, []);
  c.library = library(185.3, 'saved');
  await c.click(c.hooks.ui.saveBtn);
  await drain();
  assert.deepEqual(c.patches, [{ target_overrides: { pitch: { anchor: 185.3, step_context: JSON.stringify({
    initial_anchor_hz: 180, goal_fingerprint: c.creates[0].context.target.goal_fingerprint, goal_low_hz: 200, goal_high_hz: 260, goal_direction: null,
  }) } } }]);
  assert.equal(c.creates[0].error_unit, 'cents');
  assert.equal(c.creates[0].median_offset, 0);
  assert.match(aside(c), /Saved practice anchor \(185\.3 Hz\)/);
  assert.equal(c.hooks.ui.transportBtn.disabled, false);
});

test('Discard and Keep write nothing; Keep moves focus to the line that replaced it', async t => {
  const c = await setup(t);
  await qualifyingTake(c, 'take-1');
  await reveal(c);
  await c.discard();
  assert.deepEqual(c.patches, []);
  await qualifyingTake(c, 'take-2');
  await reveal(c);
  await c.click(button(c, "Keep today's target"));
  assert.equal(c.window.document.activeElement.textContent, "Next take: target stays at 180 Hz (you kept today's target)");
  await c.click(c.hooks.ui.saveBtn);
  assert.deepEqual(c.patches, []);
});

test('Start waits for the saved target to load, and Retry loads it', async t => {
  const c = await setup(t);
  await qualifyingTake(c, 'take-1');
  await reveal(c);
  c.exerciseFails = 1;
  c.library = library(185.3, 'saved');
  await c.click(c.hooks.ui.saveBtn);
  await drain();
  assert.equal(c.patches.length, 1);
  assert.equal(c.hooks.ui.transportBtn.disabled, true);
  assert.match(aside(c), /The new target hasn't loaded yet, so Start waits for it\./);
  await c.click(button(c, 'Retry'));
  assert.equal(c.hooks.ui.transportBtn.disabled, false);
  await c.start();
  assert.equal(c.hooks.state.take.target.anchor_hz, 185.3);
});

test('a failed write keeps the confirmed target and offers a retry', async t => {
  const c = await setup(t);
  await qualifyingTake(c, 'take-1');
  await reveal(c);
  c.patchFails = 1;
  await c.click(c.hooks.ui.saveBtn);
  await drain();
  assert.match(aside(c), /Couldn't save the next take's target; it stays at 180 Hz\./);
  assert.equal(c.hooks.ui.transportBtn.disabled, false);
  c.library = library(185.3, 'saved');
  await c.click(button(c, 'Retry'));
  assert.equal(c.patches.length, 2);
  assert.match(aside(c), /Saved practice anchor \(185\.3 Hz\)/);
});

for (const action of ['discardBtn', 'saveBtn']) for (const refreshFails of [false, true]) {
  test(`resetting the anchor during the recap keeps the band and cancels the step (${action}, refresh ${refreshFails ? 'fails' : 'loads'})`, async t => {
    const pitch = { low: 200, high: 260, anchor: 185.3, step_context: null };
    const c = await setup(t, { anchor: 185.3, source: 'saved', pitch });
    await qualifyingTake(c, 'take-1');
    await reveal(c);
    assert.match(decision(c), /target steps up to 190\.7 Hz/);
    c.library = library(180, 'history');
    c.exerciseFails = refreshFails ? 1 : 0;
    await c.click(button(c, 'Use my recordings'));
    assert.deepEqual(c.patches, [{ target_overrides: { pitch: { low: 200, high: 260 } } }]);
    assert.equal(c.window.document.activeElement.getAttribute('role'), 'status');
    assert.equal(decision(c), 'Your goal band or anchor changed during this take, so the next target is not moved');
    await (action === 'discardBtn' ? c.discard() : c.click(c.hooks.ui.saveBtn));
    await drain();
    assert.equal(c.patches.length, 1, 'no anchor write after the reset');
    if (refreshFails) await c.click(button(c, 'Retry'));
    assert.match(aside(c), /Anchor from your recordings \(180 Hz\)/);
    await c.start();
    assert.equal(c.hooks.state.take.target.anchor_hz, 180);
  });
}

test('a failed reset keeps the saved anchor and focuses its status', async t => {
  const c = await setup(t, { anchor: 185.3, source: 'saved', pitch: { anchor: 185.3 } });
  c.patchFails = 1;
  await c.click(button(c, 'Use my recordings'));
  assert.deepEqual(c.patches, [{ target_overrides: { pitch: null } }]);
  assert.match(aside(c), /Couldn't switch back to your recordings; your saved anchor stays\./);
  assert.match(aside(c), /Saved practice anchor \(185\.3 Hz\)/);
  assert.equal(c.window.document.activeElement.getAttribute('role'), 'status');
  assert.ok(button(c, 'Retry'));
});

test('a goal refresh during capture keeps the frozen target and saves no step', async t => {
  const c = await setup(t, { anchor: 120, source: 'saved', goal: [130, 140], pitch: { anchor: 120 } });
  await c.start();
  c.bodies.sessions.targets.pitch = { low: 110, high: 150 };
  await c.activate();
  sing(c, [320, 0, true], [80, 200, false]);
  assert.equal(c.hooks.state.take.target.anchor_hz, 120);
  assert.equal(c.hooks.ui.targetLine.value.textContent, '130–140 Hz');
  await c.stop('take-1');
  await reveal(c);
  assert.match(decision(c), /Your goal band or anchor changed during this take, so the next target is not moved/);
  await c.click(c.hooks.ui.saveBtn);
  assert.deepEqual(c.patches, []);
});

test('deleting the source recording during capture keeps the frozen target and saves no step', async t => {
  const c = await setup(t, { anchor: 120, source: 'history', goal: [130, 140] });
  await c.start();
  // Another tab deletes the recordings the anchor came from: the list after the take serves the default.
  c.library = library(180, 'default');
  sing(c, [320, 0, true], [80, 200, false]);
  assert.equal(c.hooks.state.take.target.anchor_hz, 120);
  assert.match(aside(c), /Anchor from your recordings \(120 Hz\)/);
  await c.stop('take-1');
  await reveal(c);
  assert.match(decision(c), /Your goal band or anchor changed during this take, so the next target is not moved/);
  await c.click(c.hooks.ui.saveBtn);
  await drain();
  assert.deepEqual(c.patches, []);
  assert.match(aside(c), /Default anchor \(180 Hz\)/);
});

// A 3 s take centred an octave and a fifth's worth of cents (−701.955) under 180 Hz: 120 Hz.
async function firstUseTake(c, id) {
  await c.start();
  sing(c, [150, -701.955, false]);
  await c.stop(id);
}

test('first use offers the measured anchor only once the take is rated or skipped', async t => {
  const c = await setup(t, { source: 'default', goal: [165, 255] });
  await firstUseTake(c, 'take-1');
  const recap = c.hooks.ui.main.querySelector('[data-block="summary"]');
  assert.doesNotMatch(recap.textContent, /starting target|120|default 180/);
  assert.equal(button(c, 'Use 120 Hz as my starting target'), undefined);
  const offer = c.hooks.ui.recapDecision.firstElementChild;
  assert.equal(offer.hidden, true);
  assert.equal(offer.childNodes.length, 0, 'the offer is empty until the reveal');
  await reveal(c);
  assert.match(decision(c), /Your pitch sat near 120 Hz in this take\./);
  assert.ok(button(c, 'Use 120 Hz as my starting target'));
  assert.ok(button(c, 'Keep the default 180 Hz'));
  assert.equal(c.hooks.ui.recapDecision.closest('[inert]'), null);
});

test('accepting the offer writes the starting target at once, whatever happens to the take', async t => {
  const c = await setup(t, { source: 'default', goal: [165, 255] });
  assert.match(aside(c), /Default anchor \(180 Hz\)/);
  await firstUseTake(c, 'take-1');
  await reveal(c);
  c.library = library(120, 'saved');
  await c.click(button(c, 'Use 120 Hz as my starting target'));
  await drain();
  assert.equal(c.patches.length, 1, 'written before any Save or Discard');
  assert.equal(c.patches[0].target_overrides.pitch.anchor, 120);
  assert.equal(JSON.parse(c.patches[0].target_overrides.pitch.step_context).initial_anchor_hz, 120);
  assert.match(decision(c), /Next take: target 120 Hz/);
  await c.discard();
  await drain();
  assert.equal(c.patches.length, 1);
  assert.match(aside(c), /Saved practice anchor \(120 Hz\)/);
});

test('after accepting, the take just recorded stays at 180 Hz and the next take steps from 120 Hz', async t => {
  const c = await setup(t, { source: 'default', goal: [165, 255] });
  await firstUseTake(c, 'take-1');
  await reveal(c);
  c.library = library(120, 'saved');
  await c.click(button(c, 'Use 120 Hz as my starting target'));
  await c.click(c.hooks.ui.saveBtn);
  await drain();
  assert.equal(c.patches.length, 1);
  assert.equal(c.creates[0].context.target.anchor_hz, 180);
  assert.equal(c.creates[0].median_offset.toFixed(3), '-701.955', 'the take is scored against 180 Hz');
  await c.start();
  assert.equal(c.hooks.state.take.target.anchor_hz, 120);
  sing(c, [150, 0, true]);
  await c.stop('take-2');
  await reveal(c);
  // 120 × 2^(50/1200) = 123.5163 Hz, shown and saved to one decimal.
  assert.match(decision(c), /Next take: target steps up to 123\.5 Hz when you save/);
  c.library = library(123.5, 'saved');
  await c.click(c.hooks.ui.saveBtn);
  await drain();
  assert.equal(c.patches.length, 2);
  assert.equal(c.patches[1].target_overrides.pitch.anchor, 123.5);
  assert.equal(JSON.parse(c.patches[1].target_overrides.pitch.step_context).initial_anchor_hz, 120);
});

for (const [source, anchor, label] of [['default', 180, 'Default anchor \\(180 Hz\\)'],
  ['history', 180, 'Anchor from your recordings \\(180 Hz\\)'], ['saved', 185.3, 'Saved practice anchor \\(185\\.3 Hz\\)']]) {
  test(`the anchor line names a ${source} anchor while idle, recording and in the recap`, async t => {
    const c = await setup(t, { anchor, source, pitch: source === 'saved' ? { anchor } : undefined });
    const line = new RegExp(label);
    assert.match(aside(c), line);
    await c.start();
    assert.match(aside(c), line);
    sing(c, [150, 0, true]);
    await c.stop('take-1');
    assert.match(aside(c), line);
    await reveal(c);
    assert.match(aside(c), line);
  });
}

test('a revisit loads the anchor that recordings saved or imported elsewhere moved', async t => {
  const c = await setup(t, { anchor: 180, source: 'default' });
  assert.match(aside(c), /Default anchor \(180 Hz\)/);
  c.library = library(172, 'history');
  await c.activate();
  assert.match(aside(c), /Anchor from your recordings \(172 Hz\)/);
  assert.equal(c.hooks.ui.exerciseSelect.value, 'chant');
});

test('declining the offer, or a take under 2 s, leaves the default anchor unstepped', async t => {
  const c = await setup(t, { source: 'default' });
  await c.start();
  sing(c, [150, -701.955, false]);
  await c.stop('take-1');
  await reveal(c);
  await c.click(button(c, 'Keep the default 180 Hz'));
  await c.click(c.hooks.ui.saveBtn);
  await c.start();
  sing(c, [99, -701.955, false]);
  await c.stop('take-2');
  await reveal(c);
  assert.doesNotMatch(decision(c), /starting target|steps/);
  await c.start();
  sing(c, [150, -100, false]);
  await c.stop('take-3');
  await reveal(c);
  assert.doesNotMatch(decision(c), /174\.9/);
  assert.deepEqual(c.patches, []);
});

test('before the rating, recaps that differ only in outcome offer the same actions and the same DOM', async t => {
  const c = await setup(t);
  const actions = () => [...c.hooks.ui.main.querySelectorAll('button')].filter(node => !node.hidden && node.style.display !== 'none'
    && !node.closest('[inert]')).map(node => node.textContent);
  // The recap's markup with each class list sorted.
  const recap = () => {
    const copy = c.hooks.ui.main.querySelector('[data-block="summary"]').cloneNode(true);
    for (const node of [copy, ...copy.querySelectorAll('[class]')]) node.setAttribute('class', [...node.classList].sort().join(' '));
    return copy.outerHTML;
  };
  // A centred take, 80% within tolerance, that steps the target; then a bimodal take with none within.
  await qualifyingTake(c, 'take-1');
  const stepping = { actions: actions(), dom: recap() };
  assert.ok(stepping.actions.includes("Keep today's target"));
  assert.doesNotMatch(stepping.dom, /\d%|cents|185\.3/);
  await reveal(c);
  const steppingShown = recap();
  await c.discard();
  await c.start();
  sing(c, [200, -300, false], [200, 300, false]);
  await c.stop('take-2');
  assert.deepEqual({ actions: actions(), dom: recap() }, stepping);
  await reveal(c);
  const holdingShown = recap();
  assert.notEqual(holdingShown, steppingShown);
  assert.match(steppingShown, /80% within ±95 cents of the target/);
  assert.match(holdingShown, /0% within ±95 cents of the target/);
});

test('the recap compares percent in target with comparable takes only', async t => {
  const c = await setup(t);
  await c.start();
  const ctx = structuredClone(c.hooks.state.take);
  const title = c.hooks.state.takeDefinition.title;
  const record = (id, percent, context) => ({ id, timestamp: '2026-10-20T10:00:00Z', exercise: title, exercise_id: 'chant',
    duration_seconds: 8, percent_in_target: percent, exercise_adherence: 100, context });
  const other = record('r2', 100, { ...ctx, target: { ...ctx.target, goal_fingerprint: 'other' } });
  c.hooks.state.practiceRecords = [record('r1', 60, ctx), other];
  sing(c, [320, 0, true], [80, 200, false]);
  await c.stop('take-1');
  await reveal(c);
  assert.equal(c.hooks.ui.recapDelta.firstChild.textContent, '20 points more time in your band than your recent 60 %');
  await c.discard();
  await c.start();
  c.hooks.state.practiceRecords = [other];
  sing(c, [320, 0, true], [80, 200, false]);
  await c.stop('take-2');
  await reveal(c);
  assert.equal(c.hooks.ui.recapDelta.firstChild.textContent, 'No earlier take with the same setup yet. This one starts the comparison.');
});

test('the first take after the anchor moved names the new target and the old one (#954)', async t => {
  const c = await setup(t, { anchor: 185.3, source: 'saved', pitch: { anchor: 185.3 } });
  await c.start();
  const ctx = structuredClone(c.hooks.state.take);
  const title = c.hooks.state.takeDefinition.title;
  assert.equal(ctx.target.anchor_hz, 185.3);
  c.hooks.state.practiceRecords = [{ id: 'r1', timestamp: '2026-10-20T10:00:00Z', exercise: title, exercise_id: 'chant',
    duration_seconds: 8, percent_in_target: 70, exercise_adherence: 100, context: { ...ctx, target: { ...ctx.target, anchor_hz: 180 } } }];
  sing(c, [320, 0, true], [80, 200, false]);
  await c.stop('take-1');
  await reveal(c);
  assert.equal(c.hooks.ui.recapDelta.firstChild.textContent, 'New target: 185.3 Hz (was 180.0 Hz). This is the first take at this target.');
});
