// The live take's races (#1410): the end of a take the finalization limit could cut in two, and a
// tab hidden before the take finished starting.
import assert from 'node:assert/strict';
import test from 'node:test';
import { microphone, tick } from './realtime-ui-fixture.mjs';

test('a take log flush that outlasts the finalization limit ends the take once, with its job', async () => {
  const h = await microphone();
  const stops = [];
  const errors = [];
  let flushed;
  const writer = {
    id: 'practice-log',
    append() {},
    async update() {},
    flush: () =>
      new Promise((resolve) => {
        flushed = resolve;
      }),
  };
  const client = h.api.create({
    onStopped: (jobId, notice) => stops.push([jobId, notice]),
    onError: (message) => errors.push(message),
  });
  const starting = client.start({ take: writer });
  await tick();
  h.pcm();
  await starting;
  client.stop();
  h.worklet().port.onmessage({ data: { type: 'flushed', totalFrames: 2 } });
  h.event({ type: 'stopped', jobId: 'held' });
  await tick();
  // 120 s pass while the take log is still flushing.
  [...h.timers.values()].filter((timer) => timer.delay === 120000).forEach((timer) => timer.fn());
  flushed();
  await tick();
  assert.deepEqual(errors, []);
  assert.deepEqual(stops, [['held', undefined]]);
  assert.equal(client.getState(), 'idle');
});

test('a tab hidden before the take finishes starting ends it as an interruption that keeps the audio', async () => {
  const h = await microphone();
  const stops = [];
  const errors = [];
  let starts = 0;
  const client = h.api.create({
    onStarted() {
      starts++;
    },
    onStopped: (jobId, notice) => stops.push([jobId, notice]),
    onError: (message) => errors.push(message),
  });
  const starting = client.start();
  await tick();
  h.sandbox.document.visibilityState = 'hidden';
  h.pcm();
  await starting;
  assert.equal(starts, 1);
  assert.equal(client.getState(), 'stopping');
  assert.equal(h.context().state, 'closed');
  assert.equal(h.controls.filter((control) => control === 'stop').length, 1);
  assert.equal(h.sent.length, 1);
  h.event({ type: 'stopped', jobId: 'held' });
  assert.deepEqual(errors, []);
  assert.deepEqual(
    stops.map(([id, why]) => [id, { ...why }]),
    [['held', { message: 'Recording stopped when the tab became inactive.', cause: 'tab-hidden' }]]
  );
});
