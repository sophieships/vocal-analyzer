import assert from 'node:assert/strict';
import test from 'node:test';
import { drain, deferred, boot, plain } from './practice-registry-fixture.mjs';

test('modules register before the surface is built, once per id', async t => {
  const c = await boot(t);
  c.hooks.registry.registerPracticeModule({ id: 'early' });
  assert.throws(() => c.hooks.registry.registerPracticeModule({ id: 'early' }), /already registered: early/);
  await c.activate();
  assert.throws(() => c.hooks.registry.registerPracticeModule({ id: 'late' }), /after the surface was built: late/);
});

test('the host handle lets a module reload the library and re-sync Start when its lock clears', async t => {
  const c = await boot(t);
  let host, locked = false;
  c.hooks.registry.registerPracticeModule({
    id: 'anchor',
    build(_slots, _state, h) { host = h; },
    transportLocked: () => locked,
    onLibraryLoaded() { if (locked) { locked = false; host.syncTransport(); } },
  });
  await c.activate();
  assert.equal(typeof host.applyFeedbackMode, 'function');
  locked = true;
  host.syncTransport();
  assert.equal(c.hooks.ui.transportBtn.disabled, true);
  await host.reloadExercises(true);
  assert.equal(locked, false);
  assert.equal(c.hooks.ui.transportBtn.disabled, false);
  await c.click(c.hooks.ui.transportBtn);
  assert.equal(c.clients.length, 1);
});

test('onLibraryLoaded sees the session machine the load built, on full and item reloads', async t => {
  const c = await boot(t);
  const machines = [];
  c.hooks.registry.registerPracticeModule({
    id: 'guided-start',
    onLibraryLoaded(_library, state) { machines.push(state.sessionMachine); },
  });
  await c.activate();
  assert.equal(machines.length, 1);
  assert.equal(machines[0], c.hooks.state.sessionMachine);
  await c.hooks.loadExercises(true);
  assert.equal(machines.length, 2);
  assert.notEqual(machines[1], machines[0]);
  assert.equal(machines[1], c.hooks.state.sessionMachine);
  await c.hooks.reloadExercisesAfterTake(true);
  assert.equal(machines.length, 3);
  assert.equal(machines[2], machines[1]);
});

test('a deferred reload resolves once it runs after the take', async t => {
  const c = await boot(t);
  await c.activate();
  await c.start();
  const requests = [];
  c.M.application.getExercises = () => { const request = deferred(); requests.push(request); return request.promise; };
  let settled = 0;
  const reloads = [c.hooks.reloadExercisesAfterTake(true), c.hooks.reloadExercisesAfterTake(true)];
  reloads.forEach(reload => reload.then(() => { settled++; }));
  await drain();
  assert.deepEqual([requests.length, settled], [0, 0]);
  await c.stop('deferred-take');
  assert.deepEqual([requests.length, settled], [1, 0]);
  requests[0].resolve(c.bodies.exercises);
  await Promise.all(reloads);
  assert.equal(settled, 2);
});

test('onGaugeBuilt receives the ring, its angle mapping, geometry and formatter', async t => {
  const c = await boot(t);
  const gauges = [];
  c.hooks.registry.registerPracticeModule({ id: 'arc', onGaugeBuilt(gauge, def) { gauges.push([gauge, def]); } });
  await c.activate();
  const [gauge, def] = gauges.find(([, def]) => def.key === 'f0');
  assert.equal(gauge.svg.tagName.toLowerCase(), 'svg');
  assert.equal(gauge.band.ownerSVGElement, gauge.svg);
  assert.deepEqual(plain(gauge.geometry), { cx: 150, cy: 150, r: 120, a0: 135, a1: 405 });
  c.hooks.state.target = { low: 240, high: 280 };
  const [low, mid, high] = [240, 260, 280].map(hz => gauge.ang(hz));
  assert.ok(135 <= low && low < mid && mid < high && high <= 405, `arc angles ${[low, mid, high]}`);
  assert.equal(gauge.format.unit(), def.unit);
  assert.equal(gauge.format.numeral(null), '—');
  assert.equal(gauge.format.numeral(190), '190');
});
