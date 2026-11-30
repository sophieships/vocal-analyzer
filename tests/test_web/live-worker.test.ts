// The live worker's handler on the WebAssembly core committed in web/vocal-core
// (live-worker-fixture.ts).
import assert from 'node:assert/strict';
import test from 'node:test';
import { LIVE_PROTOCOL } from '../../web/app/worker/live-protocol';
import type { LiveResponse } from '../../web/app/worker/live-protocol';
import { MODULE, liveWorker, served } from './live-worker-fixture';

const config = { schema_version: 'realtime-config-v1', sample_rate_hz: 16000, channel_count: 1 };
const start = (id: string, overrides: object = {}) => ({
  id,
  type: 'start',
  manifestUrl: 'https://example.test/runtime.json',
  config: { ...config, ...overrides },
});
/** 20 ms at 16 kHz of a 200 Hz sawtooth at amplitude 0.3, continuing from chunk `index - 1`. */
function voice(index: number): Float32Array {
  return Float32Array.from({ length: 320 }, (_, n) => 0.6 * (((index * 320 + n) / 80) % 1) - 0.3);
}
const feed = (id: string, sequence: number, samples = voice(sequence)) => ({
  id,
  type: 'feed',
  sequence,
  samples: samples.slice().buffer,
  timestamp: sequence * 0.02,
  queueDepth: 2,
  droppedPackets: 1,
  droppedSamples: 320,
});
const errorOf = (response: LiveResponse) =>
  response.type === 'error' ? response.error : undefined;

test('a start echoes the normalized configuration with its defaults', async () => {
  const { call } = await liveWorker();
  assert.deepEqual(await call(start('take')), {
    kind: 'live',
    version: LIVE_PROTOCOL,
    id: 'take',
    type: 'started',
    config: {
      schema_version: 'realtime-config-v1',
      sample_rate_hz: 16000,
      channel_count: 1,
      pitch_floor_hz: 75,
      pitch_ceiling_hz: 600,
      min_level_dbfs: -50,
      enabled_metrics: ['levels', 'pitch', 'rolling_pitch', 'sibilants', 'quality'],
      rolling_window_s: 2,
      packet_duration_s: 0.02,
      exercise: null,
    },
  });
});

test("a voiced take gets one packet per 20 ms feed, with its pitch and the feed's queue status", async () => {
  const { call } = await liveWorker();
  await call(start('take'));
  const responses = [];
  for (let sequence = 0; sequence < 50; sequence++)
    responses.push(await call(feed('take', sequence)));
  assert.ok(responses.every((response) => response.type === 'packets'));
  const packets = responses.flatMap((response) =>
    response.type === 'packets' ? response.packets : []
  );
  assert.equal(packets.length, 50);
  assert.deepEqual(
    responses.map((response) => response.type === 'packets' && response.sequence),
    [...Array(50).keys()]
  );
  const last = packets.at(-1)!;
  assert.equal(last.frame?.voiced, true);
  assert.ok(Math.abs(last.frame!.f0_hz! - 200) < 2, `f0 ${last.frame?.f0_hz}`);
  assert.equal(last.status?.queue_depth, 2);
  assert.equal(last.status?.dropped_packets, 1);
  assert.equal(last.status?.dropped_samples, 320);
});

test('closing a session frees its memory, over 100 start and close cycles', async () => {
  const { call, core } = await liveWorker();
  await call(start('warm-up'));
  await call({ id: 'warm-up', type: 'close' });
  const idle = (await core()).liveAllocations();
  for (let cycle = 0; cycle < 100; cycle++) {
    assert.equal((await call(start(`take-${cycle}`))).type, 'started');
    assert.equal((await call(feed(`take-${cycle}`, 0))).type, 'packets');
    assert.equal((await call({ id: `take-${cycle}`, type: 'close' })).type, 'closed');
  }
  assert.deepEqual((await core()).liveAllocations(), idle);
  assert.equal(served.fetches, 1);
});

test('a close sent while a packet is in flight is answered after the packet', async () => {
  const { call } = await liveWorker();
  await call(start('take'));
  // The capture posts `close` on Stop without waiting for the packet it has in flight.
  const [packets, closed] = await Promise.all([
    call(feed('take', 0)),
    call({ id: 'take', type: 'close' }),
  ]);
  assert.equal(packets.type, 'packets');
  assert.equal(closed.type, 'closed');
});

test("a packet the core rejects ends the session with the reference's message and frees it", async () => {
  const { call, core } = await liveWorker();
  await call(start('warm-up'));
  await call({ id: 'warm-up', type: 'close' });
  const idle = (await core()).liveAllocations();
  await call(start('take'));
  assert.deepEqual(errorOf(await call(feed('take', 0, new Float32Array([0.25, Number.NaN])))), {
    code: 'ENGINE_ERROR',
    message: 'audio frame samples must be finite',
  });
  assert.deepEqual((await core()).liveAllocations(), idle);
  assert.equal(errorOf(await call(feed('take', 1)))?.code, 'CANCELLED');
  assert.equal((await call(start('next'))).type, 'started');
});

