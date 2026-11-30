import assert from 'node:assert/strict';
import test from 'node:test';
import { boot } from './practice-registry-fixture.mjs';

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
