// The package caches in Cache Storage: where a package's manifest and assets are stored, and what
// the stored packages hold.
import { packageBase, packageCache, PACKAGE_CACHE_PREFIX } from './cache';
import { holdLock } from '../shared/web-locks';
import type { PackageEnvironment } from './environment';
import { parseRuntimeManifest, verifyAsset, type Asset } from './manifest';

export function sameBytes(left: Uint8Array, right: Uint8Array): boolean {
  return (
    left.byteLength === right.byteLength && left.every((value, index) => value === right[index])
  );
}

/** True when `stored` is an acoustic runtime's manifest: false for a model package's, or for a copy that storage damaged. */
async function isRuntimeManifest(stored: Response): Promise<boolean> {
  try {
    parseRuntimeManifest(JSON.parse(await stored.text()));
    return true;
  } catch {
    return false;
  }
}

export class StoredPackages {
  constructor(
    private readonly environment: Pick<PackageEnvironment, 'caches' | 'locks' | 'origin'>
  ) {}

  lockName(id: string): string {
    return `vocal-package:${id}`;
  }

  /** Where a finished installation stores its manifest. The manifest is written last. */
  manifestUrl(id: string): string {
    return new URL('manifest.json', packageBase(id, this.environment.origin)).href;
  }

  /**
   * Where an unfinished download stores the manifest it is downloading. A query keeps the key
   * apart from asset paths, which cannot contain '?'.
   */
  partialManifestUrl(id: string): string {
    return `${this.manifestUrl(id)}?installing`;
  }

  /** The identities of every package cache, finished or not. */
  async ids(): Promise<string[]> {
    return (await this.environment.caches.keys())
      .filter((name) => name.startsWith(PACKAGE_CACHE_PREFIX))
      .map((name) => decodeURIComponent(name.slice(PACKAGE_CACHE_PREFIX.length)));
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
    return stored !== undefined &&
      sameBytes(new Uint8Array(await stored.arrayBuffer()), manifestBytes)
      ? cache
      : null;
  }

  /** The assets that `cache` holds no verified copy of. */
  async missingAssets(id: string, cache: Cache, assets: Asset[]): Promise<Asset[]> {
    const missing: Asset[] = [];
    for (const asset of assets) {
      const stored = await cache.match(new URL(asset.path, this.manifestUrl(id)));
      const intact =
        stored !== undefined &&
        (await verifyAsset(new Uint8Array(await stored.arrayBuffer()), asset).then(
          () => true,
          () => false
        ));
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
      const data = await this.readOther(other, async (cache) => {
        const stored = await cache.match(new URL(asset.path, this.manifestUrl(other)));
        return stored ? new Uint8Array(await stored.arrayBuffer()) : null;
      });
      if (
        data &&
        (await verifyAsset(data, asset).then(
          () => true,
          () => false
        ))
      )
        return data;
    }
    return null;
  }

  /** True when an acoustic runtime other than `id` finished installing. */
  async holdsOtherRuntime(id: string): Promise<boolean> {
    for (const other of await this.ids()) {
      if (other === id) continue;
      const runtime = await this.readOther(other, async (cache) => {
        const stored = await cache.match(this.manifestUrl(other));
        return stored !== undefined && (await isRuntimeManifest(stored));
      });
      if (runtime) return true;
    }
    return false;
  }

  /**
   * Reads package `other`'s cache under its shared lock, or returns null when an installation
   * holds the package or it is gone. Opening only an existing cache keeps the read from creating
   * an empty one.
   */
  private async readOther<T>(other: string, read: (cache: Cache) => Promise<T>): Promise<T | null> {
    const release = await holdLock(this.environment.locks, this.lockName(other), {
      mode: 'shared',
      ifAvailable: true,
    });
    if (!release) return null;
    try {
      const name = packageCache(other);
      if (!(await this.environment.caches.has(name))) return null;
      return await read(await this.environment.caches.open(name));
    } finally {
      await release();
    }
  }

  /** Acoustic runtimes whose download failed or is still running. */
  async unfinishedRuntimes(): Promise<string[]> {
    const ids: string[] = [];
    for (const id of await this.ids()) {
      const cache = await this.environment.caches.open(packageCache(id));
      if (await cache.match(this.manifestUrl(id))) continue;
      const stored = await cache.match(this.partialManifestUrl(id));
      if (stored && (await isRuntimeManifest(stored))) ids.push(id);
    }
    return ids;
  }
}
