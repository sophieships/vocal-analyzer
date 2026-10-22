import assert from 'node:assert/strict';
import test from 'node:test';
import { drain, deferred, boot, storedTake, conflictingStore, alertsAdded } from './practice-registry-fixture.mjs';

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
  const alerts = alertsAdded(c);
  await c.click(c.hooks.ui.showResultsBtn);
  assert.deepEqual(alerts(), ['The browser storage is full.']);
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
