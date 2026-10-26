// The adaptive pitch target on the Practice surface: the next take's target is saved only with the
// take, refreshed before Start unlocks, reset to the recordings' anchor, and offered on first use.
import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { boot, drain, plain } from './practice-registry-fixture.mjs';

const catalog = JSON.parse(readFileSync(new URL('../../web/app/application/catalog.json', import.meta.url)));

// The catalog's library with the held-note targets at `anchor` from `source`.
function library(anchor, source) {
  const lib = structuredClone(catalog.exercises.feminine_reference);
  Object.assign(lib.profile, { pitch_anchor_hz: anchor, pitch_anchor_source: source, history_count: source === 'history' ? 3 : 0 });
  for (const item of lib.items) {
    if (item.kind === 'chant' || item.kind === 'constant_pitch') item.targets = item.targets.map(point => ({ ...point, value: anchor }));
  }
  return lib;
}

async function setup(t, { anchor = 180, source = 'history', goal = [200, 260], pitch = undefined } = {}) {
  const c = await boot(t);
  c.bodies.sessions.targets.pitch = goal && { low: goal[0], high: goal[1] };
  let prefs = { ...c.bodies.preferences, target_overrides: pitch ? { pitch } : {} };
  c.bodies.preferences = prefs;
  c.patches = [];
  c.patchFails = 0;
  c.library = library(anchor, source);
  c.exerciseFails = 0;
  c.M.application.getPreferences = async () => structuredClone(prefs);
  c.M.application.patchPreferences = async body => {
    c.patches.push(plain(body));
    if (c.patchFails) { c.patchFails--; throw new Error('preferences unavailable'); }
    const overrides = { ...prefs.target_overrides };
    for (const [key, value] of Object.entries(body.target_overrides ?? {})) {
      if (value === null) delete overrides[key]; else overrides[key] = value;
    }
    prefs = { ...prefs, target_overrides: overrides };
    return structuredClone(prefs);
  };
  c.M.application.getExercises = async () => {
    if (c.exerciseFails) { c.exerciseFails--; throw new c.M.ApplicationError('HTTP_503', 'Service unavailable', 503); }
    return structuredClone(c.library);
  };
  await c.M.prefs.reload();
  await c.activate();
  await c.pick('chant');
  return c;
}

// `runs` of [count, cents, within]; a leading frame the voicing gate drops, then 0.02 s frames.
function sing(c, ...runs) {
  const target = c.hooks.state.take.target.anchor_hz;
  const frames = [[1, runs[0][1], runs[0][2]], ...runs].flatMap(([count, cents, within]) => Array(count).fill([cents, within]));
  frames.forEach(([cents, within], i) => {
    const observed = target * 2 ** (cents / 1200), t = i * 0.02;
    c.clients.at(-1).cb.onPacket({
      frame: { voiced: true, f0_hz: observed, duration_s: 0.02, rms_dbfs: -20, timestamp_s: t },
      exercise: { exercise_id: 'chant', metric: 'pitch_hz', observed_value: observed, target_value: target, error: cents,
        error_unit: 'cents', within_target: within, score: within ? 1 : 0, reasons: [], timestamp_s: t },
    });
  });
}

const numbers = c => c.hooks.ui.recapNumbers.textContent;
const aside = c => c.hooks.ui.main.querySelector('aside').textContent;
const reveal = async c => { await c.click(c.hooks.ui.skipRatingBtn); await drain(); };
const button = (c, text) => [...c.hooks.ui.main.querySelectorAll('button')].find(node => node.textContent === text && !node.hidden);

async function qualifyingTake(c, id) {
  await c.start();
  sing(c, [320, 0, true], [80, 200, false]);
  await c.stop(id);
}

