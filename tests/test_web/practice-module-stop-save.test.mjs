// A stopped module's save fields in the take log row and in the record Save sends.
import assert from 'node:assert/strict';
import test from 'node:test';
import { drain, deferred, boot, storedTake } from './practice-registry-fixture.mjs';

test('a module that stops after its save fields were taken saves them as null', async (t) => {
  const c = await boot(t);
  c.expectModuleError('phrase-lines');
  c.hooks.registry.registerPracticeModule({
    id: 'phrase-lines',
    feature: 'Phrase lines',
    savePayload: () => ({ phrase_text: 'a whole line' }),
    recapNodes() {
      throw new Error('recap bug');
    },
  });
  c.hooks.registry.registerPracticeModule({
    id: 'counter',
    feature: 'Packet counter',
    savePayload: () => ({ error_unit: 'cents' }),
  });
  // The take log row is gone after Save; read it as the create is sent.
  let held;
  const create = c.M.application.createPracticeRecord;
  c.M.application.createPracticeRecord = async (body) => {
    held = await storedTake(c.window, body.record_id);
    return create(body);
  };
  await c.activate();
  await c.start();
  await c.stop('held-late-stop');
  await c.click(c.hooks.ui.saveBtn);

  assert.equal(c.creates.length, 1);
  assert.equal(c.creates[0].phrase_text, null);
  assert.equal(c.creates[0].error_unit, 'cents');
  assert.equal(held.practice.phrase_text, null);
  assert.equal(held.practice.error_unit, 'cents');
  assert.match(
    c.errors[0],
    /^Practice module phrase-lines stopped: its recapNodes hook threw\. Error: recap bug/
  );
});

test('a stopped module leaves the save fields the host sets to the host', async (t) => {
  const c = await boot(t);
  c.expectModuleError('phrase-lines');
  c.hooks.registry.registerPracticeModule({
    id: 'phrase-lines',
    feature: 'Phrase lines',
    savePayload: () => ({ phrase_text: 'a whole line', duration_seconds: 999 }),
    recapNodes() {
      throw new Error('recap bug');
    },
  });
  await c.activate();
  await c.start();
  await c.stop('held-host-field');
  await c.click(c.hooks.ui.saveBtn);

  assert.equal(c.creates.length, 1);
  assert.equal(c.creates[0].duration_seconds, 5);
  assert.equal(c.creates[0].phrase_text, null);
});

test('a module that stops while the recap is up leaves its fields null in the take log a reload recovers', async (t) => {
  const c = await boot(t);
  c.expectModuleError('phrase-lines');
  c.hooks.registry.registerPracticeModule({
    id: 'phrase-lines',
    feature: 'Phrase lines',
    savePayload: () => ({ phrase_text: 'a whole line' }),
    recapNodes() {
      throw new Error('recap bug');
    },
  });
  c.hooks.registry.registerPracticeModule({
    id: 'counter',
    feature: 'Packet counter',
    savePayload: () => ({ error_unit: 'cents' }),
  });
  await c.activate();
  await c.start();
  await c.stop('held-reload');
  const held = await storedTake(c.window, c.hooks.state.take.record_id);

  assert.equal(held.practice.phrase_text, null);
  assert.equal(held.practice.error_unit, 'cents');
  assert.equal(held.practice.duration_seconds, 5);
});

test("the rating reveal keeps a stopped module's fields null in the take log", async (t) => {
  const c = await boot(t);
  c.expectModuleError('phrase-lines');
  c.hooks.registry.registerPracticeModule({
    id: 'phrase-lines',
    feature: 'Phrase lines',
    savePayload: () => ({ phrase_text: 'a whole line' }),
    recapNodes() {
      throw new Error('recap bug');
    },
  });
  await c.activate();
  await c.start();
  await c.stop('held-reveal');
  await c.click(c.hooks.ui.ratingRadios[2]);
  const held = await storedTake(c.window, c.hooks.state.take.record_id);

  assert.equal(held.practice.self_rating, 3);
  assert.equal(held.practice.phrase_text, null);
});

test('a module that stops after the rating keeps the rating in the take log and nulls its fields', async (t) => {
  const c = await boot(t);
  c.expectModuleError('phrase-lines');
  const records = deferred();
  c.M.application.listPracticeRecords = () => records.promise;
  c.hooks.registry.registerPracticeModule({
    id: 'phrase-lines',
    feature: 'Phrase lines',
    savePayload: () => ({ phrase_text: 'a whole line' }),
    onRecordsLoaded() {
      throw new Error('records bug');
    },
  });
  await c.activate();
  await c.start();
  await c.stop('held-rated');
  await c.click(c.hooks.ui.ratingRadios[2]);
  records.resolve({ items: [] });
  await drain();
  const held = await storedTake(c.window, c.hooks.state.take.record_id);

  assert.equal(held.practice.self_rating, 3);
  assert.equal(held.practice.phrase_text, null);
});

for (const mode of ['synchronous', 'asynchronous'])
  test(`the recap transport reports a take-log rewrite failure (${mode})`, async (t) => {
    const c = await boot(t);
    c.expectModuleError('phrase-lines');
    const records = deferred();
    c.M.application.listPracticeRecords = () => records.promise;
    c.hooks.registry.registerPracticeModule({
      id: 'phrase-lines',
      feature: 'Phrase lines',
      savePayload: () => ({ phrase_text: 'a whole line' }),
      onRecordsLoaded() {
        throw new Error('records bug');
      },
    });
    await c.activate();
    await c.start();
    await c.stop('held-clone-failure');
    if (mode === 'synchronous') {
      c.window.structuredClone = (value) => {
        if (value?.practice?.phrase_text === null) {
          throw new c.window.DOMException('Could not clone the take log update.', 'DataCloneError');
        }
        return structuredClone(value);
      };
    } else {
      t.mock.method(c.M.TakeLog.prototype, 'update', async () => {
        throw new c.window.Error('Could not write the take log update.');
      });
    }
    records.resolve({ items: [] });
    await drain();

    assert.equal(
      c.hooks.ui.status.textContent,
      mode === 'synchronous'
        ? 'Could not clone the take log update.'
        : 'Could not write the take log update.'
    );
  });

