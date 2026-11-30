// The client's half of one outcome per take (#1414): it reports how the take ended and leaves the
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
