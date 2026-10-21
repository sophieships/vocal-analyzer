import assert from 'node:assert/strict';
import test from 'node:test';
import { flush, recording } from './browser-live-fixture';

test('worker capture clock follows every PCM packet through dropped previews and delayed scores', async () => {
  const { capture, worker, events } = await recording();
  assert.equal(capture.captureClock.now(), 0);
  capture.sendAudio(new Float32Array(320).buffer); assert.equal(capture.captureClock.now(), 0.02);
  for (let i = 1; i < 150; i++) capture.sendAudio(new Float32Array(320).buffer);
  assert.equal(capture.captureClock.now(), 3);
  worker.reply({ type: 'packets', sequence: 0, packets: [{ packet_index: 0, timestamp_s: 0,
    input: { sample_count: 320, duration_s: 0.02, rms: 0.1, peak: 0.2, clipping_fraction: 0 },
    frame: { timestamp_s: 0, duration_s: 0.02, voiced: true, confidence: 'high' } }] });
  assert.equal(events.filter(event => event.type === 'packet').length, 1);
  assert.equal(capture.captureClock.now(), 3);
  const feed = worker.messages.at(-1); assert.equal(feed?.type, 'feed');
  if (feed?.type === 'feed') { assert.equal(feed.droppedPackets, 145); assert.equal(feed.timestamp, 2.92); }
  capture.stop(); await flush(); assert.equal(capture.captureClock.now(), 3);
  assert.equal(events.at(-1)?.type, 'stopped');
});
