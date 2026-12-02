import assert from 'node:assert/strict';
import test from 'node:test';
import { accumulateExerciseScore } from '../../web/app/practice-logic.ts';
import { drain, deferred, boot, chooseStage, storedTake } from './practice-registry-fixture.mjs';

test('practice modules receive the lifecycle, mount recap nodes, extend saves and lock Start', async (t) => {
  const c = await boot(t);
  const { hooks, window } = c;
  t.mock.method(window.crypto, 'randomUUID', () => '9e0b1a2c-0000-4000-8000-000000000001');
  const events = [],
    packets = [];
  let slots,
    take,
    locked = false,
    packetCount = 0,
    scoredSeconds = 0,
    startedTakes = 0;
  const marker = window.document.createElementNS('http://www.w3.org/2000/svg', 'circle');
  const libraryNote = window.document.createElement('p');
  const savedLink = window.document.createElement('a');
  const seen = (name) => events.push(name);
  const assertTake = (ctx) => {
    assert.equal(ctx, take);
    assert.equal(ctx.exercise.id, 'phrase-read');
    assert.equal(ctx.context_version, 'take-context-v1');
    assert.equal(ctx.target.goal_low_hz, startedTakes > 1 ? 240 : 165);
    assert.equal(ctx.target.goal_high_hz, startedTakes > 1 ? 280 : 255);
  };
  hooks.registry.registerPracticeModule({ id: 'optional-only' });
  hooks.registry.registerPracticeModule({
    id: 'probe',
    build(mounts) {
      slots = mounts;
      for (const name of [
        'sessionPanel',
        'transportRow',
        'gaugeZone',
        'recapHeadline',
        'recapNumbers',
        'recapAfterNumbers',
        'asideFooter',
        'main',
      ]) {
        const node = window.document.createElement('span');
        node.textContent = name;
        mounts[name].append(node);
        // The number slots join the page only when the rating or Skip reveals the take's numbers.
        assert.equal(node.isConnected, !['recapNumbers', 'recapAfterNumbers'].includes(name));
      }
      mounts.gaugeZone.append(marker);
      mounts.asideFooter.append(libraryNote, savedLink);
      seen('build');
    },
    onActivate(prefs) {
      assert.equal(prefs.display.resonance_unit, 'dispersion_hz');
      seen('activate');
    },
    onLayout(mode, mounts) {
      assert.equal(mounts.main.isConnected, true);
      seen(mode);
    },
    onLibraryLoaded(library) {
      const seconds = library.items
        .filter((ex) => ex.metric === 'pitch_hz')
        .reduce((sum, ex) => sum + ex.duration_s, 0);
      libraryNote.textContent = `${seconds} seconds of pitch practice`;
      seen('library');
    },
    onRecordsLoaded(records, state) {
      assert.equal(state.practiceRecordsFailed, false);
      seen('records');
    },
    onExerciseChange(def) {
      seen(`exercise:${def?.id || 'free'}`);
    },
    onContourSetup(def, range, geometry, state) {
      if (def?.id === 'phrase-read') {
        assert.equal(state.contour.active, true);
        assert.equal(range.min < 162 && range.max > 218, true);
        const middle = (def.targets[0].value + def.targets.at(-1).value) / 2;
        marker.setAttribute('cx', (geometry.width / 2).toFixed(1));
        marker.setAttribute(
          'cy',
          ((geometry.height * (range.max - middle)) / (range.max - range.min)).toFixed(1)
        );
      }
      seen(`contour:${def?.id || 'free'}`);
    },
    onGaugeBuilt(gauge, def) {
      assert.equal(gauge.hz.textContent, '');
      seen(`gauge:${def.key}`);
    },
    transportLocked() {
      seen('locked');
      return locked;
    },
    onTakeStart(ctx) {
      startedTakes++;
      take = ctx;
      assertTake(ctx);
      seen('start');
    },
    onPacket(score, gated, frameS, ctx, _state, frame, segmentIndex) {
      assertTake(ctx);
      assert.equal(frame.f0_hz, 190);
      assert.equal(segmentIndex, null);
      packetCount++;
      packets.push([score?.within_target, gated, frameS]);
      if (accumulateExerciseScore({ scored: 0, within: 0 }, score, gated)) scoredSeconds += frameS;
      seen('packet');
    },
    onRenderLive(state) {
      assert.equal(state.audioS > 0, true);
      seen('live');
    },
    onTakeEnd(ctx) {
      assertTake(ctx);
      seen('end');
    },
    recapNodes(summary, ctx) {
      assertTake(ctx);
      assert.equal(summary.summary.medianPitch, 190);
      seen('recap');
      return Object.fromEntries(
        ['headline', 'numbers', 'afterNumbers'].map((name) => {
          const node = window.document.createElement('p');
          node.textContent = `probe ${name}: ${packetCount} packets`;
          return [name, [node]];
        })
      );
    },
    savePayload(ctx, summary) {
      assertTake(ctx);
      assert.equal(summary.exerciseAdherence, 100);
      seen('payload');
      return {
        phrase_text: `${packetCount} packets`,
        scored_seconds: scoredSeconds,
        record_id: '9e0b1a2c-0000-4000-8000-0000000000ff',
        exercise_id: 'module-exercise',
        duration_seconds: 999,
      };
    },
    onSaved(record) {
      savedLink.textContent = `Saved ${packetCount} packets over ${record.duration_seconds} seconds`;
      savedLink.setAttribute('href', `#session/${record.session_id}`);
      seen('saved');
    },
    onDiscard(ctx) {
      assertTake(ctx);
      seen('discard');
    },
    onReset() {
      packetCount = 0;
      scoredSeconds = 0;
      seen('reset');
    },
    onTransportSync(state) {
      assert.equal(
        hooks.ui.transportBtn.textContent,
        ['running', 'stopping'].includes(hooks.take().kind) ? 'Stop' : 'Start'
      );
      seen('sync');
    },
  });
  await c.activate();
  assert.deepEqual(events, [
    'build',
    'desktop',
    'gauge:f0',
    'activate',
    'exercise:free',
    'contour:free',
    'library',
    'records',
  ]);
  // The pitch items: warmup 8 s, Pitch glide 8 s, phrase 9 s and carryover 8 s.
  assert.equal(libraryNote.textContent, '33 seconds of pitch practice');
  events.length = 0;
  await c.pick('phrase-read');
  assert.deepEqual(events, ['exercise:phrase-read', 'contour:phrase-read']);
  assert.equal(marker.getAttribute('cx'), '280.0');
  assert.equal(marker.getAttribute('cy'), '28.8');
  c.phone.matches = true;
  c.phone.dispatchEvent(new window.Event('change'));
  assert.equal(events.at(-1), 'phone');
  locked = true;
  hooks.syncTransport();
  assert.equal(hooks.ui.transportBtn.getAttribute('aria-disabled'), 'true');
  await c.click(hooks.ui.transportBtn);
  assert.equal(c.clients.length, 0);
  locked = false;
  hooks.syncTransport();
  assert.notEqual(hooks.ui.transportBtn.getAttribute('aria-disabled'), 'true');

  async function fullTake(id) {
    events.length = 0;
    packets.length = 0;
    await c.start();
    assert.deepEqual(events, [
      'locked',
      'locked',
      'sync',
      'reset',
      'contour:phrase-read',
      'start',
      'sync',
      'sync',
    ]);
    hooks.state.target = { low: 240, high: 280 };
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
    assert.deepEqual(packets, [
      [true, false, 0.02],
      [true, true, 0.02],
      [true, true, 0.02],
    ]);
    await c.stop(id);
    assert.deepEqual(events, [
      'locked',
      'locked',
      'sync',
      'reset',
      'contour:phrase-read',
      'start',
      'sync',
      'sync',
      'packet',
      'packet',
      'packet',
      'live',
      'sync',
      'sync',
      'end',
      'payload',
      'sync',
      'recap',
      'sync',
    ]);
    const durable = await storedTake(window, hooks.state.take.record_id);
    assert.equal(durable.practice.phrase_text, '3 packets');
    assert.equal(durable.practice.scored_seconds, 0.04);
    assert.equal(slots.recapHeadline.textContent, 'probe headline: 3 packets');
    assert.equal(slots.recapNumbers.textContent, 'probe numbers: 3 packets');
    assert.equal(slots.recapAfterNumbers.textContent, 'probe afterNumbers: 3 packets');
    // Both number slots wait outside the page with the rest of the take's numbers until the rating.
    assert.equal(slots.recapNumbers.parentElement, hooks.ui.numbersBlock);
    assert.equal(slots.recapAfterNumbers.parentElement, hooks.ui.numbersBlock);
    assert.equal(hooks.ui.numbersBlock.isConnected, false);
  }
  await fullTake('held-save');
  events.length = 0;
  c.saves.failNext = true;
  await c.click(hooks.ui.saveBtn);
  assert.deepEqual(events, []);
  assert.notEqual(hooks.ui.saveBtn.getAttribute('aria-disabled'), 'true');
  assert.match(c.errors[0], /Practice save failed.*retry save/);
  assert.equal(slots.recapNumbers.textContent, 'probe numbers: 3 packets');
  await c.click(hooks.ui.saveBtn);
  assert.deepEqual(events, ['saved', 'reset', 'locked', 'sync', 'records']);
  assert.equal(c.creates[0].phrase_text, '3 packets');
  assert.equal(c.creates[1].phrase_text, '3 packets');
  assert.equal(c.creates[0].record_id, '9e0b1a2c-0000-4000-8000-000000000001');
  assert.equal(c.creates[1].record_id, '9e0b1a2c-0000-4000-8000-000000000001');
  assert.equal(c.creates[0].scored_seconds, 0.04);
  assert.equal(c.creates[1].scored_seconds, 0.04);
  assert.equal(c.creates[0].median_pitch_hz, 190);
  assert.deepEqual(c.submits, ['held-save']);
  assert.equal(c.creates[0].exercise_id, 'phrase-read');
  assert.equal(c.creates[0].duration_seconds, 5);
  assert.equal(savedLink.textContent, 'Saved 3 packets over 5 seconds');
  assert.equal(savedLink.getAttribute('href'), '#session/held-save');
  assert.equal(slots.recapNumbers.childNodes.length, 0);
  await fullTake('held-discard');
  events.length = 0;
  await c.discard();
  assert.deepEqual(events, ['discard', 'reset', 'locked', 'sync']);
  assert.equal(c.creates.length, 2);
  assert.deepEqual(c.deletes, ['held-discard']);
});

