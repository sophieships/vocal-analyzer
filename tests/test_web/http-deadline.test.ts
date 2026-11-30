import assert from 'node:assert/strict';
import test, { type TestContext } from 'node:test';
import { createHttpApplication } from '../../web/app/application/http';
import { httpEnvironment } from './http-environment-fixture';

function mockDeadline(t: TestContext, name = 'TimeoutError') {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  t.mock.method(AbortSignal, 'timeout', (ms: number) => {
    const timeout = new AbortController();
    setTimeout(() => timeout.abort(new DOMException('Deadline elapsed', name)), ms);
    return timeout.signal;
  });
}

const stalledFetch: typeof fetch = (_input, init) =>
  new Promise((_resolve, reject) => {
    const signal = init?.signal;
    signal?.addEventListener('abort', () => reject(signal.reason), { once: true });
  });

test('a request that never receives headers fails with TIMEOUT at the deadline', async (t) => {
  mockDeadline(t);
  const app = createHttpApplication(httpEnvironment(stalledFetch));
  let settled = false;
  const pending = app.getConfig().finally(() => {
    settled = true;
  });
  const failure = assert.rejects(pending, { code: 'TIMEOUT' });

  t.mock.timers.tick(29_999);
  await new Promise(setImmediate);
  assert.equal(settled, false);
  t.mock.timers.tick(1);
  await failure;
});

test('the deadline still applies while reading a response body', async (t) => {
  mockDeadline(t);
  const app = createHttpApplication(
    httpEnvironment(
      async (_input, init) =>
        new Response(
          new ReadableStream({
            start(controller) {
              init?.signal?.addEventListener('abort', () =>
                controller.error(new DOMException('Body aborted', 'AbortError'))
              );
            },
          })
        )
    )
  );
  const failure = assert.rejects(app.getConfig(), { code: 'TIMEOUT' });
  await new Promise(setImmediate);
  t.mock.timers.tick(30_000);
  await failure;
});

test('a deadline with an AbortError reason still reports TIMEOUT', async (t) => {
  mockDeadline(t, 'AbortError');
  const app = createHttpApplication(httpEnvironment(stalledFetch));
  const failure = assert.rejects(app.getConfig(), { code: 'TIMEOUT' });
  t.mock.timers.tick(30_000);
  await failure;
});

test('without AbortSignal.any, a caller abort before the deadline still reports AbortError', async (t) => {
  const any = Object.getOwnPropertyDescriptor(AbortSignal, 'any')!;
  Reflect.deleteProperty(AbortSignal, 'any');
  t.after(() => {
    Object.defineProperty(AbortSignal, 'any', any);
  });
  mockDeadline(t);
  const app = createHttpApplication(httpEnvironment(stalledFetch));
  const caller = new AbortController();
  const failure = assert.rejects(app.sessionAudio('take', caller.signal), { name: 'AbortError' });

  caller.abort();
  t.mock.timers.tick(30_000);
  await failure;
});

test('a caller signal that stays active still gets TIMEOUT at the deadline', async (t) => {
  mockDeadline(t);
  const app = createHttpApplication(httpEnvironment(stalledFetch));
  const caller = new AbortController();
  let settled = false;
  const pending = app.sessionAudio('take', caller.signal).finally(() => {
    settled = true;
  });
  const failure = assert.rejects(pending, { code: 'TIMEOUT' });

  t.mock.timers.tick(29_999);
  await new Promise(setImmediate);
  assert.equal(settled, false);
  t.mock.timers.tick(1);
  await failure;
  assert.equal(caller.signal.aborted, false);
});

function delayedFetch(payload: unknown): typeof fetch {
  return (_input, init) =>
    new Promise((resolve, reject) => {
      const signal = init?.signal;
      signal?.addEventListener('abort', () => reject(signal.reason), { once: true });
      setTimeout(() => resolve(Response.json(payload)), 31_000);
    });
}

test('an audio upload can finish after the request deadline', async (t) => {
  mockDeadline(t);
  const app = createHttpApplication(httpEnvironment(delayedFetch({ job_id: 'saved' })));
  const accepted = assert.doesNotReject(app.startAnalysis(new File(['RIFF'], 'voice.wav'), {}));
  t.mock.timers.tick(31_000);
  await accepted;
});

test('Progress can read speaker similarity after the request deadline', async (t) => {
  mockDeadline(t);
  const app = createHttpApplication(
    httpEnvironment(delayedFetch({ points: [], reference: null, unavailable_session_count: 2 }))
  );
  const loaded = assert.doesNotReject(app.similarityTrajectory());
  t.mock.timers.tick(31_000);
  await loaded;
});

test('re-analysis can acknowledge its job after the request deadline', async (t) => {
  mockDeadline(t);
  const app = createHttpApplication(httpEnvironment(delayedFetch({ job_id: 'rerun' })));
  const accepted = assert.doesNotReject(app.rerunSession('take', {}));
  t.mock.timers.tick(31_000);
  await accepted;
});
