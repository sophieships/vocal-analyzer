import assert from 'node:assert/strict';
import test from 'node:test';
import type { SnapshotReply } from '../../web/app/application/vowel-snapshot';
import { createVowelSnapshotEngine } from '../../web/app/resonance-snapshot-engine';
import { BrowserAnalysisRuntime } from '../../web/app/worker/scheduler';
import { attachVowelSnapshot } from '../../web/app/worker/vowel-snapshot';
import { liveWorker } from './live-worker-fixture';

const pcm = Float32Array.from({ length: 16_000 }, (_, i) => 0.6 * ((i % 80) / 80) - 0.3);

test('one worker can track a locked vowel on the next take and frees it on a rate change', async (t) => {
  const { core } = await liveWorker();
  const wasm = await core();
  const before = wasm.liveAllocations();
  const runtime = new BrowserAnalysisRuntime({
    createWorker: () => ({
      onmessage: null,
      onerror: null,
      onmessageerror: null,
      terminate() {},
      postMessage(message, transfer) {
        const { port } = structuredClone(message as { port: MessagePort }, { transfer });
        void attachVowelSnapshot(port, core());
      },
    }),
  });
  const first = await runtime.reserveLive();
  const session = new AbortController();
  t.after(() => {
    session.abort();
    runtime.dispose();
  });
  const replies: SnapshotReply[] = [];
  let next: (reply: SnapshotReply) => void;
  const reply = () =>
    new Promise<SnapshotReply>((resolve) => {
      next = resolve;
    });
  const engine = createVowelSnapshotEngine(
    (signal, lost) => runtime.openVowelSnapshot(signal, lost),
    session.signal,
    (data) => {
      replies.push(data);
      if (data.type !== 'progress') next(data);
    }
  )!;
  engine.feedPcm(pcm, 16_000, 'first');
  engine.finishCalibration();
  const locked = await reply();
  assert.equal(locked.type, 'locked');
  assert.ok(locked.summary.frame_count > 40);
  assert.equal(replies[0].type, 'progress');
  first.release(true);
  const second = await runtime.reserveLive();
  assert.equal(second.worker, first.worker);
  engine.feedPcm(pcm, 16_000, 'second');
  const update = await reply();
  assert.equal(update.type, 'match');
  assert.equal(update.take, 'second');
  assert.ok(update.reading);
  engine.feedPcm(pcm, 48_000, 'second');
  assert.deepEqual(await reply(), { type: 'error', reason: 'rate_changed' });
  assert.deepEqual(wasm.liveAllocations(), before);
  second.release(true);
});

test('clear cancels a pending lock and frees the session even during worker startup', async () => {
  const { core } = await liveWorker();
  const wasm = await core();
  const before = wasm.liveAllocations();
  const { port1, port2 } = new MessageChannel();
  const session = new AbortController();
  const replies: SnapshotReply[] = [];
  const engine = createVowelSnapshotEngine(
    () => port1,
    session.signal,
    (data) => replies.push(data)
  )!;
  engine.feedPcm(pcm, 16_000, 'take');
  engine.finishCalibration();
  session.abort();
  const closed = new Promise<void>((resolve) => port2.addEventListener('close', () => resolve()));
  await attachVowelSnapshot(port2, core());
  await closed;
  assert.deepEqual(replies, []);
  assert.deepEqual(wasm.liveAllocations(), before);
});

test('an unavailable core reports failure even if no audio arrives', async () => {
  const session = new AbortController();
  const { port1, port2 } = new MessageChannel();
  const result = new Promise<SnapshotReply>((resolve) =>
    createVowelSnapshotEngine(() => port1, session.signal, resolve)
  );
  await attachVowelSnapshot(port2, Promise.reject(new Error('CSP blocked wasm')));
  assert.deepEqual(await result, { type: 'error', reason: 'unavailable' });
  session.abort();
});

test('only worker retirement loses the baseline, and clearing an installed baseline releases its worker', async () => {
  let terminated = 0;
  let lost = 0;
  const runtime = new BrowserAnalysisRuntime({
    createWorker: () => ({
      onmessage: null,
      onerror: null,
      onmessageerror: null,
      terminate() {
        terminated++;
      },
      postMessage(_message, transfer) {
        (transfer![0] as MessagePort).close();
      },
    }),
  });
  const live = await runtime.reserveLive();
  const session = new AbortController();
  const port = runtime.openVowelSnapshot(session.signal, () => lost++);
  live.release(true);
  assert.equal(lost, 0);
  (await runtime.reserveLive()).release();
  assert.equal(lost, 1);
  assert.equal(terminated, 1);
  session.abort();
  port.close();
  const installed = new AbortController();
  runtime.openVowelSnapshot(installed.signal, () => lost++).close();
  installed.abort();
  assert.equal(terminated, 2);
  assert.equal(lost, 1);
  runtime.dispose();
});
