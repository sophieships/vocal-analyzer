import assert from 'node:assert/strict';
import test from 'node:test';
import { IDBFactory } from 'fake-indexeddb';
import { boot, drain } from './practice-registry-fixture.mjs';

test('the installed app records and saves a Practice take when the browser blocks site storage', async (t) => {
  const c = await boot(t, undefined, { blockStorage: true });
  await c.activate();
  await c.start();
  assert.equal(c.hooks.ui.storageNotice.hidden, false);
  assert.equal(
    c.hooks.ui.storageNotice.textContent,
    'This browser blocks site storage. An unsaved take is lost if the page closes.'
  );
  assert.equal(c.hooks.take().kind, 'running');
  const recordId = c.hooks.state.take.record_id;
  c.clients.at(-1).options.take.append(new ArrayBuffer(16000));
  await c.stop('held-in-memory');
  await c.click(c.hooks.ui.saveBtn);

  assert.equal(c.creates.length, 1);
  assert.deepEqual(c.submits, ['held-in-memory']);
  assert.equal(c.creates[0].record_id, recordId);
  assert.equal(c.hooks.ui.status.textContent, 'Saved to your practice log.');
});

test('the installed app says that blocked storage kept it from checking for unsaved takes, and checks again', async (t) => {
  const c = await boot(t, undefined, { blockStorage: true });
  const region = () => c.window.document.querySelector('[aria-label="Unsaved recordings"]');
  assert.match(region().textContent, /^Couldn't check for unsaved recordings/);
  await c.activate();
  await c.start();
  await c.stop('held-in-memory');

  // Storage opens again. The take in memory is still in its recap, so there is nothing to offer.
  c.window.indexedDB = new IDBFactory();
  await c.click(region().querySelector('button'));
  await drain();
  assert.match(region().textContent, /^No unsaved recordings were found/);
  await c.click(c.hooks.ui.saveBtn);
  assert.equal(c.hooks.ui.status.textContent, 'Saved to your practice log.');
});
