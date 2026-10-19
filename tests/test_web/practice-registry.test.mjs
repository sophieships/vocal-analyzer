import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { bootAppShell, installClock } from '../web_golden/app-shell.mjs';
import { bootBodyKey, defaultBootBodies, jsonResponse } from '../web_golden/boot-fetch.mjs';
import { accumulateExerciseScore } from '../../web/app/practice-logic.ts';

const drain = async () => { for (let i = 0; i < 8; i++) await new Promise(setImmediate); };
const plain = value => JSON.parse(JSON.stringify(value));
function deferred() {
  let resolve;
  const promise = new Promise(done => { resolve = done; });
  return { promise, resolve };
}

async function boot(t) {
  const bodies = defaultBootBodies();
  bodies.exercises = JSON.parse(readFileSync(new URL('../fixtures/web/home_practice/practice_guided_ladder.json', import.meta.url))).fetch.exercises;
  const clock = { now: 100_000 };
  let phone;
  const dom = await bootAppShell({ beforeParse(window) {
    installClock(window, () => clock.now);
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
    const client = { cb, start: async () => {}, stop() {}, discard() {} };
    clients.push(client);
    return client;
  };
  M.app.getRealtimeConfig = async () => ({ schema_version: 'realtime-config-v1' });
  Object.assign(M.application, {
    getCapabilities: async () => ({ environment: 'http', analysis: true, live: true, cancel: false, optional: {} }),
    submitHeldJob: async id => ({ job_id: id }),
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
  let slots, take, locked = false, packetCount = 0, scoredSeconds = 0;
  const marker = window.document.createElementNS('http://www.w3.org/2000/svg', 'circle');
  const libraryNote = window.document.createElement('p');
  const savedLink = window.document.createElement('a');
  const seen = name => events.push(name);
  const assertTake = ctx => {
    assert.equal(ctx, take);
    assert.equal(ctx.exercise.id, 'phrase-read');
    assert.equal(ctx.target.low, 162);
    assert.equal(ctx.target.high, 218);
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
    onTakeStart(ctx) { take = ctx; assertTake(ctx); seen('start'); },
    onPacket(score, gated, frameS, ctx) {
      assertTake(ctx); packetCount++; packets.push([score?.within_target, gated, frameS]);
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
  assert.deepEqual(events, ['build', 'desktop', 'gauge:f0', 'activate', 'library', 'exercise:free', 'contour:free', 'records']);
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
      'packet', 'packet', 'packet', 'live', 'sync', 'end', 'sync', 'recap', 'sync']);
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
  assert.deepEqual(events, ['payload']);
  assert.equal(hooks.ui.saveBtn.disabled, false);
  assert.match(c.errors[0], /Practice save failed.*retry save/);
  assert.equal(slots.recapNumbers.textContent, 'probe numbers: 3 packets');
  await c.click(hooks.ui.saveBtn);
  assert.deepEqual(events, ['payload', 'payload', 'saved', 'reset', 'locked', 'sync', 'records']);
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
  await c.activate();
  assert.equal(notice.textContent, 'Visit 2: resonance in Hz');
  const load = t.mock.method(c.M.prefs, 'load', async () => { throw new Error('preferences offline'); });
  await c.activate();
  assert.equal(notice.textContent, 'Visit 2: resonance in Hz');
  assert.equal(c.warnings.length, 1);
  assert.match(c.warnings[0], /Practice module activation skipped: preferences could not load.*preferences offline/);
  load.mock.restore();
  await c.activate();
  assert.equal(notice.textContent, 'Visit 3: resonance in Hz');
});
