import assert from 'node:assert/strict';
import test from 'node:test';
import {
  drain,
  deferred,
  boot,
  storedTake,
  conflictingStore,
  alertsAdded,
} from './practice-registry-fixture.mjs';

const checked = (c) => [...c.hooks.ui.ratingRadios].map((radio) => radio.checked);
const disabled = (c) =>
  [...c.hooks.ui.ratingRadios].map((radio) => radio.getAttribute('aria-disabled') === 'true');
// The numbers are in the page only once the rating or Skip has revealed them.
const numbersShown = (c) => c.hooks.ui.numbersBlock.isConnected;
const ratingError = (c) => c.hooks.ui.ratingBlock.querySelector('[role="alert"]');
const caption = (c) => c.hooks.ui.ratingBlock.querySelector('.va-rating__caption').textContent;
// "Rate it by ear before you see the numbers." and Skip to the numbers, under the Rating until the numbers show.
const gate = (c) => [
  c.hooks.ui.ratingBlock.querySelector(':scope > .va-caption')?.textContent ?? null,
  c.hooks.ui.skipRatingBtn.isConnected,
];
// Before a rating, and after one with no earlier ratings of the exercise, the caption is empty.
const NO_CAPTION = '';

test('a rating shows the numbers under the Rating, which keeps its choice; another choice rates the take again', async (t) => {
  const c = await boot(t);
  await c.activate();
  await c.pick('phrase-read');
  conflictingStore(c);
  await c.start();
  await c.stop('held-1');
  const id = c.hooks.state.take.record_id;
  assert.equal(numbersShown(c), false);
  assert.deepEqual(gate(c), ['Rate it by ear before you see the numbers.', true]);
  assert.equal(c.hooks.ui.saveBtn.className, 'va-btn va-btn--secondary');
  await c.click(c.hooks.ui.ratingRadios[3]);
  assert.equal(c.hooks.ui.ratingBlock.nextElementSibling, c.hooks.ui.numbersBlock);
  assert.deepEqual(checked(c), [false, false, false, true, false]);
  assert.deepEqual(disabled(c), [false, false, false, false, false]);
  assert.deepEqual(gate(c), [null, false]);
  assert.equal(caption(c), NO_CAPTION);
  assert.equal(c.window.document.activeElement, c.hooks.ui.ratingRadios[3]);
  assert.equal(c.hooks.ui.saveBtn.className, 'va-btn va-btn--primary');
  assert.equal((await storedTake(c.window, id)).practice.self_rating, 4);
  await c.click(c.hooks.ui.ratingRadios[1]);
  assert.deepEqual(checked(c), [false, true, false, false, false]);
  assert.equal(numbersShown(c), true);
  assert.equal(c.window.document.activeElement, c.hooks.ui.ratingRadios[1]);
  assert.equal((await storedTake(c.window, id)).practice.self_rating, 2);
  await c.click(c.hooks.ui.saveBtn);
  assert.deepEqual(
    c.creates.map((body) => body.self_rating),
    [2]
  );
});

test("once rated, the ear's last three ratings of the exercise take the caption's place, oldest first", async (t) => {
  const c = await boot(t);
  await c.activate();
  await c.pick('phrase-read');
  conflictingStore(c);
  await c.start();
  await c.stop('held-1');
  // Newest first, as the practice log lists them; the unrated take and the other exercise's are left out.
  const earlier = (exercise_id, self_rating) => ({
    id: exercise_id + self_rating,
    exercise_id,
    exercise: null,
    self_rating,
  });
  c.hooks.state.practiceRecords = [
    earlier('phrase-read', 4),
    earlier('phrase-read', null),
    earlier('pitch-glide', 1),
    earlier('phrase-read', 3),
    earlier('phrase-read', 2),
    earlier('phrase-read', 5),
  ];
  assert.equal(caption(c), NO_CAPTION);
  await c.click(c.hooks.ui.ratingRadios[2]);
  assert.equal(caption(c), 'You heard your last three takes as 2, 3 and 4.');
  await c.click(c.hooks.ui.ratingRadios[4]);
  assert.equal(caption(c), 'You heard your last three takes as 2, 3 and 4.');
  await c.discard();
});

