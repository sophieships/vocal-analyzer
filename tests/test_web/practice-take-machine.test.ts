// One outcome per take (#1414): generated sequences of client reports, clicks and the save's limit
// against the take machine.
import assert from 'node:assert/strict';
import test from 'node:test';
import fc from 'fast-check';
import type { TakeEvent, TakeState } from '../../web/app/practice/take-machine';

type Op = TakeEvent | { type: 'fire' };

const op: fc.Arbitrary<Op> = fc.oneof(
  fc.constantFrom<Op>(
    { type: 'start' },
    { type: 'packet' },
    { type: 'hidden' },
    { type: 'fire' },
    { type: 'started', heard: false },
    { type: 'started', heard: true },
    { type: 'interrupted', interruption: { message: 'Live analysis stopped.', cause: 'failure' } },
    { type: 'decided', outcome: 'saved' },
    { type: 'decided', outcome: 'discarded' }
  ),
  fc.record({ type: fc.constantFrom('stop' as const, 'leave' as const), atMs: fc.nat(1000) }),
  fc.record({
    type: fc.constant('stopped' as const),
    jobId: fc.constantFrom(null, 'job-a', 'job-b'),
  }),
  fc.record({
    type: fc.constant('failed' as const),
    message: fc.constantFrom('Connection lost.', 'Microphone disconnected.'),
  })
);

// The machine's timers, so a test can see which are live and fire one.
function fakeTimers() {
  const live = new Map<number, () => void>();
  let next = 1;
  Object.assign(globalThis, {
    setTimeout: (callback: () => void) => {
      live.set(next, callback);
      return next++;
    },
    clearTimeout: (id: number) => {
      live.delete(id);
    },
    document: { visibilityState: 'visible' },
  });
  return {
    live,
    fire() {
      for (const [id, callback] of [...live]) {
        live.delete(id);
        callback();
      }
    },
  };
}

test('any sequence ends a take in at most one recap, holds the saved job and times only the save', async () => {
  const { createTakeMachine } = await import('../../web/app/practice/take-machine');
  const realSetTimeout = globalThis.setTimeout,
    realClearTimeout = globalThis.clearTimeout;
  try {
    fc.assert(
      fc.property(fc.array(op, { maxLength: 30 }), (ops) => {
        const timers = fakeTimers();
        const recaps: TakeState[] = [];
        const machine = createTakeMachine({ kind: 'idle' }, (state) => {
          if (state.kind === 'recap') recaps.push(state);
        });
        let heard = false,
          savedJob: string | null = null,
          lastRecap: TakeState | null = null;
        machine.subscribe((state) => {
          if (state.kind === 'recap') lastRecap = state;
        });
        // Every take ends: the person leaves and the save's limit passes.
        for (const event of [
          ...ops,
          { type: 'leave', atMs: 2000 } as const,
          { type: 'fire' } as const,
        ]) {
          const before = machine.get().kind;
          if (before === 'running' && (event.type === 'packet' || event.type === 'failed'))
            heard ||= event.type === 'packet';
          if (
            before === 'starting' &&
            event.type === 'started' &&
            event.heard &&
            !(machine.get() as { leaving?: boolean }).leaving
          )
            heard = true;
          if (
            ['running', 'stopping', 'recap'].includes(before) &&
            event.type === 'stopped' &&
            event.jobId &&
            savedJob === null
          )
            savedJob = event.jobId;
          if (event.type === 'fire') timers.fire();
          else machine.dispatch(event);
          const kind = machine.get().kind;
          assert.equal(timers.live.size, kind === 'stopping' ? 1 : 0, `live timers in ${kind}`);
        }
        assert.ok(recaps.length <= 1, `${recaps.length} recaps`);
        if (heard) assert.equal(recaps.length, 1);
        if (savedJob !== null)
          assert.equal((lastRecap as { heldJobId?: string | null } | null)?.heldJobId, savedJob);
      }),
      { numRuns: 2000 }
    );
  } finally {
    Object.assign(globalThis, { setTimeout: realSetTimeout, clearTimeout: realClearTimeout });
  }
});

test('a save that finishes after the limit gives its job to the open recap, and a decided recap ignores the next', async () => {
  const { createTakeMachine } = await import('../../web/app/practice/take-machine');
  const realSetTimeout = globalThis.setTimeout,
    realClearTimeout = globalThis.clearTimeout;
  try {
    const timers = fakeTimers();
    const machine = createTakeMachine({ kind: 'idle' }, () => {});
    for (const event of [
      { type: 'start' },
      { type: 'started', heard: true },
      { type: 'stop', atMs: 30000 },
    ] as const)
      machine.dispatch(event);
    timers.fire();
    assert.deepEqual(machine.get(), {
      kind: 'recap',
      stoppedAtMs: 30000,
      heldJobId: null,
      interruption: undefined,
      message: 'Final analysis did not finish. Check Recordings before recording again.',
    });
    machine.dispatch({ type: 'stopped', jobId: 'job-late' });
    assert.deepEqual(machine.get(), {
      kind: 'recap',
      stoppedAtMs: 30000,
      heldJobId: 'job-late',
      interruption: undefined,
      message: '',
      recording: undefined,
    });
    machine.dispatch({ type: 'decided', outcome: 'saved' });
    machine.dispatch({ type: 'stopped', jobId: 'job-other' });
    assert.deepEqual(machine.get(), { kind: 'closed', message: null });
  } finally {
    Object.assign(globalThis, { setTimeout: realSetTimeout, clearTimeout: realClearTimeout });
  }
});