test('item reload preserves the guided rung; deferred and superseding full reloads rebuild it', async (t) => {
  const c = await boot(t);
  await c.activate();
  await c.click(c.hooks.ui.sessionEntryBtn);
  await chooseStage(c, 1);
  const requests = [];
  c.M.application.getExercises = () => {
    const request = deferred();
    requests.push(request);
    return request.promise;
  };
  const library = (title) => ({
    ...c.bodies.exercises,
    items: c.bodies.exercises.items.map((ex) => ({ ...ex, title: `${ex.title} ${title}` })),
  });
  const reload = c.hooks.reloadExercisesAfterTake(true);
  let loadedTitle;
  const pending = c.hooks.loadExercises().then(() => {
    loadedTitle = c.hooks.ui.exerciseTitle.textContent;
  });
  await drain();
  assert.equal(loadedTitle, undefined);
  assert.equal(requests.length, 1);
  requests[0].resolve(library('refreshed'));
  await Promise.all([reload, pending]);
  assert.equal(loadedTitle, 'Pitch glide refreshed');
  await c.hooks.loadExercises().then(() => {
    loadedTitle = c.hooks.ui.exerciseTitle.textContent;
  });
  assert.equal(loadedTitle, 'Pitch glide refreshed');
  assert.equal(requests.length, 1);
  assert.equal(c.hooks.state.sessionMachine.view().activeIndex, 1);
  assert.equal(c.hooks.ui.exerciseTitle.textContent, 'Pitch glide refreshed');
  await c.start();
  c.hooks.reloadExercisesAfterTake(true);
  c.hooks.reloadExercisesAfterTake(false);
  c.hooks.reloadExercisesAfterTake(true);
  assert.equal(requests.length, 1);
  await c.stop('reload-take');
  // A Pitch glide take scores in cents, so the adaptive pitch target reloads the items when it
  // ends; that reload keeps the rung, and the full reload still waits for the recap's decision.
  assert.equal(requests.length, 2);
  requests[1].resolve(library('after take'));
  await drain();
  assert.equal(c.hooks.state.sessionMachine.view().activeIndex, 1);
  assert.equal(c.hooks.ui.exerciseTitle.textContent, 'Pitch glide after take');
  assert.equal(requests.length, 2);
  await c.discard();
  assert.equal(requests.length, 3);
  requests[2].resolve(library('new goal'));
  await drain();
  assert.equal(c.hooks.state.sessionMachine.view().activeIndex, 0);
  await c.click(c.hooks.ui.sessionEntryBtn);
  await chooseStage(c, 1);
  let settled = false;
  const full = c.hooks.reloadExercisesAfterTake(false).then(() => {
    settled = true;
  });
  const items = c.hooks.reloadExercisesAfterTake(true);
  requests[3].resolve(library('stale'));
  await drain();
  assert.equal(settled, false);
  assert.equal(c.hooks.ui.exerciseTitle.textContent, 'Pitch glide new goal');
  requests[4].resolve(library('latest'));
  await Promise.all([full, items]);
  assert.equal(c.hooks.state.sessionMachine.view().activeIndex, 0);
  await c.click(c.hooks.ui.sessionEntryBtn);
  assert.equal(c.hooks.ui.exerciseTitle.textContent, 'Warmup, straw hum latest');
});