test('Skip to the numbers shows them, drops the note and Skip, keeps the caption and saves no rating', async (t) => {
  const c = await boot(t);
  await c.activate();
  await c.pick('phrase-read');
  conflictingStore(c);
  await c.start();
  await c.stop('held-1');
  const id = c.hooks.state.take.record_id;
  assert.equal(c.hooks.ui.skipRatingBtn.textContent, 'Skip to the numbers');
  await c.click(c.hooks.ui.skipRatingBtn);
  assert.equal(numbersShown(c), true);
  assert.deepEqual(gate(c), [null, false]);
  assert.equal(caption(c), NO_CAPTION);
  assert.deepEqual(checked(c), [false, false, false, false, false]);
  assert.deepEqual(disabled(c), [false, false, false, false, false]);
  assert.equal(c.window.document.activeElement, c.hooks.ui.numbersBlock);
  assert.equal((await storedTake(c.window, id)).practice.self_rating, null);
  await c.click(c.hooks.ui.saveBtn);
  assert.deepEqual(
    c.creates.map((body) => body.self_rating),
    [null]
  );
});

test('a failed rating write keeps the numbers out of the page, reports the failure beside the rating and leaves it open', async (t) => {
  const c = await boot(t);
  await c.activate();
  await c.pick('phrase-read');
  conflictingStore(c);
  await c.start();
  await c.stop('held-1');
  const id = c.hooks.state.take.record_id;
  const writer = c.clients.at(-1).options.take,
    update = writer.update.bind(writer);
  let fail = true;
  writer.update = async (patch) => {
    if (fail && patch.practice && 'self_rating' in patch.practice)
      throw new c.window.Error('The browser storage is full.');
    return update(patch);
  };
  await c.click(c.hooks.ui.ratingRadios[3]);
  assert.equal(numbersShown(c), false);
  assert.equal(ratingError(c).textContent, 'The browser storage is full.');
  assert.equal(ratingError(c).hidden, false);
  assert.deepEqual(disabled(c), [false, false, false, false, false]);
  assert.deepEqual(checked(c), [false, false, false, false, false]);
  assert.equal((await storedTake(c.window, id)).practice.self_rating, undefined);
  const alerts = alertsAdded(c);
  await c.click(c.hooks.ui.ratingRadios[3]);
  assert.deepEqual(alerts(), ['The browser storage is full.']);
  fail = false;
  await c.click(c.hooks.ui.ratingRadios[3]);
  assert.equal(numbersShown(c), true);
  assert.equal((await storedTake(c.window, id)).practice.self_rating, 4);
  await c.discard();
});

test('Skip with a failing write, then Save: one record with no rating', async (t) => {
  const c = await boot(t);
  await c.activate();
  await c.pick('phrase-read');
  conflictingStore(c);
  await c.start();
  await c.stop('held-1');
  const writer = c.clients.at(-1).options.take,
    update = writer.update.bind(writer);
  let fail = true;
  writer.update = async (patch) => {
    if (fail && patch.practice && 'self_rating' in patch.practice)
      throw new c.window.Error('The browser storage is full.');
    return update(patch);
  };
  await c.click(c.hooks.ui.skipRatingBtn);
  assert.equal(ratingError(c).textContent, 'The browser storage is full.');
  assert.equal(numbersShown(c), false);
  fail = false;
  await c.click(c.hooks.ui.saveBtn);
  assert.deepEqual(
    c.creates.map((body) => body.self_rating),
    [null]
  );
});