test('a module that stops after Save was pressed saves its fields as null', async (t) => {
  const c = await boot(t);
  c.expectModuleError('phrase-lines');
  const records = deferred();
  c.M.application.listPracticeRecords = () => records.promise;
  c.hooks.registry.registerPracticeModule({
    id: 'phrase-lines',
    feature: 'Phrase lines',
    savePayload: () => ({ phrase_text: 'a whole line' }),
    onRecordsLoaded() {
      throw new Error('records bug');
    },
  });
  await c.activate();
  await c.start();
  await c.stop('held-submit');
  const saving = c.click(c.hooks.ui.saveBtn);
  records.resolve({ items: [] });
  await saving;
  await drain();

  assert.equal(c.creates.length, 1);
  assert.equal(c.creates[0].phrase_text, null);
  assert.match(
    c.errors[0],
    /^Practice module phrase-lines stopped: its onRecordsLoaded hook threw\. Error: records bug/
  );
});

test('a stopped module that named fields the host sets on the record leaves them to the host', async (t) => {
  const c = await boot(t);
  c.expectModuleError('phrase-lines');
  c.hooks.registry.registerPracticeModule({
    id: 'chain',
    feature: 'Chains',
    onTakeStart(ctx) {
      Object.assign(ctx.supplied, { chain_vowel: 'i', chain_index: 2, chain_step: 1 });
    },
  });
  c.hooks.registry.registerPracticeModule({
    id: 'phrase-lines',
    feature: 'Phrase lines',
    savePayload: () => ({
      phrase_text: 'a whole line',
      record_id: 'mine',
      self_rating: 1,
      chain_vowel: 'u',
    }),
    recapNodes() {
      throw new Error('recap bug');
    },
  });
  await c.activate();
  await c.start();
  await c.stop('held-host-keys');
  const recordId = c.hooks.state.take.record_id;
  await c.click(c.hooks.ui.ratingRadios[2]);
  await c.click(c.hooks.ui.saveBtn);

  assert.equal(c.creates.length, 1);
  assert.deepEqual(c.submits, ['held-host-keys']);
  assert.equal(c.creates[0].record_id, recordId);
  assert.equal(c.creates[0].context.record_id, recordId);
  assert.equal(c.creates[0].self_rating, 3);
  assert.equal(c.creates[0].chain_vowel, 'i');
  assert.equal(c.creates[0].chain_index, 2);
  assert.equal(c.creates[0].phrase_text, null);
  assert.equal(c.hooks.ui.status.textContent, 'Saved to your practice log.');
});

test('a module that stops while the rating is written keeps the rating in the take log', async (t) => {
  const c = await boot(t);
  c.expectModuleError('phrase-lines');
  const records = deferred();
  c.M.application.listPracticeRecords = () => records.promise;
  c.hooks.registry.registerPracticeModule({
    id: 'phrase-lines',
    feature: 'Phrase lines',
    savePayload: () => ({ phrase_text: 'a whole line' }),
    onRecordsLoaded() {
      throw new Error('records bug');
    },
  });
  await c.activate();
  await c.start();
  await c.stop('held-rating-write');
  c.hooks.ui.ratingRadios[2].click();
  records.resolve({ items: [] });
  await drain();
  const held = await storedTake(c.window, c.hooks.state.take.record_id);

  assert.equal(held.practice.self_rating, 3);
  assert.equal(held.practice.phrase_text, null);
});

for (const action of ['Save', 'Discard']) {
  test(`a module that stops as ${action} removes the take log row leaves ${action}'s status`, async (t) => {
    const c = await boot(t);
    c.expectModuleError('phrase-lines');
    const records = deferred();
    c.M.application.listPracticeRecords = () => records.promise;
    c.hooks.registry.registerPracticeModule({
      id: 'phrase-lines',
      feature: 'Phrase lines',
      savePayload: () => ({ phrase_text: 'a whole line' }),
      onRecordsLoaded() {
        throw new Error('records bug');
      },
    });
    await c.activate();
    await c.start();
    await c.stop(`held-${action}-removed`);
    c.M.application.listPracticeRecords = async () => ({ items: [] });
    // The module stops once the row is gone and before the decision releases the take log; a write
    // to the missing row fails after the decision's own status is shown.
    const { deleteRows, update } = c.M.TakeLog.prototype;
    t.after(() => Object.assign(c.M.TakeLog.prototype, { deleteRows, update }));
    c.M.TakeLog.prototype.deleteRows = async function (id) {
      await deleteRows.call(this, id);
      records.resolve({ items: [] });
      await drain();
    };
    c.M.TakeLog.prototype.update = async function (...args) {
      try {
        return await update.apply(this, args);
      } catch (error) {
        await drain();
        throw error;
      }
    };
    await (action === 'Save' ? c.click(c.hooks.ui.saveBtn) : c.discard());
    await drain();

    assert.equal(
      c.hooks.ui.status.textContent,
      action === 'Save' ? 'Saved to your practice log.' : 'Stopped.'
    );
  });
}
