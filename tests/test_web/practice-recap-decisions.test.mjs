import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { IDBObjectStore, IDBKeyRange } from 'fake-indexeddb';
import { openTakeLog } from '../../web/app/storage/takes.ts';
import { context } from './take-context-fixture.ts';
import { drain, deferred, boot, storedTake, conflictingStore, alertsAdded } from './practice-registry-fixture.mjs';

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
  assert.deepEqual(c.submits, ['deadline-job']);
  assert.equal(await storedTake(c.window, writer.id), undefined);
});

for (const terminal of ['automatic-stop', 'error']) test(`${terminal} retains ending feedback through the final write`, async t => {
  const c = await boot(t); await c.activate(); await c.pick('phrase-read');
  c.hooks.state.exercisesById['phrase-read'].sequences = [{id: 'automatic', title: 'Automatic', start: 'first', end: 'stop',
    segments: [{id: 'shown', feedback: 'shown'}, {id: 'hidden', feedback: 'hidden'}]}];
  await c.start(); c.clock.capture = 2; c.hooks.segmentAction('next'); await drain();
  const writer = c.clients.at(-1).options.take, pending = deferred(), update = writer.update.bind(writer);
  writer.update = async patch => { if (patch.practice) await pending.promise; return update(patch); };
  c.voice();
  if (terminal === 'automatic-stop') c.clients.at(-1).cb.onStopped('automatic-held', { message: 'Recording limit reached.', cause: 'failure' });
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

test('each take log write that fails in Save after Show results is announced and focus returns to Save', async t => {
  const c = await boot(t); await c.activate(); await c.pick('phrase-read');
  conflictingStore(c);
  await c.start(); await c.stop('held-1');
  await c.click(c.hooks.ui.ratingDots[3]);
  await c.click(c.hooks.ui.showResultsBtn);
  const writer = c.clients.at(-1).options.take;
  writer.update = async () => { throw new c.window.Error('The browser storage is full.'); };
  const alerts = alertsAdded(c);
  // Whether a failure was already showing when Save took focus.
  const shownAtFocus = [];
  c.hooks.ui.saveBtn.addEventListener('focus', () => shownAtFocus.push(c.hooks.ui.saveError.style.display !== 'none'));
  for (const attempt of [1, 2]) {
    // A browser drops focus to the body when Save disables itself, and the fixture's click
    // focuses nothing, so start from the body.
    c.window.document.activeElement.blur();
    await c.click(c.hooks.ui.saveBtn);
    assert.equal(c.hooks.ui.saveError.style.display, '', `attempt ${attempt}`);
    assert.equal(c.hooks.ui.saveBtn.disabled, false, `attempt ${attempt}`);
    assert.equal(c.window.document.activeElement, c.hooks.ui.saveBtn, `attempt ${attempt}`);
  }
  assert.deepEqual(alerts(), ["Couldn't save — The browser storage is full.", "Couldn't save — The browser storage is full."]);
  // Save takes focus before the failure shows, so the focus change cannot cut the alert off.
  assert.deepEqual(shownAtFocus, [false, false]);
  assert.equal([...c.hooks.ui.saveError.parentElement.children].filter(n => n.getAttribute('role') === 'alert').length, 1);
  assert.equal(c.creates.length, 0);
});

test('a 409 for a take already in the practice log says so, and Discard keeps its analysis', async t => {
  const c = await boot(t); await c.activate(); await c.pick('phrase-read');
  const stored = conflictingStore(c);
  await c.start(); await c.stop('held-1');
  const id = c.hooks.state.take.record_id;
  stored.set(id, { record_id: id, id, session_id: 'held-1', self_rating: 5 });
  c.window.document.activeElement.blur();
  await c.click(c.hooks.ui.saveBtn);
  assert.equal(c.hooks.ui.saveError.textContent, 'Already saved — this take is in your practice log.');
  assert.equal(c.hooks.ui.saveBtn.disabled, true);
  assert.equal(c.hooks.ui.discardBtn.disabled, false);
  // Save stays disabled, so focus moves to Discard, the one action left.
  assert.equal(c.window.document.activeElement, c.hooks.ui.discardBtn);
  await c.click(c.hooks.ui.discardBtn);
  assert.deepEqual(c.deletes, []);
  assert.equal(c.hooks.state.lastSummary, null);
  assert.equal(await storedTake(c.window, id), undefined);
});

test('a Save refused because the take was deleted closes Save, deletes its analysis, and Discard clears the take', async t => {
  const c = await boot(t); await c.activate(); await c.pick('phrase-read');
  c.M.application.createPracticeRecord = async body => {
    c.creates.push(body); throw new c.M.ApplicationError('practice_record_deleted', 'This practice record was deleted.', 409);
  };
  c.M.application.listPracticeRecords = async () => ({ items: [] });
  await c.start(); await c.stop('held-1');
  const id = c.hooks.state.take.record_id;
  c.window.document.activeElement.blur();
  await c.click(c.hooks.ui.saveBtn);
  assert.equal(c.hooks.ui.saveError.textContent, "This take's record was deleted — it can't be saved again.");
  assert.equal(c.hooks.ui.saveBtn.disabled, true);
  assert.equal(c.hooks.ui.discardBtn.disabled, false);
  assert.equal(c.window.document.activeElement, c.hooks.ui.discardBtn);
  assert.deepEqual(c.deletes, ['held-1']);
  assert.equal((await storedTake(c.window, id)).deleted, true);
  await c.click(c.hooks.ui.saveBtn);
  assert.equal(c.creates.length, 1);
  await c.click(c.hooks.ui.discardBtn);
  assert.equal(c.hooks.state.lastSummary, null);
  assert.equal(await storedTake(c.window, id), undefined);
});

test('each failed Discard is announced under the recap buttons and focus returns to Discard', async t => {
  const c = await boot(t); await c.activate(); await c.start(); await c.stop('held');
  const writer = c.clients.at(-1).options.take, remove = writer.remove.bind(writer);
  writer.remove = async () => { throw new c.window.Error('The browser storage is locked.'); };
  const alerts = alertsAdded(c);
  // Whether the failure was already showing when Discard took focus.
  const shownAtFocus = [];
  c.hooks.ui.discardBtn.addEventListener('focus', () => shownAtFocus.push(c.hooks.ui.saveError.style.display !== 'none'));
  for (const attempt of [1, 2]) {
    c.window.document.activeElement.blur();
    await c.click(c.hooks.ui.discardBtn);
    assert.equal(c.hooks.ui.discardBtn.disabled, false, `attempt ${attempt}`);
    assert.equal(c.window.document.activeElement, c.hooks.ui.discardBtn, `attempt ${attempt}`);
  }
  assert.deepEqual(alerts(), ["Couldn't discard — The browser storage is locked.", "Couldn't discard — The browser storage is locked."]);
  assert.deepEqual(shownAtFocus, [false, false]);
  assert.equal([...c.hooks.ui.summaryActions.parentElement.children].filter(n => n.getAttribute('role') === 'alert').length, 1);
  assert.notEqual(c.hooks.state.lastSummary, null);
  writer.remove = remove;
  await c.click(c.hooks.ui.discardBtn);
  assert.equal(c.hooks.state.lastSummary, null);
});

test('a failed Try again is announced, gives focus back to Try again and starts no take', async t => {
  const c = await boot(t); await c.activate(); await c.start();
  const writer = c.clients.at(-1).options.take;
  // A few voiced frames in a five-second take: mostly silence, so the recap offers Try again first.
  for (let i = 0; i < 5; i++) c.clients.at(-1).cb.onPacket({ frame: { voiced: true, f0_hz: 190, duration_s: 0.02, rms_dbfs: -20 }, exercise: null });
  await drain();
  await c.stop('held');
  assert.equal(c.hooks.ui.tryAgainBtn.style.display, '');
  writer.remove = async () => { throw new c.window.Error('The browser storage is locked.'); };
  const alerts = alertsAdded(c);
  c.window.document.activeElement.blur();
  await c.click(c.hooks.ui.tryAgainBtn);
  assert.deepEqual(alerts(), ["Couldn't discard — The browser storage is locked."]);
  assert.equal(c.window.document.activeElement, c.hooks.ui.tryAgainBtn);
  assert.equal(c.clients.length, 1);
  assert.notEqual(c.hooks.state.lastSummary, null);
});

test('a page error after the take is discarded is thrown out of the click, not shown as a Discard failure', async t => {
  const c = await boot(t); await c.activate(); await c.start(); await c.stop('held');
  // The gauges fail to render once the recap is hidden.
  const sketch = c.hooks.ui.sketchButtons.a.classList, toggle = sketch.toggle.bind(sketch);
  sketch.toggle = (...args) => {
    if (c.hooks.ui.recapPanel.style.display === 'none') throw new c.window.Error('gauge render failed');
    return toggle(...args);
  };
  // Catch the click's rejection here instead of in the test runner, which fails the test on it.
  const runner = process.listeners('unhandledRejection'), uncaught = [];
  process.removeAllListeners('unhandledRejection');
  process.on('unhandledRejection', error => uncaught.push(error.message));
  t.after(() => { process.removeAllListeners('unhandledRejection'); runner.forEach(l => process.on('unhandledRejection', l)); });
  const alerts = alertsAdded(c);
  await c.click(c.hooks.ui.discardBtn);
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.deepEqual(uncaught, ['gauge render failed']);
  assert.deepEqual(alerts(), []);
  assert.equal(c.hooks.state.lastSummary, null);
});

test('a take log write that fails mid-take stops the take and keeps what was recorded', async t => {
  const c = await boot(t); await c.activate(); await c.start(); c.voice();
  const client = c.clients.at(-1), writer = client.options.take, interrupts = [];
  client.interrupt = error => {
    interrupts.push(String(error));
    client.cb.onStopped('held', { message: 'The recording could not be written to browser storage. QuotaExceededError', cause: 'failure' });
  };
  writer.append(new ArrayBuffer(96000));
  await new Promise(resolve => setTimeout(resolve, 600)); // the 500 ms flush interval
  const add = IDBObjectStore.prototype.add;
  t.mock.method(IDBObjectStore.prototype, 'add', function (...args) {
    if (this.name === 'chunks') throw new Error('QuotaExceededError');
    return add.apply(this, args);
  });
  writer.append(new ArrayBuffer(96000));
  await new Promise(resolve => setTimeout(resolve, 600)); await drain();
  assert.deepEqual(interrupts, ['Error: QuotaExceededError']);
  assert.equal(c.hooks.state.running, false);
  assert.equal(c.hooks.state.lastSummary.heldJobId, 'held');
  const shown = c.hooks.ui.noticeSlot.querySelector('.va-notice');
  assert.equal(shown.querySelector('.va-notice__title').textContent, 'The recording could not be written to browser storage. QuotaExceededError');
  assert.equal(c.window.document.activeElement, shown);
  assert.equal(c.hooks.ui.recapPanel.style.display, 'none');
  const review = [...shown.querySelectorAll('button')].find(node => node.textContent === 'Review the take');
  await c.click(review);
  assert.equal(c.hooks.ui.recapPanel.style.display, '');
  await c.click(c.hooks.ui.discardBtn);
});

test('a committed practice deletion on Home also removes that record\'s unsaved take from the take log', async t => {
  const c = await boot(t);
  const fixture = JSON.parse(readFileSync(new URL('../fixtures/web/home_practice/home_delete_practice_linked.json', import.meta.url)));
  Object.assign(c.bodies, fixture.fetch);
  Object.assign(globalThis, {IDBKeyRange});
  const log = await openTakeLog({indexedDB: c.window.indexedDB, locks: null});
  const writer = await log.open({...context(), record_id: 'p-linked'}, {sampleRate: 8000, maxSamples: 80000, settings: {}, label: null}, assert.fail);
  writer.append(new ArrayBuffer(16000)); await writer.close(); log.close();
  assert.equal((await storedTake(c.window, 'p-linked')).owner, 'practice');
  // The undo bar's 8 s deadline is captured so the test commits it by hand.
  const deadlines = [], timeout = c.window.setTimeout;
  t.mock.method(c.window, 'setTimeout', function (callback, delay, ...args) {
    if (delay === 8000) { deadlines.push(callback); return 0; }
    return timeout.call(this, callback, delay, ...args);
  });
  c.M.application.deletePracticeRecord = async id => { c.deletes.push(id); };
  c.M.application.deleteSession = async id => { c.deletes.push(id); };
  c.M.home.activate(); await drain();
  await c.click(c.window.document.querySelector('button[aria-label="More actions for Linked humming"]'));
  await c.click(c.window.document.querySelector('[role="dialog"] .va-menu-item'));
  await drain();
  // Hidden but not sent: the take stays until the delete is committed.
  assert.deepEqual(c.deletes, []);
  assert.equal((await storedTake(c.window, 'p-linked')).owner, 'practice');
  assert.equal(deadlines.length, 1);
  deadlines.forEach(callback => callback()); await drain();
  assert.deepEqual(c.deletes, ['p-linked', 's-linked']);
  assert.equal(await storedTake(c.window, 'p-linked'), undefined);
});

test('undoing a practice deletion keeps the row and sends no create or delete calls', async t => {
  const c = await boot(t);
  const fixture = JSON.parse(readFileSync(new URL('../fixtures/web/home_practice/home_delete_practice_linked.json', import.meta.url)));
  Object.assign(c.bodies, fixture.fetch);
  c.M.application.deletePracticeRecord = async id => { c.deletes.push(id); };
  c.M.home.activate(); await drain();
  const row = () => c.window.document.querySelector('button[aria-label="More actions for Linked humming"]');
  assert.ok(row());
  await c.click(row());
  await c.click(c.window.document.querySelector('[role="dialog"] .va-menu-item'));
  assert.equal(row(), null);
  const undo = c.window.document.querySelector('.va-undo:not([hidden]) button');
  assert.equal(undo.textContent, 'Undo');
  await c.click(undo);
  assert.ok(row());
  assert.equal(c.creates.length, 0);
  assert.equal(c.deletes.length, 0);
});
