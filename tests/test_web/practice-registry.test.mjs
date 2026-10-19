import assert from 'node:assert/strict';
import test from 'node:test';
import { IDBObjectStore, IDBKeyRange } from 'fake-indexeddb';
import { memoryLocks } from './web-locks-fixture.ts';
import { openTakeLog } from '../../web/app/storage/takes.ts';
import { bootAppShell, installClock } from '../web_golden/app-shell.mjs';
import { bootBodyKey, defaultBootBodies, jsonResponse } from '../web_golden/boot-fetch.mjs';
import { accumulateExerciseScore } from '../../web/app/practice-logic.ts';

const drain = async () => { for (let i = 0; i < 20; i++) await new Promise(setImmediate); };
const plain = value => JSON.parse(JSON.stringify(value));
function deferred() {
  let resolve;
  const promise = new Promise(done => { resolve = done; });
  return { promise, resolve };
}

async function storedTake(window, id) {
  const request = req => new Promise((resolve, reject) => { req.onsuccess = () => resolve(req.result); req.onerror = () => reject(req.error); });
  const db = await request(window.indexedDB.open('vocal-analyzer-practice-takes', 1));
  try { return await request(db.transaction('takes').objectStore('takes').get(id)); } finally { db.close(); }
}

async function boot(t, locks) {
  const bodies = defaultBootBodies();
  bodies.exercises = JSON.parse(readFileSync(new URL('../fixtures/web/home_practice/practice_guided_ladder.json', import.meta.url))).fetch.exercises;
  const clock = { now: 100_000 };
  let phone;
  const dom = await bootAppShell({ beforeParse(window) {
    installClock(window, () => clock.now);
    if (locks) Object.defineProperty(window.navigator, 'locks', {value: locks});
    window.structuredClone = structuredClone;
    window.EventSource = class { addEventListener() {} close() {} };
    phone = new window.EventTarget();
    phone.matches = false;
    window.matchMedia = () => phone;
    window.fetch = async input => jsonResponse(bodies[bootBodyKey(typeof input === 'string' ? input : input.url)]);
  } });
  t.after(() => dom.window.close());
  await drain();
  const { window } = dom;
  const M = window.vaTestModules;
  const hooks = M.practiceTestHooks;
  const clients = [], creates = [], deletes = [];
  const warnings = [], errors = [], saves = { failNext: false };
  window.console.warn = (...args) => warnings.push(args.map(String).join(' '));
  window.console.error = (...args) => errors.push(args.map(String).join(' '));
  M.realtimeClient.create = cb => {
    const client = { cb, captureClock: {now: () => clock.capture ?? 0},
      start: async options => { client.options = options; client.storedAtStart = await storedTake(window, hooks.state.take.record_id); },
      stop() {}, discard() {} };
    clients.push(client);
    return client;
  };
  M.app.getRealtimeConfig = async () => ({ schema_version: 'realtime-config-v1' });
  Object.assign(M.application, {
    getCapabilities: async () => ({ environment: 'http', analysis: true, live: true, cancel: false, optional: {} }),
    submitHeldJob: async id => ({ job_id: id }),
    hasAnalysis: async () => true,
    jobAudio: async () => ({ url: 'blob:probe', release() {} }),
    deleteSession: async id => { deletes.push(id); },
    createPracticeRecord: async body => {
      creates.push(plain(body));
      if (saves.failNext) { saves.failNext = false; throw new Error('retry save'); }
      return { ...body, id: body.record_id };
    },
    watchJob: () => ({ close() {} }),
  });
  M.home.reload = () => {};
  M.studioLibrary.refresh = () => {};
  const click = async node => { node.click(); await drain(); };
  return {
    window, M, hooks, clients, creates, deletes, bodies, clock, phone, click, warnings, errors, saves,
    async activate() { M.practice.activate(); await drain(); },
    async pick(id) {
      hooks.ui.exerciseSelect.value = id;
      hooks.ui.exerciseSelect.dispatchEvent(new window.Event('change'));
      await drain();
    },
    async start() {
      await click(hooks.ui.transportBtn);
      clients.at(-1).cb.onStarted({});
      await drain();
    },
    async stop(id) {
      clock.now += 5_000;
      await click(hooks.ui.transportBtn);
      clients.at(-1).cb.onStopped(id);
      await drain();
    },
  };
}

