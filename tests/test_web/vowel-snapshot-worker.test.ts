import assert from 'node:assert/strict';
import test from 'node:test';
import type { SnapshotReply } from '../../web/app/application/vowel-snapshot';
import { createVowelSnapshotEngine } from '../../web/app/resonance-snapshot-engine';
import { MAX_PREVIEW_CHUNKS } from '../../web/app/worker/live-capture';
import { BrowserAnalysisRuntime } from '../../web/app/worker/scheduler';
import { attachVowelSnapshot } from '../../web/app/worker/vowel-snapshot';
import type { SnapshotSession } from '../../web/vocal-core/vocal-core';
import { flush, setup, task } from './browser-worker-fixture';
import { liveWorker } from './live-worker-fixture';

function vowel(rate: number) {
  const period = rate / 200;
  return Float32Array.from({ length: rate }, (_, i) => 0.6 * ((i % period) / period) - 0.3);
}

const pcm = vowel(16_000);

for (const rate of [16_000, 48_000]) {
  test(`only fresh audio scores after lock, take changes and dropped previews at ${rate} Hz`, async (t) => {
    const { core } = await liveWorker();
    const { port1, port2 } = new MessageChannel();
    const session = new AbortController();
    t.after(() => session.abort());
    const replies: SnapshotReply[] = [];
    const engine = createVowelSnapshotEngine(
      () => port1,
      session.signal,
      (reply) => replies.push(reply)
    )!;
    await attachVowelSnapshot(port2, core());
    // Wait for worker replies even when the engine discards stale matches.
    const drain = (count = 1) =>
      new Promise<void>((resolve) => {
        const received = () => {
          if (--count > 0) return;
          port1.removeEventListener('message', received);
          resolve();
        };
        port1.addEventListener('message', received);
      });
    const match = async (samples: Float32Array, take: string) => {
      engine.feedPcm(samples, rate, take);
      await drain();
      const reply = replies.at(-1)!;
      assert.equal(reply.type, 'match');
      assert.equal(reply.take, take);
      return reply.reading;
    };
    const tone = vowel(rate);
    const silence = new Float32Array(rate / 50);
    engine.feedPcm(tone, rate, 'A');
    engine.finishCalibration();
    await drain(2);
    assert.equal(replies.at(-1)?.type, 'locked');
    assert.equal(await match(silence, 'A'), null);
    assert.ok((await match(tone, 'A'))?.shift_pct != null);
    assert.equal(await match(silence, 'B'), null);
    assert.ok((await match(tone, 'B'))?.shift_pct != null);

    for (let i = 0; i < MAX_PREVIEW_CHUNKS; i++)
      engine.feedPcm(tone.subarray(0, silence.length), rate, 'B');
    engine.feedPcm(silence, rate, 'B');
    await drain(MAX_PREVIEW_CHUNKS);
    assert.equal(replies.at(-1)?.type, 'gap');
    assert.equal(await match(silence, 'B'), null);
    assert.ok((await match(tone, 'B'))?.shift_pct != null);
  });
}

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

test('canceling a batch loses the locked baseline but allows immediate recalibration', async (t) => {
  const { core } = await liveWorker();
  const { runtime, workers } = setup();
  t.after(() => runtime.dispose());
  const replies: SnapshotReply[] = [];
  async function calibrate() {
    const session = new AbortController();
    t.after(() => session.abort());
    const result = new Promise<SnapshotReply>((resolve) => {
      const engine = createVowelSnapshotEngine(
        (signal, lost) => runtime.openVowelSnapshot(signal, lost),
        session.signal,
        (reply) => {
          if (reply.type === 'progress') return;
          replies.push(reply);
          if (reply.type === 'error') session.abort();
          resolve(reply);
        }
      )!;
      engine.feedPcm(pcm, 16_000, 'take');
      engine.finishCalibration();
    });
    await attachVowelSnapshot(workers.at(-1)!.messages[0].port, core());
    assert.equal((await result).type, 'locked');
  }
  await calibrate();
  const batch = runtime.analyze(task('upload'));
  await flush();
  runtime.cancel('upload');
  await assert.rejects(batch, { code: 'CANCELLED' });
  assert.deepEqual(replies.slice(1), [{ type: 'error', reason: 'restarted' }]);
  await calibrate();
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

test('a malformed core result makes the snapshot unavailable instead of reaching the page', async () => {
  const progress = { mode: 'calibrating', calibration_frames: 1, match: null };
  const cases: Array<[update: unknown, summary: unknown]> = [
    [null, {}],
    [{ mode: 'lost', calibration_frames: 0, match: null }, {}],
    [{ mode: 'calibrating', match: null }, {}],
    [{ mode: 'tracking', calibration_frames: 0, match: { shift_pct: '3' } }, {}],
    [progress, null],
    [progress, { frame_count: 50 }],
  ];
  for (const [update, summary] of cases) {
    const { port1, port2 } = new MessageChannel();
    let freed = 0;
    const session: SnapshotSession = {
      startCalibration() {},
      clear() {},
      resetInput() {},
      acceptSamples: () => JSON.stringify(update),
      finishCalibration: () => JSON.stringify(summary),
      free: () => void freed++,
    };
    await attachVowelSnapshot(port2, Promise.resolve({ createSnapshotSession: () => session }));
    const replies: SnapshotReply[] = [];
    const ended = new Promise<void>((resolve) => {
      port1.onmessage = ({ data }: MessageEvent<SnapshotReply>) => {
        replies.push(data);
        if (data.type !== 'progress') resolve();
      };
    });
    port1.postMessage({ type: 'feed', samples: pcm, sampleRate: 16_000, take: 'A', segment: 0 });
    port1.postMessage({ type: 'lock' });
    await ended;
    port1.close();
    assert.deepEqual(replies.at(-1), { type: 'error', reason: 'unavailable' });
    assert.equal(freed, 1);
  }
});
