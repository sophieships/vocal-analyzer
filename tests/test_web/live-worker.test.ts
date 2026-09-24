import assert from 'node:assert/strict';
import test from 'node:test';
import { LIVE_PROTOCOL } from '../../web/app/worker/live-protocol';
import type { LiveResponse } from '../../web/app/worker/live-protocol';

type Handler = (data: unknown, send: (message: LiveResponse) => void) => Promise<void>;
interface FakeProxy { (...args: unknown[]): unknown; get(key: number): unknown; destroy(): void }

/** Stands in for Pyodide: records every proxy it hands out and whether it was destroyed. */
class FakePython {
  live = new Set<FakeProxy>();
  // Like Pyodide's globals, deleting a missing name raises KeyError.
  globals = Object.assign(new Map<string, unknown>(), { delete(this: Map<string, unknown>, name: string) {
    if (!Map.prototype.delete.call(this, name)) throw new Error(`KeyError: '${name}'`);
    return true;
  } });
  calls: { pcm: Uint8Array; meta: unknown }[] = [];
  accept: (pcm: Uint8Array, meta: string) => string = () => '[]';
  config = (json: string) => json;
  rejectConfig = false;
  proxy(call: (...args: unknown[]) => unknown, items: unknown[] = []): FakeProxy {
    const proxy = Object.assign((...args: unknown[]) => {
      if (!this.live.has(proxy)) throw new Error('This borrowed PyProxy was destroyed.');
      return call(...args);
    }, { get: (key: number) => items[key], destroy: () => {
      if (!this.live.delete(proxy)) throw new Error('Object has already been destroyed.');
    } });
    this.live.add(proxy);
    return proxy;
  }
  async runPythonAsync(code: string) {
    assert.match(code, /BrowserRealtimeSession\(/);
    if (this.rejectConfig) throw new Error('ValueError: sample_rate_hz must be positive');
    const accept = this.proxy((pcm, meta) => {
      const bytes = (pcm as { bytes: Uint8Array }).bytes;
      this.calls.push({ pcm: bytes, meta: JSON.parse(meta as string) });
      return this.accept(bytes, meta as string);
    });
    return this.proxy(() => { throw new Error('A tuple is not callable.'); },
      [this.config(this.globals.get('_live_config_json') as string), accept]);
  }
  toPy(value: Uint8Array) { return Object.assign(this.proxy(() => undefined), { bytes: value.slice() }); }
}

let loads = 0;
async function liveWorker(python: FakePython): Promise<(message: object) => Promise<LiveResponse>> {
  const { build } = await import('esbuild');
  const bundled = await build({
    entryPoints: ['web/app/worker/live-worker.ts'], bundle: true, write: false, format: 'esm', logLevel: 'silent',
    plugins: [{ name: 'runtime-test', setup(builder) {
      builder.onResolve({ filter: /^\.\/runtime$/ }, () => ({ path: 'runtime', namespace: 'test' }));
      builder.onLoad({ filter: /.*/, namespace: 'test' }, () => ({ contents: 'export const getRuntime = async () => globalThis.testPython;' }));
    } }],
  });
  (globalThis as { testPython?: unknown }).testPython = python;
  // A distinct URL gives each test a fresh module, and with it no live session.
  const source = `${bundled.outputFiles[0].text}\n// load ${loads++}`;
  const { handleLiveRequest } = await import(`data:text/javascript,${encodeURIComponent(source)}`) as { handleLiveRequest: Handler };
  return async message => {
    const replies: LiveResponse[] = [];
    await handleLiveRequest({ kind: 'live', version: LIVE_PROTOCOL, ...message }, reply => replies.push(reply));
    assert.equal(replies.length, 1);
    return replies[0];
  };
}
const config = { schema_version: 'realtime-config-v1', sample_rate_hz: 16000, channel_count: 1 };
const start = (id: string) => ({ id, type: 'start', manifestUrl: 'https://example.test/runtime.json', config });
const feed = (id: string, samples = new Float32Array([0.25, -0.5])) => ({ id, type: 'feed', sequence: 4,
  samples: samples.buffer, timestamp: 1.5, queueDepth: 2, droppedPackets: 1, droppedSamples: 320 });

test('each packet calls the session with its samples and status, and releases the sample proxy', async () => {
  const python = new FakePython();
  const call = await liveWorker(python);
  assert.equal((await call(start('take'))).type, 'started');
  const samples = new Float32Array([0.25, -0.5]);
  assert.deepEqual(await call(feed('take', samples)),
    { kind: 'live', version: LIVE_PROTOCOL, id: 'take', type: 'packets', sequence: 4, packets: [] });
  assert.deepEqual(python.calls, [{ pcm: new Uint8Array(samples.buffer),
    meta: { timestamp_s: 1.5, queue_depth: 2, dropped_packets: 1, dropped_samples: 320 } }]);
  assert.equal(python.live.size, 1);
  assert.equal(python.globals.size, 0);
});

test('closing a session destroys its proxy, over 100 start and close cycles', async () => {
  const python = new FakePython();
  const call = await liveWorker(python);
  for (let cycle = 0; cycle < 100; cycle++) {
    assert.equal((await call(start(`take-${cycle}`))).type, 'started');
    assert.equal((await call(feed(`take-${cycle}`))).type, 'packets');
    assert.equal((await call({ id: `take-${cycle}`, type: 'close' })).type, 'closed');
    assert.equal(python.live.size, 0);
  }
});

test('a close sent while a packet is in flight is answered after the packet', async () => {
  const python = new FakePython();
  const call = await liveWorker(python);
  assert.equal((await call(start('take'))).type, 'started');
  // The capture posts `close` on Stop without waiting for the packet it has in flight.
  const [packets, closed] = await Promise.all([call(feed('take')), call({ id: 'take', type: 'close' })]);
  assert.equal(packets.type, 'packets');
  assert.equal(closed.type, 'closed');
  assert.equal(python.live.size, 0);
});

test('a failed packet ends the session and destroys its proxy', async () => {
  const python = new FakePython();
  python.accept = () => { throw new Error('ValueError: audio frame samples must be finite'); };
  const call = await liveWorker(python);
  await call(start('take'));
  const failed = await call(feed('take'));
  assert.equal(failed.type === 'error' && failed.error.code, 'ENGINE_ERROR');
  assert.equal(python.live.size, 0);
  const later = await call(feed('take'));
  assert.equal(later.type === 'error' && later.error.code, 'CANCELLED');
  assert.equal((await call(start('next'))).type, 'started');
});

test('an invalid packet response ends the session and destroys its proxy', async () => {
  const python = new FakePython();
  python.accept = () => '{"not": "a list"}';
  const call = await liveWorker(python);
  await call(start('take'));
  const failed = await call(feed('take'));
  assert.equal(failed.type === 'error' && failed.error.code, 'CONTRACT_INVALID');
  assert.equal(python.live.size, 0);
});

test('an invalid started configuration destroys the new proxy', async () => {
  const python = new FakePython();
  python.config = () => JSON.stringify({ schema_version: 'unknown' });
  const call = await liveWorker(python);
  assert.equal((await call(start('take'))).type, 'error');
  assert.equal(python.live.size, 0);
  python.config = json => json;
  assert.equal((await call(start('take'))).type, 'started');
});

test('a request for another session leaves the current session running', async () => {
  const python = new FakePython();
  const call = await liveWorker(python);
  await call(start('take'));
  const stale = await call(feed('old'));
  assert.equal(stale.type === 'error' && stale.error.code, 'CANCELLED');
  assert.equal((await call(feed('take'))).type, 'packets');
  assert.equal(python.live.size, 1);
});

test('a configuration the session rejects reports the Python error and leaves no globals', async () => {
  const python = new FakePython();
  python.rejectConfig = true;
  const call = await liveWorker(python);
  const failed = await call(start('take'));
  assert.equal(failed.type === 'error' && failed.error.message, 'ValueError: sample_rate_hz must be positive');
  assert.equal(python.globals.size, 0);
  assert.equal(python.live.size, 0);
});
