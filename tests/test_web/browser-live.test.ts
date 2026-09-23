import assert from 'node:assert/strict';
import test, { mock } from 'node:test';
import { ApplicationError } from '../../web/app/application/contracts';
import { ARCHIVE_LIMITS } from '../../web/app/storage/interchange';
import { createBrowserLiveRuntime, MAX_PREVIEW_CHUNKS, MAX_RECORDING_SECONDS, maxRecordingSamples } from '../../web/app/worker/live-capture';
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

test('an interruption before one second of audio keeps nothing and aborts the reservation', async () => {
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

async function recording(options: { sampleRate?: number; save?: () => Promise<{ job_id: string }> } = {}) {
  const worker = new FakeWorker(); const events: LiveEvent[] = [];
  const saves: { file: File; mode: string; label?: string }[] = [];
  const liveConfig = { ...config, sample_rate_hz: options.sampleRate ?? 16000 };
  const runtime = createBrowserLiveRuntime({ manifestUrl: '/manifest.json',
    runtime: { reserveLive: async () => ({ worker, release() {} }) },
    finalize: async (file, _settings, mode, label) => { saves.push({ file, mode, label }); return (options.save ?? (async () => ({ job_id: 'held' })))(); },
  });
  const capture = runtime.startLive(liveConfig, event => events.push(event), { mode: 'hold', label: 'Practice' });
  await flush(); worker.reply({ type: 'started', config: liveConfig });
  return { worker, events, saves, capture };
}
const twoSeconds = (capture: { sendAudio(samples: ArrayBuffer): void }) => {
  for (let i = 0; i < 20; i++) capture.sendAudio(new Float32Array(1600).fill(0.25).buffer);
};

const previewFailures: [string, (worker: FakeWorker) => void][] = [
  ['worker crash', worker => worker.onerror!({} as ErrorEvent)],
  ['unreadable worker message', worker => worker.onmessageerror!({} as MessageEvent)],
  ['worker error response', worker => worker.reply({ type: 'error', error: { code: 'LIVE_FAILED', message: 'Preview failed.' } })],
  ['malformed packet', worker => worker.reply({ type: 'packets', sequence: 7, packets: [] })],
];
for (const [name, breakPreview] of previewFailures) {
  test(`a preview failure keeps the recorded take: ${name}`, async () => {
    const { worker, events, saves, capture } = await recording();
    twoSeconds(capture); breakPreview(worker); await flush();
    assert.equal(capture.isOpen(), false);
    assert.deepEqual(events.slice(1).map(event => event.type), ['interrupted', 'stopped']);
    assert.deepEqual(events.at(-1), { type: 'stopped', jobId: 'held' });
    assert.equal(saves.length, 1); assert.equal(saves[0].mode, 'hold'); assert.equal(saves[0].label, 'Practice');
    assert.equal(saves[0].file.size, 44 + 32000 * 4);
  });
}

test('a live worker that stops responding keeps the recorded take', async () => {
  mock.timers.enable({ apis: ['setTimeout'] });
  try {
    const { events, saves, capture } = await recording();
    twoSeconds(capture); mock.timers.tick(30000); await flush();
    const interrupted = events.find(event => event.type === 'interrupted');
    assert.match(interrupted?.type === 'interrupted' ? interrupted.error.message : '', /stopped responding/);
    assert.deepEqual(events.at(-1), { type: 'stopped', jobId: 'held' });
    assert.equal(saves[0].file.size, 44 + 32000 * 4);
  } finally { mock.timers.reset(); }
});

test('the duration limit keeps audio up to the limit and saves it', async () => {
  const sampleRate = 8000; const chunk = 700000;
  const { events, saves, capture } = await recording({ sampleRate });
  while (capture.isOpen()) capture.sendAudio(new Float32Array(chunk).fill(0.5).buffer);
  await flush();
  const interrupted = events.find(event => event.type === 'interrupted');
  assert.ok(interrupted?.type === 'interrupted');
  assert.equal(interrupted.error.code, 'RESOURCE_EXHAUSTED');
  assert.match(interrupted.error.message, /10-minute limit/);
  assert.equal(saves[0].file.size, 44 + MAX_RECORDING_SECONDS * sampleRate * 4);
  assert.deepEqual(events.at(-1), { type: 'stopped', jobId: 'held' });
});

test('the recording limit is the stated duration at 48 kHz and fits a backup artifact at any rate', () => {
  assert.equal(maxRecordingSamples(48000) / 48000, MAX_RECORDING_SECONDS);
  assert.ok(44 + maxRecordingSamples(192000) * 4 <= ARCHIVE_LIMITS.artifactBytes);
});

test('a save failure on stop hands the take back for download', async () => {
  const { events, capture } = await recording({ save: async () => { throw new ApplicationError('STORAGE_QUOTA', 'Browser storage is full.'); } });
  twoSeconds(capture); capture.stop(); await flush();
  const last = events.at(-1);
  assert.ok(last?.type === 'error');
  assert.equal(last.error.code, 'STORAGE_QUOTA');
  assert.match(last.error.message, /could not be saved\. Browser storage is full\. Download the take/);
  assert.equal(last.recording?.size, 44 + 32000 * 4);
  const samples = new Float32Array((await last.recording!.arrayBuffer()).slice(44));
  assert.equal(samples[31999], 0.25);
});

test('a save failure after a preview failure hands the take back for download', async () => {
  const { worker, events, capture } = await recording({ save: async () => { throw new ApplicationError('STORAGE_QUOTA', 'Browser storage is full.'); } });
  twoSeconds(capture); worker.onerror!({} as ErrorEvent); await flush();
  assert.deepEqual(events.slice(1).map(event => event.type), ['interrupted', 'error']);
  const last = events.at(-1);
  assert.equal(last?.type === 'error' ? last.recording?.size : 0, 44 + 32000 * 4);
});
