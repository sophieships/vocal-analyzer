// The length Save stores for a Practice take when the device clock changed during it.
import assert from 'node:assert/strict';
import test from 'node:test';
import { boot } from './practice-registry-fixture.mjs';

for (const [change, ms, audioSeconds] of [
  ["set back past the take's start", -25_000, 5],
  // Slow storage can leave the take log short of the recording, so a possible timed length stays.
  ['left alone', 0, 2],
])
  test(`Save stores a five-second take when the clock is ${change}`, async (t) => {
    const c = await boot(t);
    await c.activate();
    await c.start();
    // 16-bit audio at the log's 48 kHz; stop() moves the clock five seconds.
    c.clients.at(-1).options.take.append(new ArrayBuffer(audioSeconds * 48_000 * 2));
    c.clock.now += ms;
    await c.stop('held');
    await c.click(c.hooks.ui.saveBtn);

    assert.deepEqual(
      c.creates.map((record) => record.duration_seconds),
      [5]
    );
    assert.equal(c.hooks.ui.status.textContent, 'Saved to your practice log.');
  });