test('a full reload whose reply lands during a take reloads again after its recap', async (t) => {
  const c = await boot(t);
  await c.activate();
  const requests = [];
  c.M.application.getExercises = () => {
    const request = deferred();
    requests.push(request);
    return request.promise;
  };
  const changed = (plan_id) => ({
    ...c.bodies.exercises,
    session_plan: { ...c.bodies.exercises.session_plan, plan_id },
  });
  const reload = c.hooks.reloadExercisesAfterTake(false);
  await c.start();
  requests[0].resolve(changed('new-goal-plan'));
  await reload;
  await drain();
  assert.notEqual(c.hooks.state.plan.planId, 'new-goal-plan');
  await c.stop('reload-mid-take');
  assert.equal(requests.length, 1);
  await c.discard();
  assert.equal(requests.length, 2);
  requests[1].resolve(changed('new-goal-plan'));
  await drain();
  assert.equal(c.hooks.state.plan.planId, 'new-goal-plan');
});

test('startup and too-short failures reset modules once and unlock Start after cleanup', async (t) => {
  const c = await boot(t);
  let locked = false;
  const events = [];
  c.hooks.registry.registerPracticeModule({
    id: 'startup-lock',
    transportLocked: () => locked,
    onTakeStart() {
      locked = true;
    },
    onReset() {
      locked = false;
      events.push('reset');
    },
    onTransportSync() {
      const disabled = c.hooks.ui.transportBtn.getAttribute('aria-disabled') === 'true';
      events.push(disabled ? 'disabled' : 'enabled');
    },
  });
  await c.activate();
  for (const started of [false, true]) {
    await c.click(c.hooks.ui.transportBtn);
    const client = c.clients.at(-1);
    assert.equal(c.hooks.ui.transportBtn.getAttribute('aria-disabled'), 'true');
    if (started) client.cb.onStarted({});
    events.length = 0;
    client.cb.onError(started ? 'Take too short' : 'Microphone error');
    assert.deepEqual(events, ['reset', 'enabled']);
    assert.equal(c.hooks.ui.transportBtn.textContent, 'Start');
    assert.equal(c.hooks.ui.recapPanel.style.display, 'none');
    client.cb.onError('Late error');
    assert.deepEqual(events, ['reset', 'enabled']);
  }
  assert.equal(c.clients.length, 2);
});

