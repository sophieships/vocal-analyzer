import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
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

// Decision 2: a create with a stored record_id and a different body is refused with 409.
function conflictingStore(c, { loseFirstResponse = false } = {}) {
  const stored = new Map();
  const take = ({ session_id, id, ...rest }) => JSON.stringify(rest);
  c.M.application.createPracticeRecord = async body => {
    c.creates.push(JSON.parse(JSON.stringify(body)));
    const prev = stored.get(body.record_id);
    if (prev && take(prev) !== take(body)) throw new c.M.ApplicationError('PRACTICE_RECORD_CONFLICT', 'conflict', 409);
    if (!prev) stored.set(body.record_id, { ...body, id: body.record_id });
    if (loseFirstResponse && c.creates.length === 1) throw new Error('response lost');
    return stored.get(body.record_id);
  };
  c.M.application.listPracticeRecords = async () => ({ items: [...stored.values()] });
  return stored;
}

const checked = c => [...c.hooks.ui.ratingDots].map(dot => dot.checked);
const disabled = c => [...c.hooks.ui.ratingDots].map(dot => dot.disabled);
const blurred = c => c.hooks.ui.numbersBlock.classList.contains('blurred');
const inert = c => c.hooks.ui.numbersBlock.hasAttribute('inert');
const ratingError = c => c.hooks.ui.ratingBlock.querySelector('[role="alert"]');

test('picking a rating only selects it, and Show results shows the numbers and locks the rating', async t => {
  const c = await boot(t); await c.activate(); await c.pick('phrase-read');
  conflictingStore(c);
  await c.start(); await c.stop('held-1');
  const id = c.hooks.state.take.record_id;
  assert.equal(c.hooks.ui.showResultsBtn.disabled, true);
  await c.click(c.hooks.ui.ratingDots[1]);
  await c.click(c.hooks.ui.ratingDots[3]);
  assert.deepEqual(checked(c), [false, false, false, true, false]);
  assert.equal(blurred(c), true);
  assert.equal(inert(c), true);
  assert.equal(c.hooks.ui.showResultsBtn.disabled, false);
  assert.equal((await storedTake(c.window, id)).practice.self_rating, undefined);
  c.hooks.ui.showResultsBtn.focus();
  await c.click(c.hooks.ui.showResultsBtn);
  assert.equal(blurred(c), false);
  assert.equal(inert(c), false);
  assert.equal(c.window.document.activeElement, c.hooks.ui.numbersBlock);
  assert.deepEqual(disabled(c), [true, true, true, true, true]);
  assert.equal(c.hooks.ui.showResultsBtn.parentElement.hidden, true);
  assert.equal((await storedTake(c.window, id)).practice.self_rating, 4);
  await c.click(c.hooks.ui.ratingDots[0]);
  assert.deepEqual(checked(c), [false, false, false, true, false]);
  await c.click(c.hooks.ui.saveBtn);
  assert.deepEqual(c.creates.map(body => body.self_rating), [4]);
});

test('Skip rating shows the numbers and saves no rating, even after a pick', async t => {
  const c = await boot(t); await c.activate(); await c.pick('phrase-read');
  conflictingStore(c);
  await c.start(); await c.stop('held-1');
  const id = c.hooks.state.take.record_id;
  await c.click(c.hooks.ui.ratingDots[1]);
  c.hooks.ui.skipRatingBtn.focus();
  await c.click(c.hooks.ui.skipRatingBtn);
  assert.equal(blurred(c), false);
  assert.equal(inert(c), false);
  assert.equal(c.window.document.activeElement, c.hooks.ui.numbersBlock);
  assert.deepEqual(disabled(c), [true, true, true, true, true]);
  assert.deepEqual(checked(c), [false, false, false, false, false]);
  assert.deepEqual([...c.hooks.ui.ratingDots].map(dot => dot.parentElement.classList.contains('on')), [false, false, false, false, false]);
  assert.equal((await storedTake(c.window, id)).practice.self_rating, null);
  await c.click(c.hooks.ui.saveBtn);
  assert.deepEqual(c.creates.map(body => body.self_rating), [null]);
});

test('a failed rating write keeps the numbers hidden, reports the failure beside the rating and leaves it open', async t => {
  const c = await boot(t); await c.activate(); await c.pick('phrase-read');
  conflictingStore(c);
  await c.start(); await c.stop('held-1');
  const id = c.hooks.state.take.record_id;
  const writer = c.clients.at(-1).options.take, update = writer.update.bind(writer);
  let fail = true;
  writer.update = async patch => {
    if (fail && patch.practice && 'self_rating' in patch.practice) throw new c.window.Error('The browser storage is full.');
    return update(patch);
  };
  await c.click(c.hooks.ui.ratingDots[3]);
  c.hooks.ui.showResultsBtn.focus();
  await c.click(c.hooks.ui.showResultsBtn);
  assert.equal(blurred(c), true);
  assert.equal(inert(c), true);
  assert.equal(ratingError(c).textContent, 'The browser storage is full.');
  assert.equal(ratingError(c).style.display, '');
  assert.equal(c.window.document.activeElement, c.hooks.ui.showResultsBtn);
  assert.deepEqual(disabled(c), [false, false, false, false, false]);
  assert.deepEqual(checked(c), [false, false, false, true, false]);
  assert.equal(c.hooks.ui.showResultsBtn.parentElement.hidden, false);
  assert.equal(c.hooks.ui.showResultsBtn.disabled, false);
  assert.equal((await storedTake(c.window, id)).practice.self_rating, undefined);
  fail = false;
  await c.click(c.hooks.ui.showResultsBtn);
  assert.equal(blurred(c), false);
  assert.equal(ratingError(c).style.display, 'none');
  assert.equal((await storedTake(c.window, id)).practice.self_rating, 4);
  await c.click(c.hooks.ui.discardBtn);
});

