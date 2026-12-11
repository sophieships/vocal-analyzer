import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import fc from 'fast-check';
import '../web_golden/worker-url.mjs';
import type { ApplicationOperations } from '../../web/app/application/operations';
import type { Effects } from '../../web/app/shared/machine';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))(
  'jsdom'
);
const { window } = new JSDOM('<body></body>', { url: 'http://localhost/' });
Object.assign(globalThis, { window, document: window.document });

type Answer = 'accepted' | 'refused' | 'http' | 'unreachable';
type Op = { type: 'change'; key: string } | { type: 'answer'; pick: number; answer: Answer };

const SHOWN: Record<Answer, string> = {
  accepted: 'Key accepted and saved on this device.',
  refused: 'This server refused that key. Check it and paste it again.',
  http: "Saved on this device, but it couldn't be verified (HTTP 500).",
  unreachable: "Saved on this device, but the server couldn't be reached to verify it.",
};

const op: fc.Arbitrary<Op> = fc.oneof(
  fc.record({
    type: fc.constant('change' as const),
    key: fc.constantFrom('', '  ', 'alpha', 'beta'),
  }),
  fc.record({
    type: fc.constant('answer' as const),
    pick: fc.nat(),
    answer: fc.constantFrom<Answer>('accepted', 'refused', 'http', 'unreachable'),
  })
);

test("after any interleaving of key changes and reordered answers, the status shows the newest key's answer", async () => {
  const { installApplication } = await import('../../web/app/application/bootstrap');
  const { ApplicationError } = await import('../../web/app/application/contracts');
  const { getKey, setKey } = await import('../../web/app/shared/auth-fetch');
  const { accessKeyRow } = await import('../../web/app/settings-access-key');
  const settle = (answer: Answer, ok: () => void, fail: (error: unknown) => void) => {
    if (answer === 'accepted') ok();
    else if (answer === 'refused') fail(new ApplicationError('UNAUTHORIZED', 'refused', 401));
    else if (answer === 'http') fail(new ApplicationError('SERVER_ERROR', 'failed', 500));
    else fail(new TypeError('Failed to fetch'));
  };
  const flush = () => new Promise((done) => setTimeout(done, 0));

  await fc.assert(
    fc.asyncProperty(fc.array(op, { maxLength: 12 }), async (ops) => {
      setKey(window, null);
      // Every check the row starts, with the key stored when it started and its answer once given.
      const calls: {
        key: string | null;
        answer: Answer | null;
        ok: () => void;
        fail: (error: unknown) => void;
      }[] = [];
      const operations = {
        checkAuth: () =>
          new Promise((ok, fail) => {
            calls.push({ key: getKey(window), answer: null, ok: () => ok({ ok: true }), fail });
          }),
      } satisfies Pick<ApplicationOperations, 'checkAuth'>;
      installApplication(operations as ApplicationOperations);
      const row = accessKeyRow(() => {});
      let newest: string | null = null;
      for (const step of ops) {
        if (step.type === 'change') {
          newest = step.key;
          row.input.value = step.key;
          row.input.dispatchEvent(new window.Event('change'));
        } else {
          const open = calls.filter((call) => call.answer === null);
          if (!open.length) continue;
          const call = open[step.pick % open.length];
          call.answer = step.answer;
          settle(step.answer, call.ok, call.fail);
        }
        await flush();
        if (newest === null) continue;
        const key: string | null = newest.trim() || null;
        assert.equal(getKey(window), key);
        if (key === null) {
          assert.equal(row.status.textContent, 'Cleared on this device.');
          continue;
        }
        const last = calls.at(-1);
        assert.equal(last?.key, key, 'a check runs for the newest key');
        assert.equal(
          row.status.textContent,
          last!.answer ? SHOWN[last!.answer] : 'Checking the key…'
        );
      }
    }),
    { numRuns: 300 }
  );
});

// A light that is off, or on at a brightness. `go` moves it; changing brightness while on is the
// same state with new data.
type Light = { kind: 'off' } | { kind: 'on'; level: number };
type LightEvent = { type: 'go'; to: Light } | { type: 'noop' };

