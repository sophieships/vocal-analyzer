import assert from 'node:assert/strict';

/** In-memory Web Locks shared by every store or installer given the same instance, as tabs of one origin share `navigator.locks`. */
export function memoryLocks(): LockManager {
  const held = new Map<string, { mode: LockMode; count: number }>();
  return {
    async request(name: string, options: LockOptions, callback: (lock: Lock | null) => unknown) {
      const mode = options.mode ?? 'exclusive';
      const current = held.get(name);
      const conflict = !!current && (mode === 'exclusive' || current.mode === 'exclusive');
      if (conflict && options.ifAvailable) return callback(null);
      assert.ok(!conflict, 'Test must not wait for a lock that is already held');
      held.set(name, { mode, count: (current?.count ?? 0) + 1 });
      try { return await callback({ name, mode }); }
      finally {
        const count = held.get(name)!.count - 1;
        if (count) held.set(name, { mode, count }); else held.delete(name);
      }
    },
    async query() { return { held: [...held].map(([name, { mode }]) => ({ name, mode })), pending: [] }; },
  } as unknown as LockManager;
}
