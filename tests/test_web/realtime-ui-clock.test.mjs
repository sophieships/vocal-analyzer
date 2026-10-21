import assert from 'node:assert/strict';
import test from 'node:test';
import { microphone, tick } from './realtime-ui-fixture.mjs';

test('HTTP capture clock follows PCM while two-second-late scores leave the Next boundary at 3', async () => {
  const h = await microphone(); const received = [];
  const client = h.api.create({ onPacket: packet => received.push(packet.frame.timestamp_s) });
  assert.equal(client.captureClock.now(), 0);
  const starting = client.start(); await tick(); h.pcm(0, 0, 960); await starting;
  assert.equal(client.captureClock.now(), 0.02);
  for (let i = 1; i < 150; i++) h.pcm(i, i * 960, 960);
  assert.equal(client.captureClock.now(), 3);
  const { createSegmentMachine } = await import('../../web/app/practice/segments-logic.ts');
  const machine = createSegmentMachine({ id: 'seq', title: 'Sequence', start: 'first', end: 'stop',
    segments: [{ id: 'A' }, { id: 'B' }] });
  machine.startTake(); machine.next(client.captureClock.now());
  h.event({ type: 'packet', packet: { frame: { timestamp_s: 1, duration_s: 0.02 } } });
  assert.equal(client.captureClock.now(), 3); assert.deepEqual(received, [1]);
  assert.equal(machine.intervals()[0].end_s, 3);
  h.event({ type: 'packet', packet: { frame: { timestamp_s: 2.98, duration_s: 0.02 } } });
  client.stop(); h.worklet().port.onmessage({ data: { type: 'flushed', totalFrames: 144000 } });
  h.event({ type: 'stopped', jobId: 'held' }); assert.equal(client.captureClock.now(), 3);
});

test('clock inconsistency logs both times once per take and still delivers every score', async () => {
  const h = await microphone(); const warnings = []; let packets = 0;
  h.sandbox.console = { ...console, warn: (...args) => warnings.push(args) };
  const client = h.api.create({ onPacket() { packets++; } });
  for (let take = 0; take < 2; take++) {
    const starting = client.start(); await tick(); h.pcm(0, 0, 960); await starting;
    h.event({ type: 'packet', packet: { frame: { timestamp_s: 0.02, duration_s: 0.02 } } });
    assert.equal(warnings.length, take);
    h.event({ type: 'packet', packet: { frame: { timestamp_s: 1, duration_s: 0.02 } } });
    h.event({ type: 'packet', packet: { frame: { timestamp_s: 2, duration_s: 0.02 } } });
    assert.equal(warnings.length, take + 1);
    assert.equal(warnings[take][1].frameEnd, 1.02); assert.equal(warnings[take][1].captureNow, 0.02);
    assert.equal(client.getState(), 'running'); client.discard();
  }
  assert.equal(packets, 6);
});


for (const lateViolation of [false, true]) test(`flush waits for final packets and leaves the warning latch available: violation=${lateViolation}`, async () => {
  const h = await microphone(); const warnings = []; const stops = [];
  h.sandbox.console = { ...console, warn: (...args) => warnings.push(args) };
  const client = h.api.create({ onStopped: id => stops.push(id) });
  const starting = client.start(); await tick(); h.pcm(0, 0, 960); await starting;
  for (let i = 1; i < 50; i++) h.pcm(i, i * 960, 960);
  h.event({ type: 'packet', packet: { frame: { timestamp_s: 0.94, duration_s: 0.02 } } });
  client.stop(); h.worklet().port.onmessage({ data: { type: 'flushed', totalFrames: 48000 } });
  assert.equal(warnings.length, 0);
  h.event({ type: 'packet', packet: { frame: { timestamp_s: 0.96, duration_s: 0.02 } } });
  h.event({ type: 'packet', packet: { frame: { timestamp_s: 0.98, duration_s: 0.02 } } });
  assert.equal(warnings.length, 0);
  if (lateViolation) {
    h.event({ type: 'packet', packet: { frame: { timestamp_s: 2, duration_s: 0.02 } } });
    assert.equal(warnings.length, 1);
    assert.equal(warnings[0][0], 'Frame exceeds capture clock');
    assert.equal(warnings[0][1].frameEnd, 2.02); assert.equal(warnings[0][1].captureNow, 1);
  }
  h.event({ type: 'stopped', jobId: 'held' });
  assert.equal(warnings.length, lateViolation ? 1 : 0);
  assert.deepEqual(stops, ['held']); assert.equal(client.getState(), 'idle');
});

test('final flushed timing logs both values once per take outside one packet and continues saving', async () => {
  const h = await microphone(); const warnings = []; const stops = [];
  h.sandbox.console = { ...console, warn: (...args) => warnings.push(args) };
  const client = h.api.create({ onStopped: id => stops.push(id) });
  for (const [timestamp, expectedWarnings] of [[0.96, 0], [0.94, 1], [0.94, 2]]) {
    const starting = client.start(); await tick(); h.pcm(0, 0, 960); await starting;
    for (let i = 1; i < 50; i++) h.pcm(i, i * 960, 960);
    h.event({ type: 'packet', packet: { frame: { timestamp_s: timestamp, duration_s: 0.02 } } });
    const beforeStop = warnings.length;
    client.stop(); h.worklet().port.onmessage({ data: { type: 'flushed', totalFrames: 48000 } });
    assert.equal(warnings.length, beforeStop); assert.equal(client.getState(), 'stopping');
    h.event({ type: 'stopped', jobId: 'held' });
    h.event({ type: 'stopped', jobId: 'held' });
    assert.equal(warnings.length, expectedWarnings);
  }
  assert.equal(warnings[0][1].frameEnd, 0.96); assert.equal(warnings[0][1].captureNow, 1);
  assert.deepEqual(stops, ['held', 'held', 'held']);
});
