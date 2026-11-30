// What the package installer needs from the browser: storage, locks, the origin, and the
// capabilities a package can require.
export interface PackageEnvironment {
  caches: CacheStorage;
  locks: LockManager;
  origin: string;
  estimate: () => Promise<StorageEstimate>;
  capabilities: ReadonlySet<string>;
  /** Carries package changes between the application's tabs. */
  channel: BroadcastChannel | null;
}

export function browserPackageEnvironment(): PackageEnvironment {
  const capabilities = new Set([
    'cache-storage',
    'crypto-subtle',
    'worker',
    'webassembly',
    'web-locks',
  ]);
  if (typeof WebAssembly === 'undefined') capabilities.delete('webassembly');
  if (
    typeof WebAssembly !== 'undefined' &&
    WebAssembly.validate(
      new Uint8Array([
        0, 97, 115, 109, 1, 0, 0, 0, 1, 5, 1, 96, 0, 1, 123, 3, 2, 1, 0, 10, 10, 1, 8, 0, 65, 0,
        253, 15, 253, 98, 11,
      ])
    )
  )
    capabilities.add('wasm-simd');
  if (typeof Worker === 'undefined') capabilities.delete('worker');
  if (!globalThis.crypto?.subtle) capabilities.delete('crypto-subtle');
  if (!globalThis.caches) capabilities.delete('cache-storage');
  if (!navigator.locks) capabilities.delete('web-locks');
  if ('gpu' in navigator) capabilities.add('webgpu');
  if (globalThis.crossOriginIsolated) capabilities.add('shared-array-buffer');
  return {
    caches,
    locks: navigator.locks,
    origin: location.origin,
    estimate: () => navigator.storage.estimate(),
    capabilities,
    channel: new BroadcastChannel('vocal-packages:changes'),
  };
}