test("a feed whose timestamp goes back is rejected with the reference's message", async () => {
  const { call } = await liveWorker();
  await call(start('take'));
  assert.equal((await call(feed('take', 5))).type, 'packets');
  assert.deepEqual(errorOf(await call(feed('take', 4))), {
    code: 'ENGINE_ERROR',
    message: 'timestamp_s must be monotonic',
  });
});

test("a configuration the core rejects reports the reference's message and leaves no session", async () => {
  const { call } = await liveWorker();
  assert.deepEqual(
    errorOf(await call(start('take', { pitch_floor_hz: 400, pitch_ceiling_hz: 300 }))),
    { code: 'ENGINE_ERROR', message: 'pitch_floor_hz must be lower than pitch_ceiling_hz' }
  );
  assert.equal(errorOf(await call(feed('take', 0)))?.code, 'CANCELLED');
  assert.equal((await call(start('take'))).type, 'started');
});

test('a request for another session leaves the current session running', async () => {
  const { call } = await liveWorker();
  await call(start('take'));
  assert.equal(errorOf(await call(feed('old', 0)))?.code, 'CANCELLED');
  assert.equal(errorOf(await call(start('other')))?.code, 'JOB_CONFLICT');
  assert.equal((await call(feed('take', 0))).type, 'packets');
});

test('a module whose bytes differ from the pin is refused, and the next start loads it again', async () => {
  const { call } = await liveWorker();
  const tampered = Uint8Array.from(MODULE);
  tampered[tampered.length - 1] ^= 1;
  served.bytes = tampered;
  assert.deepEqual(errorOf(await call(start('take'))), {
    code: 'ENGINE_ERROR',
    message: 'Package integrity check failed: vocal_core_wasm.wasm',
  });
  served.bytes = MODULE;
  const again = await call(start('take'));
  assert.equal(again.type, 'started', JSON.stringify(again));
  assert.equal(served.fetches, 2);
});

test('a module that cannot be fetched fails the start with its HTTP status', async () => {
  const { call } = await liveWorker();
  served.status = 404;
  assert.deepEqual(errorOf(await call(start('take'))), {
    code: 'ENGINE_ERROR',
    message: 'The live analyzer could not be loaded (HTTP 404).',
  });
});

test('a start whose reply cannot be posted frees its session, and the next start succeeds', async () => {
  const { handle, call, core } = await liveWorker();
  await call(start('warm-up'));
  await call({ id: 'warm-up', type: 'close' });
  const idle = (await core()).liveAllocations();
  const replies: LiveResponse[] = [];
  await handle({ kind: 'live', version: LIVE_PROTOCOL, ...start('take') }, (reply) => {
    if (reply.type === 'started') throw new Error('The reply could not be posted.');
    replies.push(reply);
  });
  assert.deepEqual(replies.map(errorOf), [
    { code: 'ENGINE_ERROR', message: 'The reply could not be posted.' },
  ]);
  assert.deepEqual((await core()).liveAllocations(), idle);
  assert.equal((await call(start('next'))).type, 'started');
});

test('a trap discards the core, and the next start loads a new one whose session works', async () => {
  const { handle, call, core } = await liveWorker();
  await call(start('take'));
  const trapped = await core();
  // A WebAssembly.RuntimeError is what a Rust panic surfaces as; the post function raises it here.
  const replies: LiveResponse[] = [];
  await handle({ kind: 'live', version: LIVE_PROTOCOL, ...feed('take', 0) }, (reply) => {
    if (reply.type === 'packets') throw new WebAssembly.RuntimeError('unreachable');
    replies.push(reply);
  });
  assert.deepEqual(replies.map(errorOf), [{ code: 'ENGINE_ERROR', message: 'unreachable' }]);
  assert.equal((await call(start('next'))).type, 'started');
  assert.equal(served.fetches, 2);
  assert.notEqual(await core(), trapped);
  assert.equal((await call(feed('next', 0))).type, 'packets');
});

test('a module whose bytes differ from the pin is never compiled', async (t) => {
  const { call } = await liveWorker();
  const compile = t.mock.method(WebAssembly, 'compile');
  const tampered = Uint8Array.from(MODULE);
  tampered[tampered.length - 1] ^= 1;
  served.bytes = tampered;
  assert.equal(errorOf(await call(start('take')))?.code, 'ENGINE_ERROR');
  assert.equal(compile.mock.callCount(), 0);
  served.bytes = MODULE;
  assert.equal((await call(start('take'))).type, 'started');
  assert.equal(compile.mock.callCount(), 1);
});