test('each activation receives loaded preferences and a failed load warns without activating modules', async (t) => {
  const c = await boot(t);
  const notice = c.window.document.createElement('p');
  let visits = 0;
  c.hooks.registry.registerPracticeModule({
    id: 'activation-notice',
    build(slots) {
      slots.main.append(notice);
    },
    onActivate(prefs) {
      visits++;
      notice.textContent = `Visit ${visits}: resonance in ${prefs.display.resonance_unit === 'dispersion_hz' ? 'Hz' : 'cm'}`;
    },
  });
  await c.activate();
  c.bodies.preferences = {
    ...c.bodies.preferences,
    display: { ...c.bodies.preferences.display, resonance_unit: 'vtl_cm' },
  };
  await c.M.prefs.patch({ display: { resonance_unit: 'vtl_cm' } });
  await c.activate();
  assert.equal(notice.textContent, 'Visit 2: resonance in cm');
  const load = t.mock.method(c.M.prefs, 'load', async () => {
    throw new Error('preferences offline');
  });
  await c.activate();
  assert.equal(notice.textContent, 'Visit 2: resonance in cm');
  assert.equal(c.warnings.length, 1);
  assert.match(
    c.warnings[0],
    /Practice module activation skipped: preferences could not load.*preferences offline/
  );
  load.mock.restore();
  await c.activate();
  assert.equal(notice.textContent, 'Visit 3: resonance in cm');
});

