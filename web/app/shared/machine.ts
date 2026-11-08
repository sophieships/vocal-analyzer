/**
 * The runtime for an explicit lifecycle (ADR 0011, rules 1–3). The API is provisional: the
 * reading controller (#1401) may change it and update every caller in the same PR.
 *
 * - `step(state, event)` is pure and returns the next state. Returning the same object means the
 *   event changed nothing: no listener runs.
 * - `same(a, b)` says whether `b` is the state `a` with new data. Then listeners run but the
 *   state's effects keep running. Otherwise the machine leaves `a` and enters `b`.
 * - `enter(state, effects)` starts the state's async work. `effects.signal` aborts when the state
 *   is left, and `effects.dispatch` does nothing from then on, so a late result is dropped.
 *   Cleanup listens for the abort.
 * - An event dispatched while a transition runs (from `enter` or a listener) waits in a queue and
 *   runs after it.
 *
 * `enter` runs for `initial` when the machine is created. `subscribe` returns an unsubscribe
 * function and does not call the listener with the current state.
 */
export interface Effects<E> { signal: AbortSignal; dispatch(event: E): void }

export function createMachine<S, E>(options: {
  initial: S;
  step(state: S, event: E): S;
  same(a: S, b: S): boolean;
  enter(state: S, effects: Effects<E>): void;
}) {
  let state = options.initial;
  let controller = new AbortController();
  const queue: E[] = [];
  let running = false;
  const listeners = new Set<(state: S) => void>();

  function begin() {
    const { signal } = controller;
    options.enter(state, { signal, dispatch: event => { if (!signal.aborted) dispatch(event); } });
  }
  function dispatch(event: E) {
    queue.push(event);
    if (running) return;
    running = true;
    try {
      while (queue.length) {
        const next = options.step(state, queue.shift()!);
        if (next === state) continue;
        const reenter = !options.same(state, next);
        state = next;
        if (reenter) { controller.abort(); controller = new AbortController(); begin(); }
        for (const listener of listeners) listener(state);
      }
    } finally {
      queue.length = 0;
      running = false;
    }
  }
  begin();
  return {
    get: () => state,
    dispatch,
    subscribe(listener: (state: S) => void) { listeners.add(listener); return () => { listeners.delete(listener); }; },
  };
}
