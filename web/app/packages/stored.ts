// The package caches in Cache Storage: where a package's manifest and assets are stored, and what
// the stored packages hold.
import { packageBase, packageCache, PACKAGE_CACHE_PREFIX } from './cache';
import { holdLock } from '../shared/web-locks';
import type { PackageEnvironment } from './environment';
import { parseRuntimeManifest, verifyAsset, type Asset } from './manifest';

export function sameBytes(left: Uint8Array, right: Uint8Array): boolean {
  return left.byteLength === right.byteLength && left.every((value, index) => value === right[index]);
}

/** True when `text` is an acoustic runtime's manifest: false for a model package's, or for a copy that storage damaged. */
function isRuntimeManifest(text: string): boolean {
  try {
    parseRuntimeManifest(JSON.parse(text));
    return true;
  } catch {
    return false;
  }
}

export class StoredPackages {
  constructor(private readonly environment: Pick<PackageEnvironment, 'caches' | 'locks' | 'origin'>) {}

  lockName(id: string): string { return `vocal-package:${id}`; }

  /** Where a finished installation stores its manifest. The manifest is written last. */
  manifestUrl(id: string): string { return new URL('manifest.json', packageBase(id, this.environment.origin)).href; }

  /**
   * Where an unfinished download stores the manifest it is downloading. A query keeps the key
   * apart from asset paths, which cannot contain '?'.
   */
  partialManifestUrl(id: string): string { return `${this.manifestUrl(id)}?installing`; }

  /** The identities of every package cache, finished or not. */
  async ids(): Promise<string[]> {
    return (await this.environment.caches.keys())
      .filter(name => name.startsWith(PACKAGE_CACHE_PREFIX))
      .map(name => decodeURIComponent(name.slice(PACKAGE_CACHE_PREFIX.length)));
  }

  /**
   * The package cache when it holds an unfinished download of these manifest bytes, otherwise
   * null. A finished installation reaches `install`'s download only when it is damaged or has
   * another manifest, so it is never resumed.
   */
  async resumable(id: string, manifestBytes: Uint8Array): Promise<Cache | null> {
    const name = packageCache(id);
    if (!(await this.environment.caches.has(name))) return null;
    const cache = await this.environment.caches.open(name);
    if (await cache.match(this.manifestUrl(id))) return null;
    const stored = await cache.match(this.partialManifestUrl(id));
    return stored !== undefined && sameBytes(new Uint8Array(await stored.arrayBuffer()), manifestBytes) ? cache : null;
  }

  /** The assets that `cache` holds no verified copy of. */
  async missingAssets(id: string, cache: Cache, assets: Asset[]): Promise<Asset[]> {
    const missing: Asset[] = [];
    for (const asset of assets) {
      const stored = await cache.match(new URL(asset.path, this.manifestUrl(id)));
      const intact = stored !== undefined && await verifyAsset(new Uint8Array(await stored.arrayBuffer()), asset).then(() => true, () => false);
      if (!intact) missing.push(asset);
    }
    return missing;
  }

  /**
   * A verified copy of `asset` that a package other than `id` stores at the same path, or null.
   * A release whose Pyodide and Parselmouth files are unchanged then downloads only its
   * application bundle. A package that an installation holds is skipped rather than waited for,
   * so two installations never wait on each other, and the shared lock keeps a removal from
   * running under the read.
   */
  async copyOf(id: string, asset: Asset): Promise<Uint8Array | null> {
    for (const other of await this.ids()) {
      if (other === id) continue;
      const release = await holdLock(this.environment.locks, this.lockName(other), { mode: 'shared', ifAvailable: true });
      if (!release) continue;
      try {
        const name = packageCache(other);
        if (!(await this.environment.caches.has(name))) continue;
        const stored = await (await this.environment.caches.open(name)).match(new URL(asset.path, this.manifestUrl(other)));
        const data = stored ? new Uint8Array(await stored.arrayBuffer()) : null;
        if (data && await verifyAsset(data, asset).then(() => true, () => false)) return data;
      } finally {
        await release();
      }
    }
    return null;
  }

  /** True when an acoustic runtime other than `id` is stored, installed or partly downloaded. */
  async holdsOtherRuntime(id: string): Promise<boolean> {
    for (const other of await this.ids()) {
      if (other === id) continue;
      const cache = await this.environment.caches.open(packageCache(other));
      const stored = await cache.match(this.manifestUrl(other)) ?? await cache.match(this.partialManifestUrl(other));
      if (stored && isRuntimeManifest(await stored.text())) return true;
    }
    return false;
  }

  /** Acoustic runtimes whose download failed or is still running. */
  async unfinishedRuntimes(): Promise<string[]> {
    const ids: string[] = [];
    for (const id of await this.ids()) {
      const cache = await this.environment.caches.open(packageCache(id));
      if (await cache.match(this.manifestUrl(id))) continue;
      const stored = await cache.match(this.partialManifestUrl(id));
      if (stored && isRuntimeManifest(await stored.text())) ids.push(id);
    }
    return ids;
  }
}