test('practice modules receive the lifecycle, mount recap nodes, extend saves and lock Start', async t => {
  const c = await boot(t);
  const { hooks, window } = c;
  t.mock.method(window.crypto, 'randomUUID', () => 'probe-record-id');
  const events = [], packets = [];
  let slots, take, locked = false, packetCount = 0, scoredSeconds = 0, startedTakes = 0;
  const marker = window.document.createElementNS('http://www.w3.org/2000/svg', 'circle');
  const libraryNote = window.document.createElement('p');
  const savedLink = window.document.createElement('a');
  const seen = name => events.push(name);
  const assertTake = ctx => {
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
      for (const name of ['sessionPanel', 'transportRow', 'gaugeZone', 'recapHeadline', 'recapNumbers', 'recapAfterNumbers', 'asideFooter', 'main']) {
        const node = window.document.createElement('span');
        node.textContent = name;
        mounts[name].append(node);
        assert.equal(node.isConnected, true);
      }
      mounts.gaugeZone.append(marker);
      mounts.asideFooter.append(libraryNote, savedLink);
      seen('build');
    },
    onActivate(prefs) { assert.equal(prefs.display.resonance_unit, 'dispersion_hz'); seen('activate'); },
    onLayout(mode, mounts) { assert.equal(mounts.main.isConnected, true); seen(mode); },
    onLibraryLoaded(library) {
      const seconds = library.items.filter(ex => ex.metric === 'pitch_hz').reduce((sum, ex) => sum + ex.duration_s, 0);
      libraryNote.textContent = `${seconds} seconds of pitch practice`;
      seen('library');
    },
    onRecordsLoaded(records, state) { assert.equal(state.practiceRecordsFailed, false); seen('records'); },
    onExerciseChange(def) { seen(`exercise:${def?.id || 'free'}`); },
    onContourSetup(def, range, geometry, state) {
      if (def?.id === 'phrase-read') {
        assert.equal(state.contour.active, true);
        assert.equal(range.min < 162 && range.max > 218, true);
        const middle = (def.targets[0].value + def.targets.at(-1).value) / 2;
        marker.setAttribute('cx', (geometry.width / 2).toFixed(1));
        marker.setAttribute('cy', (geometry.height * (range.max - middle) / (range.max - range.min)).toFixed(1));
      }
      seen(`contour:${def?.id || 'free'}`);
    },
    onGaugeBuilt(gauge, def) { assert.equal(gauge.hz.textContent, '—'); seen(`gauge:${def.key}`); },
    transportLocked() { seen('locked'); return locked; },
    onTakeStart(ctx) { startedTakes++; take = ctx; assertTake(ctx); seen('start'); },
    onPacket(score, gated, frameS, ctx, _state, frame, segmentIndex) {
      assertTake(ctx); assert.equal(frame.f0_hz, 190); assert.equal(segmentIndex, null);
      packetCount++; packets.push([score?.within_target, gated, frameS]);
      if (accumulateExerciseScore({ scored: 0, within: 0 }, score, gated)) scoredSeconds += frameS;
      seen('packet');
    },
    onRenderLive(state) { assert.equal(state.audioS > 0, true); seen('live'); },
    onTakeEnd(ctx) { assertTake(ctx); seen('end'); },
    recapNodes(summary, ctx) {
      assertTake(ctx);
      assert.equal(summary.summary.medianPitch, 190);
      seen('recap');
      return Object.fromEntries(['headline', 'numbers', 'afterNumbers'].map(name => {
        const node = window.document.createElement('p');
        node.textContent = `probe ${name}: ${packetCount} packets`;
        return [name, [node]];
      }));
    },
    savePayload(ctx, summary) {
      assertTake(ctx);
      assert.equal(summary.exerciseAdherence, 100);
      seen('payload');
      return { phrase_text: `${packetCount} packets`, scored_seconds: scoredSeconds,
        record_id: 'module-record', session_id: 'module-session', exercise_id: 'module-exercise', duration_seconds: 999 };
    },
    onSaved(record) {
      savedLink.textContent = `Saved ${packetCount} packets over ${record.duration_seconds} seconds`;
      savedLink.setAttribute('href', `#session/${record.session_id}`);
      seen('saved');
    },
    onDiscard(ctx) { assertTake(ctx); seen('discard'); },
    onReset() { packetCount = 0; scoredSeconds = 0; seen('reset'); },
    onTransportSync(state) { assert.equal(hooks.ui.transportLabel.textContent, state.running ? 'Stop' : 'Start'); seen('sync'); },
  });
  await c.activate();
  assert.deepEqual(events, ['build', 'desktop', 'gauge:f0', 'activate', 'exercise:free', 'contour:free', 'library', 'records']);
  assert.equal(libraryNote.textContent, '25 seconds of pitch practice');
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
  assert.equal(hooks.ui.transportBtn.disabled, true);
  hooks.ui.transportBtn.disabled = false;
  await c.click(hooks.ui.transportBtn);
  assert.equal(c.clients.length, 0);
  locked = false;
  hooks.syncTransport();
  assert.equal(hooks.ui.transportBtn.disabled, false);

  async function fullTake(id) {
    events.length = 0;
    packets.length = 0;
    await c.start();
    assert.deepEqual(events, ['locked', 'locked', 'sync', 'reset', 'contour:phrase-read', 'start', 'sync', 'sync']);
    hooks.state.target = { low: 240, high: 280 };
    for (let i = 0; i < 3; i++) c.clients.at(-1).cb.onPacket({
      frame: { voiced: true, f0_hz: 190, duration_s: 0.02, rms_dbfs: -20 },
      exercise: { exercise_id: 'phrase-read', metric: 'pitch_hz', timestamp_s: i * 0.02, observed_value: 190, target_value: 190, within_target: true },
    });
    await drain();
    assert.deepEqual(packets, [[true, false, 0.02], [true, true, 0.02], [true, true, 0.02]]);
    await c.stop(id);
    assert.deepEqual(events, ['locked', 'locked', 'sync', 'reset', 'contour:phrase-read', 'start', 'sync', 'sync',
      'packet', 'packet', 'packet', 'live', 'sync', 'sync', 'end', 'payload', 'sync', 'recap', 'sync']);
    const durable = await storedTake(window, hooks.state.take.record_id);
    assert.equal(durable.practice.phrase_text, '3 packets');
    assert.equal(durable.practice.scored_seconds, 0.04);
    assert.equal(slots.recapHeadline.textContent, 'probe headline: 3 packets');
    assert.equal(slots.recapNumbers.textContent, 'probe numbers: 3 packets');
    assert.equal(slots.recapAfterNumbers.textContent, 'probe afterNumbers: 3 packets');
    assert.equal(slots.recapNumbers.closest('.recap-numbers'), hooks.ui.numbersBlock);
    assert.equal(slots.recapAfterNumbers.previousElementSibling, hooks.ui.numbersBlock);
  }
  await fullTake('held-save');
  events.length = 0;
  c.saves.failNext = true;
  await c.click(hooks.ui.saveBtn);
  assert.deepEqual(events, []);
  assert.equal(hooks.ui.saveBtn.disabled, false);
  assert.match(c.errors[0], /Practice save failed.*retry save/);
  assert.equal(slots.recapNumbers.textContent, 'probe numbers: 3 packets');
  await c.click(hooks.ui.saveBtn);
  assert.deepEqual(events, ['saved', 'reset', 'locked', 'sync', 'records']);
  assert.equal(c.creates[0].phrase_text, '3 packets');
  assert.equal(c.creates[1].phrase_text, '3 packets');
  assert.equal(c.creates[0].record_id, 'probe-record-id');
  assert.equal(c.creates[1].record_id, 'probe-record-id');
  assert.equal(c.creates[0].scored_seconds, 0.04);
  assert.equal(c.creates[1].scored_seconds, 0.04);
  assert.equal(c.creates[0].median_pitch_hz, 190);
  assert.equal(c.creates[0].session_id, 'held-save');
  assert.equal(c.creates[0].exercise_id, 'phrase-read');
  assert.equal(c.creates[0].duration_seconds, 5);
  assert.equal(savedLink.textContent, 'Saved 3 packets over 5 seconds');
  assert.equal(savedLink.getAttribute('href'), '#session/held-save');
  assert.equal(slots.recapNumbers.childNodes.length, 0);
  await fullTake('held-discard');
  events.length = 0;
  await c.click(hooks.ui.discardBtn);
  assert.deepEqual(events, ['discard', 'reset', 'locked', 'sync']);
  assert.equal(c.creates.length, 2);
  assert.deepEqual(c.deletes, ['held-discard']);
});