test('a qualifying take proposes the next target and saves it only with the take', async t => {
  const c = await setup(t);
  assert.match(aside(c), /Goal band200–260 Hz/);
  assert.match(aside(c), /This exercise's target180 Hz ±95 cents · about 170–190 Hz/);
  assert.match(aside(c), /Anchor from your recordings \(180 Hz\)/);
  await qualifyingTake(c, 'take-1');
  assert.equal(numbers(c).includes('185.3'), false, 'nothing about the outcome before the rating');
  await reveal(c);
  assert.match(numbers(c), /80% within ±95 cents of the target/);
  assert.match(numbers(c), /Next take: target steps up to 185\.3 Hz when you save/);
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
  await c.click(c.hooks.ui.discardBtn);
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

for (const decision of ['discardBtn', 'saveBtn']) {
  test(`resetting the anchor during the recap keeps the band and cancels the step (${decision})`, async t => {
    const pitch = { low: 200, high: 260, anchor: 185.3, step_context: null };
    const c = await setup(t, { anchor: 185.3, source: 'saved', pitch });
    await qualifyingTake(c, 'take-1');
    await reveal(c);
    assert.match(numbers(c), /target steps up to 190\.7 Hz/);
    c.library = library(180, 'history');
    c.exerciseFails = 1;
    await c.click(button(c, 'Use my recordings'));
    assert.deepEqual(c.patches, [{ target_overrides: { pitch: { low: 200, high: 260 } } }]);
    assert.equal(c.window.document.activeElement.getAttribute('role'), 'status');
    await c.click(c.hooks.ui[decision]);
    await drain();
    assert.equal(c.patches.length, 1, 'no anchor write after the reset');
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
  assert.match(aside(c), /Goal band130–140 Hz/);
  await c.stop('take-1');
  await reveal(c);
  assert.match(numbers(c), /Your goal band or anchor changed during this take, so the next target is not moved/);
  await c.click(c.hooks.ui.saveBtn);
  assert.deepEqual(c.patches, []);
});

test('first use offers the measured anchor; accepting saves it once and the next take steps from it', async t => {
  const c = await setup(t, { source: 'default', goal: [165, 255] });
  assert.match(aside(c), /Default anchor \(180 Hz\)/);
  await c.start();
  sing(c, [150, -701.955, false]);
  await c.stop('take-1');
  await reveal(c);
  assert.match(numbers(c), /Your voice centred near 120 Hz\. Practise from there\?/);
  c.library = library(120, 'saved');
  await c.click(button(c, 'Use 120 Hz'));
  await c.click(c.hooks.ui.saveBtn);
  await drain();
  assert.equal(c.patches.length, 1);
  assert.equal(c.patches[0].target_overrides.pitch.anchor, 120);
  assert.equal(c.creates[0].context.target.anchor_hz, 180);
  await c.start();
  assert.equal(c.hooks.state.take.target.anchor_hz, 120);
  sing(c, [150, 0, true]);
  await c.stop('take-2');
  await reveal(c);
  assert.match(numbers(c), /Next take: target steps up to 123\.5 Hz when you save/);
});

test('declining the offer, or a take under 2 s, leaves the default anchor unstepped', async t => {
  const c = await setup(t, { source: 'default' });
  await c.start();
  sing(c, [150, -701.955, false]);
  await c.stop('take-1');
  await reveal(c);
  await c.click(button(c, 'Keep 180 Hz'));
  await c.click(c.hooks.ui.saveBtn);
  await c.start();
  sing(c, [99, -701.955, false]);
  await c.stop('take-2');
  await reveal(c);
  assert.doesNotMatch(numbers(c), /centred near|steps/);
  await c.start();
  sing(c, [150, -100, false]);
  await c.stop('take-3');
  await reveal(c);
  assert.doesNotMatch(numbers(c), /174\.9/);
  assert.deepEqual(c.patches, []);
});

test('before the rating, recaps that differ only in outcome offer the same actions and the same DOM', async t => {
  const c = await setup(t);
  const actions = () => [...c.hooks.ui.main.querySelectorAll('button')].filter(node => !node.hidden && node.style.display !== 'none'
    && !node.closest('[inert]')).map(node => node.textContent);
  // The recap's markup with each class list sorted: veiling toggles `blurred`, which moves it in the list.
  const recap = () => {
    const copy = c.hooks.ui.main.querySelector('[data-block="summary"]').cloneNode(true);
    for (const node of [copy, ...copy.querySelectorAll('[class]')]) node.className = [...node.classList].sort().join(' ');
    return copy.outerHTML;
  };
  // A centred take, 80% within tolerance, that steps the target; then a bimodal take with none within.
  await qualifyingTake(c, 'take-1');
  const stepping = { actions: actions(), dom: recap() };
  assert.doesNotMatch(stepping.dom, /\d%|cents|185\.3/);
  await reveal(c);
  const steppingShown = recap();
  await c.click(c.hooks.ui.discardBtn);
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
  assert.equal(c.hooks.ui.recapDelta.textContent, 'Up 20 points from your recent 60% average.');
  await c.click(c.hooks.ui.discardBtn);
  await c.start();
  c.hooks.state.practiceRecords = [other];
  sing(c, [320, 0, true], [80, 200, false]);
  await c.stop('take-2');
  await reveal(c);
  assert.equal(c.hooks.ui.recapDelta.textContent, 'No earlier take with the same setup yet — this one starts the comparison.');
});
