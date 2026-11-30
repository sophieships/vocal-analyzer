// The package installer's test environment and the model packages its tests serve.
import { createHash } from 'node:crypto';
import type { PackageEnvironment } from '../../web/app/packages/environment';
import type { ModelManifest } from '../../web/app/packages/manifest';
import { memoryCacheStorage } from './browser-cache-fixture';
import { memoryLocks } from './web-locks-fixture';

export function environment(
  quota = 1_000_000,
  shared: Partial<PackageEnvironment> = {}
): PackageEnvironment {
  return {
    origin: 'https://app.test',
    capabilities: new Set(['cache-storage', 'crypto-subtle', 'web-locks', 'webassembly', 'worker']),
    estimate: async () => ({ usage: 0, quota }),
    caches: memoryCacheStorage(),
    locks: memoryLocks(),
    channel: null,
    ...shared,
  };
}

export const contents = new TextEncoder().encode('verified model bytes');
export const manifest: ModelManifest = {
  schema_version: 1,
  kind: 'model',
  package_id: 'voice-model',
  version: '1',
  versions: { model: '1' },
  required_capabilities: ['webassembly'],
  assets: [
    {
      path: 'model.bin',
      sha256: createHash('sha256').update(contents).digest('hex'),
      size_bytes: contents.byteLength,
    },
  ],
};
export const remote = 'https://app.test/models/manifest.json';

/** A model package of four assets named a1.bin to a4.bin, each holding its own name. */
export function fourAssetModel(prefix = 'a') {
  const files = Object.fromEntries(
    [1, 2, 3, 4].map((index) => [
      `${prefix}${index}.bin`,
      new TextEncoder().encode(`${prefix}${index} bytes`),
    ])
  );
  const model: ModelManifest = {
    ...manifest,
    assets: Object.entries(files).map(([path, data]) => ({
      path,
      size_bytes: data.byteLength,
      sha256: createHash('sha256').update(data).digest('hex'),
    })),
  };
  return { model, files, sha256: createHash('sha256').update(JSON.stringify(model)).digest('hex') };
}

/** Serves `model`, records the asset paths it is asked for, and fails the requests `fails` names. */
export function serveModel(
  t: { after(fn: () => void): void },
  model: ModelManifest,
  files: Record<string, Uint8Array<ArrayBuffer>>
) {
  const original = globalThis.fetch;
  const fetched: string[] = [];
  const fails = new Set<string>();
  globalThis.fetch = async (input) => {
    const path = new URL(String(input)).pathname.split('/').at(-1)!;
    if (path === 'manifest.json') return new Response(JSON.stringify(model));
    fetched.push(path);
    if (fails.has(path)) throw new TypeError('Network connection lost');
    return new Response(files[path]);
  };
  t.after(() => {
    globalThis.fetch = original;
  });
  return { fetched, fails };
}
