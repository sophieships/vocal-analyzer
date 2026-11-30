import { APP_CANCELED } from './cancellation';
/**
 * The runtime for an explicit lifecycle (ADR 0011, rules 1–3).
 *
 * - `step(state, event)` is pure and returns the next state. Returning the same object means the
 *   event changed nothing: no listener runs.
 * - `scopes(state)` names the state's effect scopes, outermost first. A transition keeps the
 *   scopes the two states share from the outermost in, and leaves and enters the rest. A state
 *   with new data has the same scopes, so its effects keep running and only listeners run.
 * - `enter(state, scope, effects)` starts one scope's async work, outer scopes first.
 *   `effects.signal` aborts when that scope is left, and `effects.dispatch` does nothing from then
 *   on, so a late result is dropped. Cleanup listens for the abort; inner scopes abort first.
 * - An event dispatched while a transition runs (from `enter` or a listener) waits in a queue and
 *   runs after it.
 *
 * `enter` runs for `initial` when the machine is created. `subscribe` returns an unsubscribe
 * function and does not call the listener with the current state.
 */
export interface Effects<E> {
  signal: AbortSignal;
  dispatch(this: void, event: E): void;
}

export function createMachine<S, E>(options: {
  initial: S;
  step(state: S, event: E): S;
  scopes(state: S): readonly string[];
  enter(state: S, scope: string, effects: Effects<E>): void;
}) {
  let state = options.initial;
  // The entered scopes, outermost first, each with the controller its effects listen to.
  let entered: { scope: string; controller: AbortController }[] = [];
  const queue: E[] = [];
  let running = false;
  const listeners = new Set<(state: S) => void>();

  function begin(from: number) {
    for (const scope of options.scopes(state).slice(from)) {
      const controller = new AbortController();
      const { signal } = controller;
      entered.push({ scope, controller });
      options.enter(state, scope, {
        signal,
        dispatch: (event) => {
          if (!signal.aborted) dispatch(event);
        },
      });
    }
  }
  function dispatch(event: E) {
    queue.push(event);
    if (running) return;
    running = true;
    try {
      while (queue.length) {
        const next = options.step(state, queue.shift()!);
        if (next === state) continue;
        const scopes = options.scopes(next);
        let kept = 0;
        while (kept < entered.length && entered[kept].scope === scopes[kept]) kept += 1;
        for (const left of entered.slice(kept).reverse()) left.controller.abort(APP_CANCELED);
        entered = entered.slice(0, kept);
        state = next;
        begin(kept);
        for (const listener of listeners) listener(state);
      }
    } finally {
      queue.length = 0;
      running = false;
    }
  }
  begin(0);
  return {
    get: () => state,
    dispatch,
    subscribe(listener: (state: S) => void) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
  };
}