test('modules receive frame values and host-attributed indexes across a boundary, including late and straddling frames', async (t) => {
  const c = await boot(t);
  const seen = [];
  c.hooks.registry.registerPracticeModule({
    id: 'frame-attribution',
    onPacket(_score, _gated, _frameS, _ctx, _state, frame, segmentIndex) {
      seen.push([frame.timestamp_s, frame.duration_s, frame.f0_hz, segmentIndex]);
    },
  });
  await c.activate();
  await c.pick('phrase-read');
  c.hooks.state.exercisesById['phrase-read'].sequences = [
    {
      id: 'boundaries',
      title: 'Sequence',
      start: 'first',
      end: 'stop',
      segments: [
        { id: 'first', advance: 'manual' },
        { id: 'second', advance: 'manual' },
      ],
    },
  ];
  await c.start();
  const client = c.clients.at(-1);
  client.cb.onPacket({
    frame: { timestamp_s: 0, duration_s: 0.02, voiced: true, f0_hz: 180, rms_dbfs: -20 },
  });
  c.clock.capture = 1;
  c.hooks.segmentAction('next');
  for (const [timestamp_s, f0_hz] of [
    [0.98, 190],
    [0.99, 200],
    [1, 210],
  ])
    client.cb.onPacket({
      frame: { timestamp_s, duration_s: 0.02, voiced: true, f0_hz, rms_dbfs: -20 },
    });
  assert.deepEqual(seen, [
    [0, 0.02, 180, 0],
    [0.98, 0.02, 190, 0],
    [0.99, 0.02, 200, null],
    [1, 0.02, 210, 1],
  ]);
  await c.stop('attributed');
  await c.discard();
});
