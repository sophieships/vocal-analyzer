import assert from 'node:assert/strict';
import test from 'node:test';
import { IDBObjectStore } from 'fake-indexeddb';
import { drain, deferred, boot, storedTake } from './practice-registry-fixture.mjs';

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