test('item reload preserves the guided rung; deferred and superseding full reloads rebuild it', async t => {
  const c = await boot(t);
  await c.activate();
  await c.click(c.hooks.ui.sessionEntryBtn);
  await c.click(c.hooks.ui.stepNext);
  const requests = [];
  c.M.application.getExercises = () => { const request = deferred(); requests.push(request); return request.promise; };
  const library = title => ({ ...c.bodies.exercises, items: c.bodies.exercises.items.map(ex => ({ ...ex, title: `${ex.title} ${title}` })) });
  const reload = c.hooks.reloadExercisesAfterTake(true);
  let loadedTitle;
  const pending = c.hooks.loadExercises().then(() => { loadedTitle = c.hooks.ui.exerciseTitle.textContent; });
  await drain();
  assert.equal(loadedTitle, undefined);
  assert.equal(requests.length, 1);
  requests[0].resolve(library('refreshed'));
  await Promise.all([reload, pending]);
  assert.equal(loadedTitle, 'Resonance Target refreshed');
  await c.hooks.loadExercises().then(() => { loadedTitle = c.hooks.ui.exerciseTitle.textContent; });
  assert.equal(loadedTitle, 'Resonance Target refreshed');
  assert.equal(requests.length, 1);
  assert.equal(c.hooks.state.sessionMachine.view().activeIndex, 1);
  assert.equal(c.hooks.ui.exerciseTitle.textContent, 'Resonance Target refreshed');
  await c.start();
  c.hooks.reloadExercisesAfterTake(true);
  c.hooks.reloadExercisesAfterTake(false);
  c.hooks.reloadExercisesAfterTake(true);
  assert.equal(requests.length, 1);
  await c.stop('reload-take');
  assert.equal(requests.length, 2);
  requests[1].resolve(library('new goal'));
  await drain();
  assert.equal(c.hooks.state.sessionMachine.view().activeIndex, 0);
  await c.click(c.hooks.ui.discardBtn);
  await c.click(c.hooks.ui.sessionEntryBtn);
  await c.click(c.hooks.ui.stepNext);
  let settled = false;
  const full = c.hooks.reloadExercisesAfterTake(false).then(() => { settled = true; });
  const items = c.hooks.reloadExercisesAfterTake(true);
  requests[2].resolve(library('stale'));
  await drain();
  assert.equal(settled, false);
  assert.equal(c.hooks.ui.exerciseTitle.textContent, 'Resonance Target new goal');
  requests[3].resolve(library('latest'));
  await Promise.all([full, items]);
  assert.equal(c.hooks.state.sessionMachine.view().activeIndex, 0);
  await c.click(c.hooks.ui.sessionEntryBtn);
  assert.equal(c.hooks.ui.exerciseTitle.textContent, 'Warmup — straw hum latest');
});

