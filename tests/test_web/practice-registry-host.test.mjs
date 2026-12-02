import assert from 'node:assert/strict';
import test from 'node:test';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { drain, deferred, boot, plain, storedTake } from './practice-registry-fixture.mjs';

test('modules register before the surface is built, once per id', async (t) => {
  const c = await boot(t);
  c.hooks.registry.registerPracticeModule({ id: 'early' });
  assert.throws(
    () => c.hooks.registry.registerPracticeModule({ id: 'early' }),
    /already registered: early/
  );
  await c.activate();
  assert.throws(
    () => c.hooks.registry.registerPracticeModule({ id: 'late' }),
    /after the surface was built: late/
  );
});

test('the host handle lets a module reload the library and re-sync Start when its lock clears', async (t) => {
  const c = await boot(t);
  let host,
    locked = false;
  c.hooks.registry.registerPracticeModule({
    id: 'anchor',
    build(_slots, _state, h) {
      host = h;
    },
    transportLocked: () => locked,
    onLibraryLoaded() {
      if (locked) {
        locked = false;
        host.syncTransport();
      }
    },
  });
  await c.activate();
  assert.equal(typeof host.applyFeedbackMode, 'function');
  locked = true;
  host.syncTransport();
  assert.equal(c.hooks.ui.transportBtn.getAttribute('aria-disabled'), 'true');
  await host.reloadExercises(true);
  assert.equal(locked, false);
  assert.notEqual(c.hooks.ui.transportBtn.getAttribute('aria-disabled'), 'true');
  await c.click(c.hooks.ui.transportBtn);
  assert.equal(c.clients.length, 1);
});

