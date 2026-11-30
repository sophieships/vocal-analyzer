// The live capture keeps a take within the live limit the installed adapter reports.
import assert from 'node:assert/strict';
import test from 'node:test';
import { microphone, tick } from './realtime-ui-fixture.mjs';

// Each adapter reports its own live limit (getCapabilities().liveMaxSeconds); the capture keeps
// a take within it whichever adapter is installed.
const limitedTake = async (liveMaxSeconds) => {
  const h = await microphone({ liveMaxSeconds });
  const updates = [];
  const statuses = [];
  const appended = [];
  const writer = {
    id: 'practice-log',
    append(pcm) {
      appended.push(pcm.byteLength / 2);
    },
    async flush() {},
    async update(patch) {
      updates.push(patch);
    },
  };
  const client = h.api.create({ onStatus: (status) => statuses.push(status) });
  const starting = client.start({ take: writer });
  await tick();
  h.pcm(0, 0, 30000);
  await starting;
  return { h, client, updates, statuses, appended };
};

test('a take in a limited browser stops at its live limit and keeps the audio up to it', async () => {
  // A 1 s limit at 48 kHz: the second 30000-frame packet keeps its first 18000 frames.
  const { h, client, updates, statuses, appended } = await limitedTake(1);
  assert.equal(updates[0].maxSamples, 48000);
  h.pcm(1, 30000, 30000);
  assert.deepEqual(
    h.sent.map((buffer) => buffer.byteLength / 4),
    [30000, 18000]
  );
  assert.deepEqual(appended, [30000, 18000]);
  assert.equal(client.getState(), 'stopping');
  assert.equal(h.controls.filter((control) => control === 'stop').length, 1);
  assert.ok(statuses.includes('Recording reached the limit of 1 s. Saving the recorded take…'));
});

test('a take on the installed app records past the browser limit up to its own 10 minutes', async () => {
  const { h, client, updates } = await limitedTake(600);
  assert.equal(updates[0].maxSamples, 600 * 48000);
  h.pcm(1, 30000, 30000);
  h.pcm(2, 60000, 120000);
  assert.deepEqual(
    h.sent.map((buffer) => buffer.byteLength / 4),
    [30000, 30000, 120000]
  );
  assert.equal(client.getState(), 'running');
});

test('a runtime without a live limit stores the take without one', async () => {
  const { updates } = await limitedTake(null);
  assert.equal(updates[0].maxSamples, Number.MAX_SAFE_INTEGER);
});