test('pick 3, Skip rating with a failing write, then Save: one record with no rating', async t => {
  const c = await boot(t); await c.activate(); await c.pick('phrase-read');
  conflictingStore(c);
  await c.start(); await c.stop('held-1');
  const writer = c.clients.at(-1).options.take, update = writer.update.bind(writer);
  let fail = true;
  writer.update = async patch => {
    if (fail && patch.practice && 'self_rating' in patch.practice) throw new c.window.Error('The browser storage is full.');
    return update(patch);
  };
  await c.click(c.hooks.ui.ratingDots[2]);
  c.hooks.ui.skipRatingBtn.focus();
  await c.click(c.hooks.ui.skipRatingBtn);
  assert.equal(ratingError(c).textContent, 'The browser storage is full.');
  assert.equal(c.window.document.activeElement, c.hooks.ui.skipRatingBtn);
  assert.equal(blurred(c), true);
  assert.deepEqual(checked(c), [false, false, false, false, false]);
  assert.deepEqual([...c.hooks.ui.ratingDots].map(dot => dot.parentElement.classList.contains('on')), [false, false, false, false, false]);
  assert.equal(c.hooks.ui.showResultsBtn.disabled, true);
  fail = false;
  await c.click(c.hooks.ui.saveBtn);
  assert.deepEqual(c.creates.map(body => body.self_rating), [null]);
});

test('a rating write that fails through Save is announced beside the rating and focus returns to Save', async t => {
  const c = await boot(t); await c.activate(); await c.pick('phrase-read');
  conflictingStore(c);
  await c.start(); await c.stop('held-1');
  const writer = c.clients.at(-1).options.take, update = writer.update.bind(writer);
  writer.update = async patch => {
    if (patch.practice && 'self_rating' in patch.practice) throw new c.window.Error('The browser storage is full.');
    return update(patch);
  };
  await c.click(c.hooks.ui.ratingDots[3]);
  await c.click(c.hooks.ui.saveBtn);
  assert.equal(ratingError(c).textContent, 'The browser storage is full.');
  assert.equal(ratingError(c).style.display, '');
  assert.equal(c.hooks.ui.saveError.style.display, 'none');
  assert.equal(c.hooks.ui.saveBtn.disabled, false);
  assert.equal(c.window.document.activeElement, c.hooks.ui.saveBtn);
  assert.equal(blurred(c), true);
  assert.equal(c.creates.length, 0);
});

test('Save before Show results locks the picked rating and shows the numbers', async t => {
  const c = await boot(t); await c.activate(); await c.pick('phrase-read');
  conflictingStore(c, { loseFirstResponse: true });
  await c.start(); await c.stop('held-1');
  await c.click(c.hooks.ui.ratingDots[2]);
  await c.click(c.hooks.ui.saveBtn);
  assert.equal(blurred(c), false);
  assert.deepEqual(disabled(c), [true, true, true, true, true]);
  assert.deepEqual(checked(c), [false, false, true, false, false]);
  assert.deepEqual(c.creates.map(body => body.self_rating), [3]);
  await c.click(c.hooks.ui.discardBtn);
});

// Criterion 4: Save pressed while the rating write is still pending, after a double press of
// the rating action, waits for that write and creates one record with the rating it wrote.
for (const [action, rating] of [['showResultsBtn', 4], ['skipRatingBtn', null]]) test(`${action}, pressed twice, then Save while the rating write is pending: one record rated ${rating}`, async t => {
  const c = await boot(t); await c.activate(); await c.pick('phrase-read');
  const stored = conflictingStore(c);
  await c.start(); await c.stop('held-1');
  const id = c.hooks.state.take.record_id;
  const writer = c.clients.at(-1).options.take, update = writer.update.bind(writer), pending = deferred();
  let held = false;
  writer.update = async patch => {
    if (!held && patch.practice && 'self_rating' in patch.practice) { held = true; await pending.promise; }
    return update(patch);
  };
  await c.click(c.hooks.ui.ratingDots[3]);
  c.hooks.ui[action].click(); c.hooks.ui[action].click();
  c.hooks.ui.saveBtn.click(); await drain();
  assert.equal(c.creates.length, 0);
  assert.equal(blurred(c), true);
  pending.resolve(); await drain();
  assert.deepEqual(c.creates.map(body => body.self_rating), [rating]);
  assert.deepEqual([...stored.keys()], [id]);
  assert.equal(stored.get(id).self_rating, rating);
  assert.equal(c.hooks.state.lastSummary, null);
});