test('onLibraryLoaded sees the session machine the load built, on full and item reloads', async (t) => {
  const c = await boot(t);
  const machines = [];
  c.hooks.registry.registerPracticeModule({
    id: 'guided-start',
    onLibraryLoaded(_library, state) {
      machines.push(state.sessionMachine);
    },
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

test('a deferred reload resolves once it runs after the take', async (t) => {
  const c = await boot(t);
  await c.activate();
  await c.start();
  const requests = [];
  c.M.application.getExercises = () => {
    const request = deferred();
    requests.push(request);
    return request.promise;
  };
  let settled = 0;
  const reloads = [c.hooks.reloadExercisesAfterTake(true), c.hooks.reloadExercisesAfterTake(true)];
  reloads.forEach((reload) =>
    reload.then(() => {
      settled++;
    })
  );
  await drain();
  assert.deepEqual([requests.length, settled], [0, 0]);
  await c.stop('deferred-take');
  assert.deepEqual([requests.length, settled], [1, 0]);
  requests[0].resolve(c.bodies.exercises);
  await Promise.all(reloads);
  assert.equal(settled, 2);
});

test('onGaugeBuilt receives the live gauge, its domain and formatter', async (t) => {
  const c = await boot(t);
  const gauges = [];
  c.hooks.registry.registerPracticeModule({
    id: 'axis',
    onGaugeBuilt(gauge, def) {
      gauges.push([gauge, def]);
    },
  });
  await c.activate();
  const [gauge, def] = gauges.find(([, def]) => def.key === 'f0');
  assert.equal(gauge.root.contains(gauge.view.root), true);
  c.hooks.state.target = { low: 240, high: 280 };
  gauge.updateBand();
  // 240-280 is 40 wide: 200-320; its 1 semitone near boundary, 226.5-296.7, lies inside.
  assert.deepEqual(plain(gauge.view.domain()), { min: 200, max: 320 });
  assert.equal(gauge.format.unit(), def.unit);
  assert.equal(gauge.format.numeral(null), '—');
  assert.equal(gauge.format.numeral(190), '190');
});

for (const newerMessage of [false, true]) {
  test(
    newerMessage
      ? 'a Practice gauge recovery preserves a newer transport message'
      : 'a failed Practice redraw clears the outline and its warning clears on recovery',
    async (t) => {
      const c = await boot(t);
      const navigate = async (route) => {
        const changed = new Promise((resolve) =>
          c.window.addEventListener('hashchange', resolve, { once: true })
        );
        c.window.location.hash = route;
        await changed;
        await drain();
      };
      let profile = deferred();
      c.M.application.getConfig = () => profile.promise;
      let failRedraw = false;
      c.hooks.registry.registerPracticeModule({
        id: 'gauge-redraw',
        onGaugeBuilt(gauge) {
          const updateBand = gauge.updateBand;
          gauge.updateBand = () => {
            if (failRedraw) throw new Error('gauge redraw failed');
            updateBand();
          };
        },
      });
      await navigate('practice');
      const outline = c.window.document.querySelector(
        '[aria-label="Loading your practice targets"]'
      );
      assert.equal(outline.style.display, 'flex');

      failRedraw = true;
      profile.resolve(c.bodies.config);
      await drain();

      assert.equal(outline.style.display, 'none');
      assert.equal(c.hooks.ui.main.style.display, '');
      assert.equal(c.hooks.ui.transport.root.style.display, '');
      assert.equal(c.hooks.ui.status.textContent, "Couldn't update your practice gauges.");

      await navigate('recordings');
      failRedraw = false;
      profile = deferred();
      if (newerMessage)
        c.M.application.getTargets = async () => {
          throw new Error('target fetch failed');
        };
      await navigate('practice');
      assert.equal(outline.style.display, 'flex');
      profile.resolve(c.bodies.config);
      await drain();

      assert.equal(outline.style.display, 'none');
      assert.equal(
        c.hooks.ui.status.textContent,
        newerMessage
          ? "Couldn't refresh your band. This take is scored against the last one loaded."
          : ''
      );
    }
  );
}

test('a module hook that throws stops that module and the recap still opens', async (t) => {
  const c = await boot(t);
  c.expectModuleError('broken');
  const note = c.window.document.createElement('p');
  const calls = [];
  c.hooks.registry.registerPracticeModule({
    id: 'broken',
    feature: 'Phrase lines',
    recapNodes() {
      calls.push('recap');
      return {};
    },
    onPacket() {
      throw new Error('packet bug');
    },
  });
  c.hooks.registry.registerPracticeModule({
    id: 'sound',
    feature: 'Snapshot',
    recapNodes: () => ({ headline: [note] }),
  });
  await c.activate();
  await c.start();
  for (let i = 0; i < 2; i++)
    c.clients.at(-1).cb.onPacket({
      frame: { voiced: true, f0_hz: 190, duration_s: 0.02, rms_dbfs: -20 },
      exercise: null,
    });
  await drain();
  await c.stop('held-broken');
  assert.notEqual(c.hooks.ui.recapPanel.style.display, 'none');
  assert.equal(note.isConnected, true);
  assert.deepEqual(calls, []);
  assert.notEqual(c.hooks.ui.saveBtn.getAttribute('aria-disabled'), 'true');
  assert.equal(c.errors.length, 1);
  assert.match(
    c.errors[0],
    /^Practice module broken stopped: its onPacket hook threw\. Error: packet bug/
  );
});

test('a module whose onTakeStart throws gets no later hook, saves null fields and names its stopped feature', async (t) => {
  const c = await boot(t);
  c.expectModuleError('phrase-lines');
  const after = [];
  let thrown = false,
    soundPackets = 0;
  const seen = (name) => () => {
    if (thrown) after.push(name);
  };
  c.hooks.registry.registerPracticeModule({
    id: 'phrase-lines',
    feature: 'Phrase lines',
    onActivate: seen('activate'),
    onExerciseChange: seen('exercise'),
    onReset: seen('reset'),
    onTransportSync: seen('sync'),
    transportLocked() {
      seen('locked')();
      return false;
    },
    onTakeStart() {
      thrown = true;
      throw new Error('take start bug');
    },
    onPacket: seen('packet'),
    onRenderLive: seen('live'),
    onTakeEnd: seen('end'),
    recapNodes() {
      seen('recap')();
      return {};
    },
    savePayload() {
      seen('payload')();
      return { phrase_text: 'half a line', scored_seconds: 0.5 };
    },
    onSaved: seen('saved'),
    onDiscard: seen('discard'),
  });
  c.hooks.registry.registerPracticeModule({
    id: 'counter',
    feature: 'Packet counter',
    onPacket() {
      soundPackets++;
    },
    savePayload: () => ({ error_unit: 'cents' }),
  });
  await c.activate();
  await c.pick('phrase-read');
  await c.start();
  const frozen = plain(c.clients.at(-1).storedAtStart.context);
  for (let i = 0; i < 3; i++)
    c.clients.at(-1).cb.onPacket({
      frame: { voiced: true, f0_hz: 190, duration_s: 0.02, rms_dbfs: -20 },
      exercise: {
        exercise_id: 'phrase-read',
        metric: 'pitch_hz',
        timestamp_s: i * 0.02,
        observed_value: 190,
        target_value: 190,
        within_target: true,
      },
    });
  await drain();
  await c.stop('held-stopped');
  const held = await storedTake(c.window, frozen.record_id);
  await c.click(c.hooks.ui.saveBtn);
  await c.activate();
  await c.start();
  await c.stop('held-second');
  await c.discard();

  assert.deepEqual(after, []);
  // The three sent to the first take, and the two voiced frames c.stop gives the silent second take.
  assert.equal(soundPackets, 5);
  assert.equal(c.creates.length, 1);
  // Both record stores save a field the body leaves out as null.
  assert.equal('phrase_text' in c.creates[0], false);
  assert.equal(c.creates[0].scored_seconds, null);
  assert.equal(c.creates[0].error_unit, 'cents');
  assert.equal(c.creates[0].record_id, frozen.record_id);
  assert.equal('phrase_text' in held.practice, false);
  for (const field of [
    'record_id',
    'started_at',
    'exercise',
    'score_method',
    'target',
    'supplied',
  ]) {
    assert.deepEqual(held.context[field], frozen[field], field);
    assert.deepEqual(c.creates[0].context[field], frozen[field], field);
  }
  const lines = [...c.hooks.ui.main.querySelectorAll('[role="alert"]')]
    .map((node) => node.textContent)
    .filter(Boolean);
  assert.deepEqual(lines, ['Phrase lines stopped working. Your take still saves without it.']);
  assert.equal(c.errors.length, 1);
  assert.match(
    c.errors[0],
    /^Practice module phrase-lines stopped: its onTakeStart hook threw\. Error: take start bug/
  );
});

test('a class-based module keeps its private state across hooks', async (t) => {
  const c = await boot(t);
  const seen = [];
  c.hooks.registry.registerPracticeModule(
    new (class {
      id = 'class-counter';
      feature = 'Packet counter';
      #packets = 0;
      onPacket() {
        this.#packets++;
      }
      onTakeEnd() {
        seen.push(this.#packets);
      }
    })()
  );
  await c.activate();
  await c.start();
  for (let i = 0; i < 2; i++)
    c.clients.at(-1).cb.onPacket({
      frame: { voiced: true, f0_hz: 190, duration_s: 0.02, rms_dbfs: -20 },
      exercise: null,
    });
  await drain();
  await c.stop('held-class');

  assert.deepEqual(seen, [2]);
  assert.deepEqual(c.errors, []);
});

test('a module whose async onTakeStart rejects gets no later hook and leaves its field out of the save body', async (t) => {
  const c = await boot(t);
  c.expectModuleError('phrase-lines');
  const after = [];
  c.hooks.registry.registerPracticeModule({
    id: 'phrase-lines',
    feature: 'Phrase lines',
    async onTakeStart() {
      await null;
      throw new Error('async take start bug');
    },
    onPacket() {
      after.push('packet');
    },
    onTakeEnd() {
      after.push('end');
    },
    savePayload() {
      after.push('payload');
      return { phrase_text: 'half a line' };
    },
  });
  await c.activate();
  await c.start();
  for (let i = 0; i < 2; i++)
    c.clients.at(-1).cb.onPacket({
      frame: { voiced: true, f0_hz: 190, duration_s: 0.02, rms_dbfs: -20 },
      exercise: null,
    });
  await drain();
  await c.stop('held-async');
  await c.click(c.hooks.ui.saveBtn);

  assert.deepEqual(after, []);
  assert.equal(c.creates.length, 1);
  assert.equal('phrase_text' in c.creates[0], false);
  const lines = [...c.hooks.ui.main.querySelectorAll('[role="alert"]')]
    .map((node) => node.textContent)
    .filter(Boolean);
  assert.deepEqual(lines, ['Phrase lines stopped working. Your take still saves without it.']);
  assert.equal(c.errors.length, 1);
  assert.match(
    c.errors[0],
    /^Practice module phrase-lines stopped: its onTakeStart hook threw\. Error: async take start bug/
  );
});

test('two async onPacket rejections in flight stop the module once', async (t) => {
  const c = await boot(t);
  c.expectModuleError('phrase-lines');
  c.hooks.registry.registerPracticeModule({
    id: 'phrase-lines',
    feature: 'Phrase lines',
    async onPacket() {
      await null;
      throw new Error('async packet bug');
    },
  });
  await c.activate();
  await c.start();
  for (let i = 0; i < 2; i++)
    c.clients.at(-1).cb.onPacket({
      frame: { voiced: true, f0_hz: 190, duration_s: 0.02, rms_dbfs: -20 },
      exercise: null,
    });
  await drain();

  const lines = [...c.hooks.ui.main.querySelectorAll('[role="alert"]')]
    .map((node) => node.textContent)
    .filter(Boolean);
  assert.deepEqual(lines, ['Phrase lines stopped working. Your take still saves without it.']);
  assert.equal(c.errors.length, 1);
  assert.match(
    c.errors[0],
    /^Practice module phrase-lines stopped: its onPacket hook threw\. Error: async packet bug/
  );
});

test('a module whose hook getter throws stops like a hook that throws', async (t) => {
  const c = await boot(t);
  c.expectModuleError('getter');
  c.hooks.registry.registerPracticeModule({
    id: 'getter',
    feature: 'Getter',
    get onTakeEnd() {
      throw new Error('getter bug');
    },
  });
  await c.activate();
  await c.start();
  await c.stop('held-getter');

  assert.notEqual(c.hooks.ui.recapPanel.style.display, 'none');
  assert.match(
    c.errors[0],
    /^Practice module getter stopped: its onTakeEnd hook threw\. Error: getter bug/
  );
});

test('the first module to name a save field keeps it and the collision is logged', async (t) => {
  const c = await boot(t);
  c.expectModuleError('b');
  c.hooks.registry.registerPracticeModule({
    id: 'a',
    savePayload: () => ({ phrase_text: 'from a' }),
  });
  c.hooks.registry.registerPracticeModule({
    id: 'b',
    savePayload: () => ({ phrase_text: 'from b' }),
  });
  await c.activate();
  await c.start();
  await c.stop('held-collision');
  await c.click(c.hooks.ui.saveBtn);
  assert.equal(c.creates.length, 1);
  assert.equal(c.creates[0].phrase_text, 'from a');
  assert.deepEqual(c.errors, [
    'Practice module b save field phrase_text collides with an earlier module; keeping the first.',
  ]);
});

// Runs practice-module-error-probe.mjs in a child test runner.
function runProbe(...args) {
  // NODE_TEST_CONTEXT would make the child report to this runner instead of exiting with its own status.
  const { NODE_TEST_CONTEXT: _, ...env } = process.env;
  return spawnSync(
    fileURLToPath(new URL('../../node_modules/.bin/tsx', import.meta.url)),
    [
      '--test',
      ...args,
      fileURLToPath(new URL('./practice-module-error-probe.mjs', import.meta.url)),
    ],
    { encoding: 'utf8', env }
  );
}

test('the harness fails a module error nobody expected and an expected error that never came', () => {
  const run = runProbe();
  assert.equal(run.status, 1);
  assert.match(
    run.stdout,
    /^Unexpected Practice module error after the check: a module throws in onRecordsLoaded after the test body ends: Practice module probe stopped: its onRecordsLoaded hook threw\./m
  );
  assert.match(
    run.stdout,
    /^Unexpected Practice module error after the check: a module throws in onRecordsLoaded as the process exits: Practice module probe stopped: its onRecordsLoaded hook threw\./m
  );
  assert.match(
    run.stdout,
    /✖ a module throws in onRecordsLoaded during the test body[^]*unexpected Practice module errors/
  );
  assert.match(
    run.stdout,
    /^Expected Practice module errors that were not logged: a test expects an error from a module that never stops: ghost$/m
  );
  assert.match(run.stdout, /✔ a test expects an error that a later teardown hook logs/);
});

test('a module error logged as the process exits fails the run', () => {
  // The child reports the test as passed; its exit status and its late-error line carry the failure.
  const run = runProbe('--test-name-pattern', 'as the process exits');
  assert.equal(run.status, 1);
  assert.match(
    run.stdout,
    /^Unexpected Practice module error after the check: a module throws in onRecordsLoaded as the process exits: Practice module probe stopped: its onRecordsLoaded hook threw\./m
  );
});
