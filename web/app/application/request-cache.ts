interface Entry {
  promise: Promise<unknown>;
  until: number | null;
}

export function createRequestCache() {
  const entries = new Map<string, Entry>();

  function read(key: string, load: () => Promise<unknown>, ttlMs = 0): Promise<unknown> {
    const existing = entries.get(key);
    if (existing && (existing.until === null || Date.now() < existing.until)) {
      return existing.promise;
    }
    const promise = load();
    const entry: Entry = { promise, until: null };
    entries.set(key, entry);
    promise.then(
      () => {
        if (entries.get(key) !== entry) return;
        if (ttlMs > 0) entry.until = Date.now() + ttlMs;
        else entries.delete(key);
      },
      () => {
        if (entries.get(key) === entry) entries.delete(key);
      }
    );
    return promise;
  }

  return {
    read,
    invalidate: (key: string) => {
      entries.delete(key);
    },
    clear: () => {
      entries.clear();
    },
  };
}
