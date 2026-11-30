export function memoryCacheStorage(): CacheStorage {
  const stores = new Map<string, Map<string, Response>>();
  const key = (input: RequestInfo | URL) =>
    typeof input === 'object' && 'url' in input ? input.url : String(input);
  return {
    has: async (name: string) => stores.has(name),
    keys: async () => [...stores.keys()],
    delete: async (name: string) => stores.delete(name),
    open: async (name: string) => {
      if (!stores.has(name)) stores.set(name, new Map());
      const entries = stores.get(name)!;
      return {
        put: async (input: RequestInfo | URL, response: Response) => {
          entries.set(key(input), response.clone());
        },
        match: async (input: RequestInfo | URL) => entries.get(key(input))?.clone(),
        delete: async (input: RequestInfo | URL) => entries.delete(key(input)),
      };
    },
  } as unknown as CacheStorage;
}
