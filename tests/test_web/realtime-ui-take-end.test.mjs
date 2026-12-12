// The client's half of one outcome per take: it reports how the take ended and leaves the
// finalization limit to Practice, so a save that finishes late still reports its held job.
import assert from 'node:assert/strict';
import test from 'node:test';
import { microphone } from './realtime-ui-fixture.mjs';

async function stopped(callbacks) {
  const h = await microphone();
  const client = h.api.create(callbacks);
  await h.start(client);
  client.stop();
  h.worklet().port.onmessage({ data: { type: 'flushed', totalFrames: 2 } });
  return { h, client };
}

test('a stopped take waits for its save with no limit of its own', async () => {
  const stops = [];
  const errors = [];
  const { h, client } = await stopped({
    onStopped: (jobId) => stops.push(jobId),
    onError: (message) => errors.push(message),
  });
  assert.deepEqual(
    [...h.timers.values()].map((timer) => timer.delay),
    []
  );
  h.event({ type: 'stopped', jobId: 'held' });
  assert.deepEqual(stops, ['held']);
  assert.deepEqual(errors, []);
  assert.equal(client.getState(), 'idle');
});

test('close releases a take waiting for its save, and the save still reports its job', async () => {
  const stops = [];
  const { h, client } = await stopped({ onStopped: (jobId) => stops.push(jobId) });
  client.close();
  assert.equal(client.getState(), 'idle');
  assert.equal(h.controls.at(-1), 'close');
  h.event({ type: 'stopped', jobId: 'held-late' });
  assert.deepEqual(stops, ['held-late']);
});

test('a save that finishes after a reported failure still reports its job', async () => {
  const stops = [];
  const errors = [];
  const { h } = await stopped({
    onStopped: (jobId) => stops.push(jobId),
    onError: (message) => errors.push(message),
  });
  h.event({ type: 'error', error: { code: 'LIVE_FAILED', message: 'Live analysis stopped.' } });
  h.event({ type: 'stopped', jobId: 'held-after' });
  assert.deepEqual(errors, ['Live analysis stopped.']);
  assert.deepEqual(stops, ['held-after']);
});

test('an interruption is reported when the client starts saving the take', async () => {
  const h = await microphone();
  const interruptions = [];
  const client = h.api.create({
    onInterrupted: (interruption) => interruptions.push({ ...interruption }),
  });
  await h.start(client);
  h.event({
    type: 'interrupted',
    error: { code: 'LIVE_FAILED', message: 'Live analysis stopped.' },
  });
  h.track.onended?.();
  assert.deepEqual(interruptions, [{ message: 'Live analysis stopped.', cause: 'failure' }]);
});

test('capture identifies a microphone only by its locally salted setup hash', async () => {
  const storage = new Map();
  async function capture(deviceId) {
    const h = await microphone();
    h.track.getSettings = () => ({ deviceId });
    Object.assign(h.sandbox, {
      crypto,
      TextEncoder,
      localStorage: {
        getItem: (key) => storage.get(key),
        setItem: (key, value) => storage.set(key, value),
      },
    });
    const client = h.api.create({});
    const config = await new Promise((resolve, reject) => {
      const { startLive } = h.sandbox.__application;
      h.sandbox.__application.startLive = (start, callback) => {
        resolve(start);
        return startLive(start, callback);
      };
      client.start().catch(reject);
    });
    client.close();
    assert.ok(!JSON.stringify(config).includes(deviceId));
    return config.setup_fingerprint;
  }

  const first = await capture('input-one');
  assert.match(first, /^[0-9a-f]{32}$/);
  assert.equal(await capture('input-one'), first);
  assert.notEqual(await capture('input-two'), first);
  storage.clear();
  assert.notEqual(await capture('input-one'), first);
});