test('startup and too-short failures reset modules once and unlock Start after cleanup', async t => {
  const c = await boot(t);
  let locked = false;
  const events = [];
  c.hooks.registry.registerPracticeModule({
    id: 'startup-lock',
    transportLocked: () => locked,
    onTakeStart() { locked = true; },
    onReset() { locked = false; events.push('reset'); },
    onTransportSync() { events.push(c.hooks.ui.transportBtn.disabled ? 'disabled' : 'enabled'); },
  });
  await c.activate();
  for (const started of [false, true]) {
    await c.click(c.hooks.ui.transportBtn);
    const client = c.clients.at(-1);
    assert.equal(c.hooks.ui.transportBtn.disabled, true);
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

test('each activation receives loaded preferences and a failed load warns without activating modules', async t => {
  const c = await boot(t);
  const notice = c.window.document.createElement('p');
  let visits = 0;
  c.hooks.registry.registerPracticeModule({
    id: 'activation-notice',
    build(slots) { slots.main.append(notice); },
    onActivate(prefs) {
      visits++;
      notice.textContent = `Visit ${visits}: resonance in ${prefs.display.resonance_unit === 'dispersion_hz' ? 'Hz' : 'cm'}`;
    },
  });
  await c.activate();
  c.bodies.preferences = { ...c.bodies.preferences, display: { ...c.bodies.preferences.display, resonance_unit: 'vtl_cm' } };
  await c.M.prefs.patch({ display: { resonance_unit: 'vtl_cm' } });
  await c.activate();
  assert.equal(notice.textContent, 'Visit 2: resonance in cm');
  const load = t.mock.method(c.M.prefs, 'load', async () => { throw new Error('preferences offline'); });
  await c.activate();
  assert.equal(notice.textContent, 'Visit 2: resonance in cm');
  assert.equal(c.warnings.length, 1);
  assert.match(c.warnings[0], /Practice module activation skipped: preferences could not load.*preferences offline/);
  load.mock.restore();
  await c.activate();
  assert.equal(notice.textContent, 'Visit 3: resonance in cm');
});

test('Start persists context before packets; Next, feedback and Finish persist capture-clock boundaries and freeze library and goals', async t => {
  const c = await boot(t); await c.activate(); await c.pick('phrase-read');
  const state = c.hooks.state;
  state.libraryProfile.pitch_anchor_hz = 180; state.libraryProfile.pitch_anchor_source = 'saved';
  state.exercisesById['phrase-read'].sequences = [{id: 'chain-oo-2', title: 'Sequence', start: 'first', end: 'finish',
    segments: ['one', 'two', 'three', 'four', 'five'].map(id => ({id, advance: 'manual', feedback: 'default'}))}];
  state.segmentCursors.set('chain-oo-2', 3);
  const pending = deferred(); c.M.application.getExercises = () => pending.promise;
  const reload = c.hooks.reloadExercisesAfterTake(true);
  await c.start();
  const client = c.clients.at(-1), id = state.take.record_id;
  assert.equal(client.storedAtStart.sampleCount, 0);
  assert.equal(client.storedAtStart.context.target.anchor_hz, 180);
  assert.equal(client.storedAtStart.context.target.anchor_source, 'saved');
  assert.equal(client.storedAtStart.context.target.goal_low_hz, 165);
  assert.equal(client.storedAtStart.context.target.goal_high_hz, 255);
  assert.equal(client.storedAtStart.context.supplied.start_segment_id, 'four');
  assert.equal(client.storedAtStart.context.feedback.intervals[0].end_s, null);
  const changed = plain(c.bodies.exercises);
  changed.items.find(ex => ex.id === 'phrase-read').targets = [{time_s: 0, value: 300}, {time_s: 9, value: 320}];
  pending.resolve(changed); await reload;
  state.target = {low: 200, high: 260};
  await c.M.prefs.patch({surface_display: {practice: {feedback_mode: 'blind'}}});
  assert.equal(state.take.target.goal_low_hz, 165);
  assert.equal(state.take.target.goal_high_hz, 255);
  assert.equal(state.takeDefinition.targets[0].value, 180);
  assert.equal(client.options.config.exercise.targets[0].value, 180);
  c.clock.capture = 3;
  c.hooks.segmentAction('next'); await drain();
  let row = await storedTake(c.window, id);
  assert.equal(row.context.feedback.intervals[0].end_s, 3);
  assert.equal(row.context.feedback.intervals[1].segment_id, 'five');
  client.cb.onPacket({frame: {timestamp_s: 2.99, duration_s: 0.02, voiced: true, f0_hz: 190, rms_dbfs: -20}});
  c.clock.capture = 4;
  await c.click(c.hooks.ui.feedbackButtons.blind);
  row = await storedTake(c.window, id);
  assert.equal(row.context.feedback.intervals[1].end_s, 4);
  assert.equal(row.context.feedback.intervals[2].mode, 'blind');
  c.clock.capture = 5; c.hooks.segmentAction('finish'); await drain();
  row = await storedTake(c.window, id);
  assert.equal(row.context.sequence_outcome, 'complete');
  assert.equal(row.context.feedback.intervals[2].end_s, 5);
  assert.equal(row.context.feedback.excluded_frames, 1);
  await c.stop('held'); await c.click(c.hooks.ui.discardBtn); await c.start();
  assert.equal(state.take.target.goal_low_hz, 200);
  assert.equal(state.takeDefinition.targets[0].value, 300);
  await c.stop('second'); await c.click(c.hooks.ui.discardBtn);
});

test('a rejected v1 start reloads the library once and reports the failure', async t => {
  const c = await boot(t); await c.activate(); await c.pick('phrase-read');
  c.hooks.state.exercisesById['phrase-read'].schema_version = 'exercise-definition-v1';
  let reloads = 0;
  c.M.application.getExercises = async () => { reloads++; return c.bodies.exercises; };
  const create = c.M.realtimeClient.create;
  c.M.realtimeClient.create = cb => { const client = create(cb); client.start = async () => { throw new Error("schema_version must be 'exercise-definition-v2'"); }; return client; };
  await c.click(c.hooks.ui.transportBtn); await drain();
  assert.equal(reloads, 1);
  assert.equal(c.clients.length, 1);
  assert.match(c.hooks.ui.status.textContent, /schema_version must be 'exercise-definition-v2'/);
});


test('segment feedback forces the display during capture and restores the saved mode after Stop', async t => {
  const c = await boot(t); await c.activate(); await c.pick('phrase-read');
  c.hooks.state.exercisesById['phrase-read'].sequences = [{id: 'exposure', title: 'Sequence', start: 'first', end: 'stop',
    segments: [{id: 'shown', feedback: 'shown'}, {id: 'hidden', feedback: 'hidden'}]}];
  await c.start();
  assert.equal(c.hooks.ui.main.getAttribute('data-fb'), 'guide');
  c.clock.capture = 2; c.hooks.segmentAction('next'); await drain();
  assert.equal(c.hooks.ui.main.getAttribute('data-fb'), 'blind');
  const row = await storedTake(c.window, c.hooks.state.take.record_id);
  assert.equal(row.context.feedback.intervals[1].mode, 'blind');
  await c.stop('held');
  assert.equal(c.hooks.ui.main.getAttribute('data-fb'), 'guide');
  assert.equal(c.hooks.state.lastSummary.feedbackMode, 'blind');
  await c.click(c.hooks.ui.discardBtn);
});

test('modules receive frame values and host-attributed indexes across a boundary, including late and straddling frames', async t => {
  const c = await boot(t); await c.activate(); await c.pick('phrase-read');
  c.hooks.state.exercisesById['phrase-read'].sequences = [{id: 'boundaries', title: 'Sequence', start: 'first', end: 'stop',
    segments: [{id: 'first', advance: 'manual'}, {id: 'second', advance: 'manual'}]}];
  const seen = [];
  c.hooks.registry.registerPracticeModule({id: 'frame-attribution',
    onPacket(_score, _gated, _frameS, _ctx, _state, frame, segmentIndex) {
      seen.push([frame.timestamp_s, frame.duration_s, frame.f0_hz, segmentIndex]);
    },
  });
  await c.start();
  const client = c.clients.at(-1);
  client.cb.onPacket({frame: {timestamp_s: 0, duration_s: 0.02, voiced: true, f0_hz: 180, rms_dbfs: -20}});
  c.clock.capture = 1; c.hooks.segmentAction('next');
  for (const [timestamp_s, f0_hz] of [[0.98, 190], [0.99, 200], [1, 210]])
    client.cb.onPacket({frame: {timestamp_s, duration_s: 0.02, voiced: true, f0_hz, rms_dbfs: -20}});
  assert.deepEqual(seen, [[0, 0.02, 180, 0], [0.98, 0.02, 190, 0], [0.99, 0.02, 200, null], [1, 0.02, 210, 1]]);
  await c.stop('attributed'); await c.click(c.hooks.ui.discardBtn);
});

test('carryover records stage-resolved exposure and a stopped manual sequence starts over on the next take', async t => {
  const c = await boot(t); await c.activate(); await c.pick('phrase-read');
  const exercise = c.hooks.state.exercisesById['phrase-read'];
  exercise.stage_kind = 'carryover';
  exercise.sequences = [{id: 'carryover', title: 'Sequence', start: 'first', end: 'stop', supplied_group: 'text',
    segments: [{id: 'first', advance: 'manual', shows_supplied_text: true}, {id: 'second', advance: 'manual', shows_supplied_text: true}]}];
  await c.start();
  assert.equal(c.clients.at(-1).storedAtStart.context.feedback.intervals[0].mode, 'blind');
  c.clock.capture = 2; c.hooks.segmentAction('next');
  await c.stop('carryover');
  const row = await storedTake(c.window, c.hooks.state.take.record_id);
  assert.deepEqual(plain(row.context.supplied.text_ids), ['first', 'second']);
  assert.equal(row.context.feedback.intervals[1].segment_id, 'second');
  assert.equal(row.context.feedback.intervals[1].mode, 'blind');
  await c.click(c.hooks.ui.discardBtn); await c.start();
  assert.equal(c.clients.at(-1).storedAtStart.context.supplied.start_segment_id, 'first');
  await c.stop('restarted'); await c.click(c.hooks.ui.discardBtn);
});

 test('hidden first segment applies immediately; Stop accepts pending frames and flush duration before closing exposure', async t => {
  const c = await boot(t); await c.activate(); await c.pick('phrase-read');
  c.hooks.state.exercisesById['phrase-read'].sequences = [{id: 'flush', title: 'Flush', start: 'first', end: 'stop',
    segments: [{id: 'hidden', feedback: 'hidden'}]}];
  await c.start();
  assert.equal(c.hooks.ui.main.getAttribute('data-fb'), 'blind');
  c.clock.capture = 2; await c.click(c.hooks.ui.transportBtn);
  assert.equal(c.hooks.ui.main.getAttribute('data-fb'), 'blind');
  c.clients.at(-1).cb.onPacket({frame: {timestamp_s: 2, duration_s: 0.02, voiced: true, f0_hz: 180, rms_dbfs: -20}});
  c.clock.capture = 2.1; c.clients.at(-1).cb.onStopped('flush-job'); await drain();
  const row = await storedTake(c.window, c.hooks.state.take.record_id);
  assert.equal(row.context.feedback.intervals[0].end_s, 2.1);
  assert.equal(row.context.feedback.excluded_frames, 0);
  await c.click(c.hooks.ui.discardBtn);
});

for (const terminal of ['reject', 'stopped', 'discarded', 'digest']) test(`cancel startup during ${terminal} clears its log and unlocks Start`, async t => {
  const c = await boot(t); await c.activate(); await c.pick('phrase-read');
  let id;
  const create = c.M.realtimeClient.create;
  c.M.realtimeClient.create = cb => {
    const client = create(cb);
    client.start = async () => {
      id = c.hooks.state.take.record_id; c.hooks.state.cancelStartup = true;
      if (terminal === 'reject') throw new Error('cancelled');
      if (terminal === 'stopped') cb.onStopped('cancelled-job');
      if (terminal === 'discarded') cb.onDiscarded();
    };
    return client;
  };
  const pending = deferred();
  if (terminal === 'digest') t.mock.method(c.window.crypto.subtle, 'digest', () => pending.promise);
  c.hooks.ui.transportBtn.click();
  if (terminal === 'digest') { await drain(); c.hooks.state.cancelStartup = true; pending.resolve(new ArrayBuffer(32)); }
  await drain();
  if (id) assert.equal(await storedTake(c.window, id), undefined);
  assert.equal(c.hooks.state.starting, false);
  assert.equal(c.hooks.ui.transportBtn.disabled, false);
  assert.equal(c.hooks.ui.transportBtn.textContent, 'Start');
});

 test('Stop waits for its final context write and reports failure while keeping audio for Save retry', async t => {
  const c = await boot(t); await c.activate(); await c.start();
  const writer = c.clients.at(-1).options.take, pending = deferred();
  writer.append(new ArrayBuffer(96000));
  const update = writer.update.bind(writer); let fail = true;
  writer.update = async patch => {
    if (patch.practice && fail) { await pending.promise; throw new Error('Final context write failed'); }
    return update(patch);
  };
  await c.click(c.hooks.ui.transportBtn); c.clients.at(-1).cb.onStopped('durable-job'); await drain();
  assert.equal(c.hooks.state.finishing, true);
  pending.resolve(); await drain();
  assert.match(c.hooks.ui.status.textContent, /Final context write failed/);
  await writer.flush();
  assert.equal((await storedTake(c.window, writer.id)).sampleCount, 48000);
  fail = false; await c.click(c.hooks.ui.saveBtn);
  assert.equal(c.creates[0].session_id, 'durable-job');
  assert.equal(await storedTake(c.window, writer.id), undefined);
});

test('Discard synchronously locks every recap decision until deletion settles', async t => {
  const c = await boot(t); await c.activate(); await c.start(); await c.stop('held');
  const pending = deferred(); let deletes = 0;
  c.M.application.deleteSession = async () => { deletes++; await pending.promise; };
  c.hooks.ui.discardBtn.click();
  assert.equal(c.hooks.ui.saveBtn.disabled, true);
  assert.equal(c.hooks.ui.discardBtn.disabled, true);
  assert.equal(c.hooks.ui.tryAgainBtn.disabled, true);
  c.hooks.ui.saveBtn.click(); c.hooks.ui.tryAgainBtn.click(); await drain();
  assert.equal(c.creates.length, 0); assert.equal(deletes, 1);
  pending.resolve(); await drain(); assert.equal(c.hooks.state.lastSummary, null);
});

test('finalization displays the ending segment feedback through the final write', async t => {
  const c = await boot(t); await c.activate(); await c.pick('phrase-read');
  c.hooks.state.exercisesById['phrase-read'].sequences = [{id: 'ending', title: 'Ending', start: 'first', end: 'stop',
    segments: [{id: 'shown', feedback: 'shown'}, {id: 'hidden', feedback: 'hidden'}]}];
  await c.start(); c.clock.capture = 2; c.hooks.segmentAction('next'); await drain();
  const writer = c.clients.at(-1).options.take, update = writer.update.bind(writer), pending = deferred();
  writer.update = async patch => { if (patch.practice) await pending.promise; return update(patch); };
  await c.stop('held');
  assert.equal(c.hooks.state.finishing, true); assert.equal(c.hooks.ui.main.getAttribute('data-fb'), 'blind');
  pending.resolve(); await drain();
  assert.equal(c.hooks.state.finishing, false); assert.equal(c.hooks.ui.main.getAttribute('data-fb'), 'guide');
  await c.click(c.hooks.ui.discardBtn);
});


test('Stop opens the recap after ten seconds of hung context storage and Save can retry', async t => {
  const c = await boot(t); await c.activate(); await c.start();
  const writer = c.clients.at(-1).options.take;
  writer.append(new ArrayBuffer(96000)); await writer.flush();
  const deadlines = [], get = IDBObjectStore.prototype.get, timeout = c.window.setTimeout;
  let hang = true;
  t.mock.method(IDBObjectStore.prototype, 'get', function (...args) {
    return hang && this.name === 'takes' ? {} : get.apply(this, args);
  });
  t.mock.method(c.window, 'setTimeout', function (callback, delay, ...args) {
    if (delay === 10000) { deadlines.push(callback); return 0; }
    return timeout.call(this, callback, delay, ...args);
  });
  await c.stop('deadline-job');
  assert.equal(c.hooks.state.finishing, true);
  deadlines.forEach(callback => callback()); await drain();
  assert.equal(c.hooks.state.finishing, false);
  assert.match(c.hooks.ui.status.textContent, /10 seconds/);
  assert.equal(c.hooks.ui.saveBtn.disabled, false);
  hang = false;
  assert.equal((await storedTake(c.window, writer.id)).sampleCount, 48000);
  await c.click(c.hooks.ui.saveBtn);
  assert.equal(c.creates[0].session_id, 'deadline-job');
  assert.equal(await storedTake(c.window, writer.id), undefined);
});

for (const terminal of ['automatic-stop', 'error']) test(`${terminal} retains ending feedback through the final write`, async t => {
  const c = await boot(t); await c.activate(); await c.pick('phrase-read');
  c.hooks.state.exercisesById['phrase-read'].sequences = [{id: 'automatic', title: 'Automatic', start: 'first', end: 'stop',
    segments: [{id: 'shown', feedback: 'shown'}, {id: 'hidden', feedback: 'hidden'}]}];
  await c.start(); c.clock.capture = 2; c.hooks.segmentAction('next'); await drain();
  const writer = c.clients.at(-1).options.take, pending = deferred(), update = writer.update.bind(writer);
  writer.update = async patch => { if (patch.practice) await pending.promise; return update(patch); };
  if (terminal === 'automatic-stop') c.clients.at(-1).cb.onStopped('automatic-held', 'Recording limit reached.');
  else void c.clients.at(-1).cb.onError('Microphone disconnected.');
  await drain();
  const display = c.hooks.ui.main.getAttribute('data-fb'), {running, finishing} = c.hooks.state;
  assert.equal(c.hooks.ui.transportBtn.disabled, true);
  pending.resolve(); await drain();
  assert.equal(display, 'blind'); assert.equal(running, false); assert.equal(finishing, true);
  assert.equal(c.hooks.ui.main.getAttribute('data-fb'), 'guide');
  assert.equal(c.hooks.state.lastSummary.feedbackMode, 'blind');
  await c.click(c.hooks.ui.discardBtn);
});

test('cancelled startup releases ownership if log deletion fails without a recap', async t => {
  const locks = memoryLocks(), c = await boot(t, locks); await c.activate();
  let writer;
  const create = c.M.realtimeClient.create;
  c.M.realtimeClient.create = cb => {
    const client = create(cb);
    client.start = async options => { writer = options.take; c.hooks.state.cancelStartup = true; throw new Error('cancelled'); };
    return client;
  };
  const del = IDBObjectStore.prototype.delete;
  t.mock.method(IDBObjectStore.prototype, 'delete', function (...args) {
    if (this.name === 'chunks') throw new Error('delete failed');
    return del.apply(this, args);
  });
  await c.click(c.hooks.ui.transportBtn);
  Object.assign(globalThis, {IDBKeyRange});
  const log = await openTakeLog({indexedDB: c.window.indexedDB, locks, name: 'vocal-analyzer-practice'});
  const visible = (await log.list()).length;
  await writer.close(); log.close();
  assert.equal(!!c.hooks.state.lastSummary, false); assert.equal(c.hooks.state.starting, false);
  assert.equal(visible, 1);
});
