import assert from 'node:assert/strict';
import test from 'node:test';
import { createBrowserLiveRuntime, MAX_PREVIEW_CHUNKS } from '../../web/app/worker/live-capture';
import { LIVE_PROTOCOL, parseLiveRequest } from '../../web/app/worker/live-protocol';
import type { LiveRequest } from '../../web/app/worker/live-protocol';
import type { WorkerPort } from '../../web/app/worker/scheduler';
import type { LiveEvent } from '../../web/app/application/operations';

const flush = () => new Promise<void>(resolve => setImmediate(resolve));
class FakeWorker implements WorkerPort {
  onmessage: WorkerPort['onmessage'] = null;
  onerror: WorkerPort['onerror'] = null;
  onmessageerror: WorkerPort['onmessageerror'] = null;
  messages: LiveRequest[] = [];
  postMessage(message: unknown, transfer?: Transferable[]) { this.messages.push(parseLiveRequest(structuredClone(message, { transfer }))); }
  terminate() {}
  reply(event: object) { this.onmessage?.({ data: { kind: 'live', version: LIVE_PROTOCOL, id: this.messages[0].id, ...event } } as MessageEvent); }
}
const config = { schema_version: 'realtime-config-v1', sample_rate_hz: 16000, channel_count: 1 };

test('droppable bounded previews retain complete original recording at source rate', async () => {
  const worker = new FakeWorker(); const events: LiveEvent[] = [];
  let released = false; let saved: File | undefined;
  const runtime = createBrowserLiveRuntime({ manifestUrl: 'https://example.test/manifest.json',
    runtime: { reserveLive: async () => ({ worker, release() { released = true; } }) },
    finalize: async file => { assert.equal(released, true); saved = file; return { job_id: 'saved' }; },
  });
  const capture = runtime.startLive(config, event => events.push(event));
  await flush(); worker.reply({ type: 'started', config });
  for (let i = 0; i < 10; i++) capture.sendAudio(new Float32Array(1600).fill(i / 10).buffer);
  assert.equal(worker.messages.length, 2);
  const feed = worker.messages[1]; assert.equal(feed.type, 'feed');
  worker.reply({ type: 'packets', sequence: 0, packets: [] });
  const next = worker.messages[2]; assert.equal(next.type, 'feed');
  if (next.type !== 'feed') throw new Error('missing feed');
  assert.equal(next.droppedPackets, 9 - MAX_PREVIEW_CHUNKS);
  assert.equal(next.timestamp, 0.6);
  capture.stop(); await flush();
  assert.equal(saved?.size, 44 + 16000 * 4);
  const bytes = await saved!.arrayBuffer();
  assert.equal(new DataView(bytes).getUint32(24, true), 16000);
  const samples = new Float32Array(bytes.slice(44));
  assert.equal(samples[0], 0); assert.equal(samples[15999], Math.fround(0.9));
  assert.deepEqual(events.at(-1), { type: 'stopped', jobId: 'saved' });
});

test('worker interruptions discard incomplete takes and queued cancellation aborts reservation', async () => {
  const worker = new FakeWorker(); const events: LiveEvent[] = [];
  let signal: AbortSignal | undefined; let finalized = false;
  const runtime = createBrowserLiveRuntime({ manifestUrl: '/manifest.json',
    runtime: { reserveLive: async input => { signal = input; return { worker, release() {} }; } },
    finalize: async () => { finalized = true; return { job_id: 'bad' }; },
  });
  const capture = runtime.startLive(config, event => events.push(event));
  await flush(); worker.reply({ type: 'started', config });
  capture.sendAudio(new Float32Array(1600).buffer); worker.onerror!({} as ErrorEvent);
  assert.equal(capture.isOpen(), false); assert.equal(signal?.aborted, true);
  assert.equal(finalized, false); assert.equal(events.at(-1)?.type, 'error');
});