test('rate 4, Show results, lose the Save response, Save again: one record rated 4 and no 409', async t => {
  const c = await boot(t); await c.activate(); await c.pick('phrase-read');
  const stored = conflictingStore(c, { loseFirstResponse: true });
  await c.start(); await c.stop('held-1');
  const id = c.hooks.state.take.record_id;
  await c.click(c.hooks.ui.ratingDots[3]);
  await c.click(c.hooks.ui.showResultsBtn);
  await c.click(c.hooks.ui.saveBtn);
  assert.equal(c.hooks.ui.saveError.textContent, "Couldn't save — Error: response lost");
  assert.deepEqual(disabled(c), [true, true, true, true, true]);
  await c.click(c.hooks.ui.ratingDots[1]);
  assert.equal((await storedTake(c.window, id)).practice.self_rating, 4);
  await c.click(c.hooks.ui.saveBtn);
  assert.deepEqual(c.creates.map(body => body.self_rating), [4, 4]);
  assert.deepEqual([...stored.keys()], [id]);
  assert.equal(stored.get(id).self_rating, 4);
  assert.equal(c.hooks.state.lastSummary, null);
  assert.deepEqual(c.deletes, []);
  assert.equal(await storedTake(c.window, id), undefined);
  await c.start(); await c.stop('held-2');
  assert.deepEqual(disabled(c), [false, false, false, false, false]);
  assert.deepEqual(checked(c), [false, false, false, false, false]);
  assert.equal(blurred(c), true);
  assert.equal(inert(c), true);
  assert.equal(c.hooks.ui.showResultsBtn.disabled, true);
  assert.equal(c.hooks.ui.showResultsBtn.parentElement.hidden, false);
  await c.click(c.hooks.ui.discardBtn);
});

test('a 409 for a take already in the practice log says so, and Discard keeps its analysis', async t => {
  const c = await boot(t); await c.activate(); await c.pick('phrase-read');
  const stored = conflictingStore(c);
  await c.start(); await c.stop('held-1');
  const id = c.hooks.state.take.record_id;
  stored.set(id, { record_id: id, id, session_id: 'held-1', self_rating: 5 });
  await c.click(c.hooks.ui.saveBtn);
  assert.equal(c.hooks.ui.saveError.textContent, 'Already saved — this take is in your practice log.');
  assert.equal(c.hooks.ui.saveBtn.disabled, true);
  assert.equal(c.hooks.ui.discardBtn.disabled, false);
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
  await c.click(c.hooks.ui.saveBtn);
  assert.equal(c.hooks.ui.saveError.textContent, "This take's record was deleted — it can't be saved again.");
  assert.equal(c.hooks.ui.saveBtn.disabled, true);
  assert.equal(c.hooks.ui.discardBtn.disabled, false);
  assert.deepEqual(c.deletes, ['held-1']);
  assert.equal((await storedTake(c.window, id)).deleted, true);
  await c.click(c.hooks.ui.saveBtn);
  assert.equal(c.creates.length, 1);
  await c.click(c.hooks.ui.discardBtn);
  assert.equal(c.hooks.state.lastSummary, null);
  assert.equal(await storedTake(c.window, id), undefined);
});

test('a take log write that fails mid-take stops the take and keeps what was recorded', async t => {
  const c = await boot(t); await c.activate(); await c.start();
  const client = c.clients.at(-1), writer = client.options.take, interrupts = [];
  client.interrupt = error => {
    interrupts.push(String(error));
    client.cb.onStopped('held', 'The recording could not be written to browser storage. QuotaExceededError');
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
  assert.equal(c.hooks.ui.status.textContent, 'The recording could not be written to browser storage. QuotaExceededError The take up to that point was kept — save or discard it.');
  await c.click(c.hooks.ui.discardBtn);
});

test('cancelling a practice deletion keeps the row and sends no create or delete calls', async t => {
  const c = await boot(t);
  const fixture = JSON.parse(readFileSync(new URL('../fixtures/web/home_practice/home_delete_practice_linked.json', import.meta.url)));
  Object.assign(c.bodies, fixture.fetch);
  const asked = [];
  c.window.confirm = message => { asked.push(message); return false; };
  c.M.application.deletePracticeRecord = async id => { c.deletes.push(id); };
  c.M.home.activate(); await drain();
  const button = c.window.document.querySelector('button[aria-label="Delete Linked humming"]');
  assert.ok(button);
  await c.click(button);
  assert.deepEqual(asked, ['Delete this practice entry and its full analysis?']);
  assert.equal(c.window.document.querySelector('button[aria-label="Delete Linked humming"]').isConnected, true);
  assert.equal(c.creates.length, 0);
  assert.equal(c.deletes.length, 0);
});