test('a rating write that fails through Save is announced beside the rating and focus returns to Save', async (t) => {
  const c = await boot(t);
  await c.activate();
  await c.pick('phrase-read');
  conflictingStore(c);
  await c.start();
  await c.stop('held-1');
  const writer = c.clients.at(-1).options.take,
    update = writer.update.bind(writer);
  writer.update = async (patch) => {
    if (patch.practice && 'self_rating' in patch.practice)
      throw new c.window.Error('The browser storage is full.');
    return update(patch);
  };
  await c.click(c.hooks.ui.saveBtn);
  assert.equal(ratingError(c).textContent, 'The browser storage is full.');
  assert.equal(c.hooks.ui.saveError.style.display, 'none');
  assert.notEqual(c.hooks.ui.saveBtn.getAttribute('aria-disabled'), 'true');
  assert.equal(c.window.document.activeElement, c.hooks.ui.saveBtn);
  assert.equal(numbersShown(c), false);
  assert.equal(c.creates.length, 0);
});

// Save pressed while the rating write is still pending, after a double press, waits for that
// write and creates one record with the rating it wrote.
for (const [press, rating] of [
  [(c) => c.hooks.ui.ratingRadios[3], 4],
  [(c) => c.hooks.ui.skipRatingBtn, null],
])
  test(`a double press that rates ${rating}, then Save while the write is pending: one record rated ${rating}`, async (t) => {
    const c = await boot(t);
    await c.activate();
    await c.pick('phrase-read');
    const stored = conflictingStore(c);
    await c.start();
    await c.stop('held-1');
    const id = c.hooks.state.take.record_id;
    const writer = c.clients.at(-1).options.take,
      update = writer.update.bind(writer),
      pending = deferred();
    let held = false;
    writer.update = async (patch) => {
      if (!held && patch.practice && 'self_rating' in patch.practice) {
        held = true;
        await pending.promise;
      }
      return update(patch);
    };
    const control = press(c);
    control.focus();
    control.click();
    control.click();
    c.hooks.ui.ratingRadios[0].click();
    c.hooks.ui.saveBtn.click();
    await drain();
    assert.equal(c.window.document.activeElement, control);
    assert.equal(control.getAttribute('aria-disabled'), 'true');
    assert.equal(c.hooks.ui.ratingRadios[0].checked, false);
    assert.equal(c.creates.length, 0);
    assert.equal(numbersShown(c), false);
    pending.resolve();
    await drain();
    assert.deepEqual(
      c.creates.map((body) => body.self_rating),
      [rating]
    );
    assert.deepEqual([...stored.keys()], [id]);
    assert.equal(stored.get(id).self_rating, rating);
    assert.equal(c.hooks.state.lastSummary, null);
  });

test('rate 4, lose the Save response, Save again: one record rated 4 and no 409; the next take starts unrated', async (t) => {
  const c = await boot(t);
  await c.activate();
  await c.pick('phrase-read');
  const stored = conflictingStore(c, { loseFirstResponse: true });
  await c.start();
  await c.stop('held-1');
  const id = c.hooks.state.take.record_id;
  await c.click(c.hooks.ui.ratingRadios[3]);
  await c.click(c.hooks.ui.saveBtn);
  assert.equal(c.hooks.ui.saveError.textContent, "Couldn't save: Error: response lost");
  await c.click(c.hooks.ui.saveBtn);
  assert.deepEqual(
    c.creates.map((body) => body.self_rating),
    [4, 4]
  );
  assert.deepEqual([...stored.keys()], [id]);
  assert.equal(c.hooks.state.lastSummary, null);
  assert.deepEqual(c.deletes, []);
  assert.equal(await storedTake(c.window, id), undefined);
  await c.start();
  await c.stop('held-2');
  assert.deepEqual(disabled(c), [false, false, false, false, false]);
  assert.deepEqual(checked(c), [false, false, false, false, false]);
  assert.equal(numbersShown(c), false);
  assert.equal(c.hooks.ui.ratingBlock.isConnected, true);
  assert.deepEqual(gate(c), ['Rate it by ear before you see the numbers.', true]);
  assert.equal(c.hooks.ui.saveBtn.className, 'va-btn va-btn--secondary');
  await c.discard();
});