async function light(enter: (state: Light, effects: Effects<LightEvent>) => void) {
  const { createMachine } = await import('../../web/app/shared/machine');
  return createMachine<Light, LightEvent>({
    initial: { kind: 'off' },
    step: (state, event) => (event.type === 'go' ? event.to : state),
    scopes: (state) => [state.kind],
    enter: (state, _scope, effects) => enter(state, effects),
  });
}

test('a result dispatched by a state that was left is dropped', async () => {
  let late: ((event: LightEvent) => void) | null = null;
  const machine = await light((state, { dispatch }) => {
    if (state.kind === 'on') late = dispatch;
  });
  machine.dispatch({ type: 'go', to: { kind: 'on', level: 1 } });
  machine.dispatch({ type: 'go', to: { kind: 'off' } });
  late!({ type: 'go', to: { kind: 'on', level: 9 } });
  assert.deepEqual(machine.get(), { kind: 'off' });
});

test('leaving a state aborts its signal, and entering it again gives a new one', async () => {
  const signals: AbortSignal[] = [];
  const machine = await light((state, { signal }) => {
    if (state.kind === 'on') signals.push(signal);
  });
  machine.dispatch({ type: 'go', to: { kind: 'on', level: 1 } });
  assert.equal(signals[0].aborted, false);
  machine.dispatch({ type: 'go', to: { kind: 'off' } });
  assert.equal(signals[0].aborted, true);
  machine.dispatch({ type: 'go', to: { kind: 'on', level: 1 } });
  assert.equal(signals.length, 2);
  assert.equal(signals[1].aborted, false);
});

test('an event dispatched inside enter runs after the transition and its listeners', async () => {
  const seen: string[] = [];
  const machine = await light((state, { dispatch }) => {
    seen.push('enter ' + state.kind);
    if (state.kind === 'on') dispatch({ type: 'go', to: { kind: 'off' } });
  });
  machine.subscribe((state) => {
    seen.push('listener ' + state.kind);
  });
  machine.dispatch({ type: 'go', to: { kind: 'on', level: 1 } });
  assert.deepEqual(seen, ['enter off', 'enter on', 'listener on', 'enter off', 'listener off']);
  assert.deepEqual(machine.get(), { kind: 'off' });
});

test('new data for the same state notifies listeners and keeps its effects running', async () => {
  const signals: AbortSignal[] = [];
  const levels: number[] = [];
  const machine = await light((state, { signal }) => {
    if (state.kind === 'on') signals.push(signal);
  });
  machine.subscribe((state) => {
    if (state.kind === 'on') levels.push(state.level);
  });
  machine.dispatch({ type: 'go', to: { kind: 'on', level: 1 } });
  machine.dispatch({ type: 'go', to: { kind: 'on', level: 2 } });
  assert.deepEqual(levels, [1, 2]);
  assert.equal(signals.length, 1);
  assert.equal(signals[0].aborted, false);
});

test('an event that changes nothing notifies no listener', async () => {
  const seen: Light[] = [];
  const machine = await light(() => {});
  machine.subscribe((state) => {
    seen.push(state);
  });
  machine.dispatch({ type: 'noop' });
  assert.deepEqual(seen, []);
});

// A lamp that is off, or on and maybe blinking: blinking is a scope inside on.
type Lamp = { kind: 'off' } | { kind: 'on'; blink: boolean };

test('a state keeps the outer scopes it shares with the one before and leaves the inner ones innermost first', async () => {
  const { createMachine } = await import('../../web/app/shared/machine');
  const seen: string[] = [];
  const machine = createMachine<Lamp, Lamp>({
    initial: { kind: 'off' },
    step: (_state, next) => next,
    scopes: (state) => (state.kind === 'on' ? ['on', ...(state.blink ? ['blink'] : [])] : ['off']),
    enter(_state, scope, { signal }) {
      seen.push('enter ' + scope);
      signal.addEventListener('abort', () => {
        seen.push('leave ' + scope);
      });
    },
  });
  machine.dispatch({ kind: 'on', blink: false });
  machine.dispatch({ kind: 'on', blink: true });
  machine.dispatch({ kind: 'on', blink: false });
  machine.dispatch({ kind: 'on', blink: true });
  machine.dispatch({ kind: 'off' });
  assert.deepEqual(seen, [
    'enter off',
    'leave off',
    'enter on',
    'enter blink',
    'leave blink',
    'enter blink',
    'leave blink',
    'leave on',
    'enter off',
  ]);
});
