// One Save's follow to its card (ADR 0011): generated sequences of queue events, reads answering
// in any order, Retry, Dismiss, the press of Start and a newer Save, against the Save's machine.
import assert from 'node:assert/strict';
import test from 'node:test';
import fc from 'fast-check';
import type { Contracts } from '../../web/app/application/contracts';
import type { SavedEvent, SavedState } from '../../web/app/practice/saved-take-machine';

// `answer`: the `read`-th read started so far (counted from the first, wrapping) answers, even
// when its scope has ended; `audio`: whether the session it reads has audio.
type Op = SavedEvent | { type: 'answer'; read: number; ok: boolean; audio: boolean };

const op: fc.Arbitrary<Op> = fc.oneof(
  fc.constantFrom<Op>(
    { type: 'checking' },
    { type: 'done' },
    { type: 'retry' },
    { type: 'dismiss' },
    { type: 'replaced' },
    { type: 'waits', waits: true },
    { type: 'waits', waits: false },
    { type: 'away', away: true },
    { type: 'away', away: false }
  ),
  fc.record({
    type: fc.constant('progress' as const),
    phase: fc.constantFrom('queued', 'transcribing', 'analyzing'),
    fraction: fc.double({ min: 0, max: 1, noNaN: true }),
  }),
  fc.record({
    type: fc.constant('ended' as const),
    outcome: fc.constantFrom('failed' as const, 'unchecked' as const, 'gone' as const),
  }),
  fc.record({
    type: fc.constant('answer' as const),
    read: fc.nat(5),
    ok: fc.boolean(),
    audio: fc.boolean(),
  })
);

const onPage = (s: SavedState) => s.kind !== 'hidden' && (s.kind !== 'analyzing' || s.shown);

test('a result reaches only the read that asked for it, the audio is held only while its card shows in Practice, and nothing shows after Dismiss, Start or a newer Save', async () => {
  const { createSavedTakeMachine } = await import('../../web/app/practice/saved-take-machine');
  fc.assert(
    fc.property(fc.array(op, { maxLength: 40 }), (ops) => {
      const follows: AbortSignal[] = [];
      const audios: AbortSignal[] = [];
      const reads: { signal: AbortSignal; dispatch(event: SavedEvent): void }[] = [];
      const machine = createSavedTakeMachine((_state, scope, { signal, dispatch }) => {
        if (scope === 'follow') follows.push(signal);
        else if (scope === 'audio') audios.push(signal);
        else reads.push({ signal, dispatch });
      });
      let left = false;
      let replaced = false;
      // Whether Practice is not the page shown, as the read's effect samples it.
      let away = false;
      // The read whose answer the card shows, by its index, and whether its session has audio.
      let shownRead: number | null = null;
      let shownAudio = false;
      for (const event of ops) {
        const before = machine.get();
        if (event.type === 'answer') {
          if (reads.length === 0) continue;
          const index = event.read % reads.length;
          const read = reads[index];
          const session = { id: 'read-' + index, has_audio: event.audio } as Contracts['Session'];
          const ended = read.signal.aborted;
          read.dispatch(event.ok ? { type: 'read', session, away } : { type: 'unread' });
          if (ended) assert.equal(machine.get(), before, 'an ended read changed the state');
          else if (event.ok) {
            shownRead = index;
            shownAudio = event.audio;
          }
        } else {
          machine.dispatch(event);
          if (event.type === 'dismiss') left = true;
          if (event.type === 'replaced') {
            left = true;
            replaced = true;
          }
          if (event.type === 'away') away = event.away;
        }
        const state = machine.get();
        const live = (signals: AbortSignal[]) => signals.filter((signal) => !signal.aborted).length;
        assert.equal(
          live(follows),
          state.kind === 'analyzing' ? 1 : 0,
          `live follows in ${state.kind}`
        );
        assert.equal(
          live(reads.map((r) => r.signal)),
          state.kind === 'reading' || (state.kind === 'unread' && state.retrying) ? 1 : 0,
          `live reads in ${JSON.stringify(state)}`
        );
        assert.equal(
          live(audios),
          state.kind === 'card' && shownAudio && !away ? 1 : 0,
          `live audio in ${JSON.stringify(state)}, away ${away}`
        );
        if (left)
          assert.equal(onPage(state), false, `on the page after leaving: ${JSON.stringify(state)}`);
        if (replaced) assert.deepEqual(state, { kind: 'hidden' });
        if (state.kind === 'card') {
          assert.equal(state.session.id, 'read-' + shownRead);
          assert.equal(state.away, away);
        }
      }
    }),
    { numRuns: 2000 }
  );
});

test("leaving Practice ends the card's audio, and showing it again starts a new one", async () => {
  const { createSavedTakeMachine } = await import('../../web/app/practice/saved-take-machine');
  const audios: AbortSignal[] = [];
  let read: ((event: SavedEvent) => void) | null = null;
  const machine = createSavedTakeMachine((_state, scope, { signal, dispatch }) => {
    if (scope === 'audio') audios.push(signal);
    if (scope === 'read') read = dispatch;
  });
  machine.dispatch({ type: 'done' });
  const session = { id: 'job-7', has_audio: true } as Contracts['Session'];
  read!({ type: 'read', session, away: false });
  machine.dispatch({ type: 'away', away: true });
  assert.deepEqual(machine.get(), { kind: 'card', session, away: true });
  machine.dispatch({ type: 'away', away: false });
  assert.deepEqual(
    audios.map((signal) => signal.aborted),
    [true, false]
  );
  machine.dispatch({ type: 'dismiss' });
  assert.deepEqual(
    audios.map((signal) => signal.aborted),
    [true, true]
  );
});

test('a Save reads its take once, and Retry after a failed read fills the card', async () => {
  const { createSavedTakeMachine } = await import('../../web/app/practice/saved-take-machine');
  const reads: ((event: SavedEvent) => void)[] = [];
  const machine = createSavedTakeMachine((_state, scope, { dispatch }) => {
    if (scope === 'read') reads.push(dispatch);
  });
  machine.dispatch({ type: 'progress', phase: 'transcribing', fraction: 0.35 });
  assert.deepEqual(machine.get(), {
    kind: 'analyzing',
    shown: true,
    waits: false,
    phase: 'transcribing',
    fraction: 0.35,
    checking: false,
  });
  machine.dispatch({ type: 'done' });
  machine.dispatch({ type: 'done' });
  assert.equal(reads.length, 1);
  reads[0]({ type: 'unread' });
  assert.deepEqual(machine.get(), { kind: 'unread', retrying: false });
  machine.dispatch({ type: 'retry' });
  machine.dispatch({ type: 'retry' });
  assert.equal(reads.length, 2);
  const session = { id: 'job-7' } as Contracts['Session'];
  reads[1]({ type: 'read', session, away: false });
  assert.deepEqual(machine.get(), { kind: 'card', session, away: false });
});

test('an analysis dismissed while it runs is followed to its end without a notice', async () => {
  const { createSavedTakeMachine } = await import('../../web/app/practice/saved-take-machine');
  const machine = createSavedTakeMachine(() => {});
  machine.dispatch({ type: 'waits', waits: true });
  machine.dispatch({ type: 'dismiss' });
  assert.deepEqual(machine.get(), {
    kind: 'analyzing',
    shown: false,
    waits: true,
    phase: 'queued',
    fraction: 0,
    checking: false,
  });
  machine.dispatch({ type: 'done' });
  assert.deepEqual(machine.get(), { kind: 'hidden' });
});
