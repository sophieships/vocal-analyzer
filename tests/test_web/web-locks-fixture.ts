import assert from 'node:assert/strict';

/**
 * In-memory Web Locks shared by every store or installer given the same instance, as tabs of one
 * origin share `navigator.locks`. A request for a held lock waits only when it carries a signal, so
 * a test that would wait forever fails instead.
 */
export function memoryLocks(): LockManager {
  const held = new Map<string, { mode: LockMode; count: number }>();
  const waiting = new Map<string, (() => void)[]>();
  const conflicts = (name: string, mode: LockMode) => {
    const current = held.get(name);
    return !!current && (mode === 'exclusive' || current.mode === 'exclusive');
  };
  const wait = (name: string, signal: AbortSignal) =>
    new Promise<void>((resolve, reject) => {
      if (signal.aborted) {
        reject(signal.reason);
        return;
      }
      const queue = waiting.get(name) ?? [];
      waiting.set(name, queue);
      const abort = () => {
        queue.splice(queue.indexOf(grant), 1);
        reject(signal.reason);
      };
      const grant = () => {
        signal.removeEventListener('abort', abort);
        resolve();
      };
      queue.push(grant);
      signal.addEventListener('abort', abort, { once: true });
    });
  return {
    async request<T>(
      name: string,
      optionsOrCallback: LockOptions | LockGrantedCallback<T>,
      callback?: LockGrantedCallback<T>
    ): Promise<Awaited<T>> {
      const options = typeof optionsOrCallback === 'function' ? {} : optionsOrCallback;
      const grant = typeof optionsOrCallback === 'function' ? optionsOrCallback : callback;
      assert.ok(grant);
      const mode = options.mode ?? 'exclusive';
      while (conflicts(name, mode)) {
        if (options.ifAvailable) return await grant(null);
        assert.ok(options.signal, 'Test must not wait for a lock that is already held');
        await wait(name, options.signal);
      }
      held.set(name, { mode, count: (held.get(name)?.count ?? 0) + 1 });
      try {
        return await grant({ name, mode });
      } finally {
        const count = held.get(name)!.count - 1;
        if (count) held.set(name, { mode, count });
        else {
          held.delete(name);
          waiting.get(name)?.shift()?.();
        }
      }
    },
    async query() {
      return { held: [...held].map(([name, { mode }]) => ({ name, mode })), pending: [] };
    },
  };
}
