import { packageBase, packageCache, PACKAGE_CACHE_PREFIX } from './cache';
import { holdLock } from '../shared/web-locks';
import { sha256Hex } from '../application/sha256';
import {
  fetchVerifiedAsset, packageAssets, packageId, parsePackageManifest, parseRuntimeManifest, verifyAsset,
  type Asset, type PackageManifest,
} from './manifest';

export type InstallState = 'downloading' | 'verifying' | 'installed' | 'cancelled' | 'failed' | 'removing' | 'absent';
export interface InstallProgress {
  state: InstallState;
  id: string;
  receivedBytes: number;
  totalBytes: number;
  asset?: string;
  error?: string;
}
export interface InstallOptions {
  packageId?: string;
  signal?: AbortSignal;
  expectedManifestSha256?: string;
  onProgress?: (progress: InstallProgress) => void;
}
export interface InstalledPackage {
  id: string;
  manifestUrl: string;
  manifest: PackageManifest;
  /** SHA-256 of the stored manifest bytes, which a release names as `runtimeManifestSha256`. */
  manifestSha256: string;
}

/** The package finished installing, but its stored manifest or an asset no longer verifies. */
export class PackageDamagedError extends Error {
  constructor(readonly id: string, cause: unknown) {
    super(`Installed package is damaged: ${id} (${cause instanceof Error ? cause.message : String(cause)})`, { cause });
    this.name = 'PackageDamagedError';
  }
}
export class PackageNotInstalledError extends Error {
  constructor(readonly id: string) {
    super(`Package is not installed: ${id}`);
    this.name = 'PackageNotInstalledError';
  }
}
export class PackageInUseError extends Error {
  constructor(readonly id: string) {
    super('Package is in use; finish or cancel the active job before removing it');
    this.name = 'PackageInUseError';
  }
}
export interface PackageLease extends InstalledPackage {
  readAsset(path: string): Promise<Uint8Array>;
  release(): void;
}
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
  const capabilities = new Set(['cache-storage', 'crypto-subtle', 'worker', 'webassembly', 'web-locks']);
  if (typeof WebAssembly === 'undefined') capabilities.delete('webassembly');
  if (typeof WebAssembly !== 'undefined' && WebAssembly.validate(new Uint8Array([
    0, 97, 115, 109, 1, 0, 0, 0, 1, 5, 1, 96, 0, 1, 123,
    3, 2, 1, 0, 10, 10, 1, 8, 0, 65, 0, 253, 15, 253, 98, 11,
  ]))) capabilities.add('wasm-simd');
  if (typeof Worker === 'undefined') capabilities.delete('worker');
  if (!globalThis.crypto?.subtle) capabilities.delete('crypto-subtle');
  if (!globalThis.caches) capabilities.delete('cache-storage');
  if (!navigator.locks) capabilities.delete('web-locks');
  if ('gpu' in navigator) capabilities.add('webgpu');
  if (globalThis.crossOriginIsolated) capabilities.add('shared-array-buffer');
  return { caches, locks: navigator.locks, origin: location.origin,
    estimate: () => navigator.storage.estimate(), capabilities, channel: new BroadcastChannel('vocal-packages:changes') };
}

function sameBytes(left: Uint8Array, right: Uint8Array): boolean {
  return left.byteLength === right.byteLength && left.every((value, index) => value === right[index]);
}

const sizeOf = (assets: Asset[]) => assets.reduce((sum, asset) => sum + asset.size_bytes, 0);

function mime(path: string): string {
  if (/\.m?js$/.test(path)) return 'text/javascript';
  if (path.endsWith('.wasm')) return 'application/wasm';
  if (path.endsWith('.json')) return 'application/json';
  return 'application/octet-stream';
}

export class PackageInstaller {
  /**
   * Packages whose assets this page has verified, with the stored manifest bytes they were
   * verified against. An installation, removal or damage in any tab drops the entry.
   */
  private readonly verified = new Map<string, { manifestBytes: Uint8Array; installed: InstalledPackage }>();
  /** Counts dropped entries, so a verification that overlapped a change is not remembered. */
  private changes = 0;

  constructor(private readonly environment: PackageEnvironment = browserPackageEnvironment()) {
    environment.channel?.addEventListener('message', (event: MessageEvent<{ id?: unknown } | null>) => {
      if (typeof event.data?.id === 'string') this.forget(event.data.id);
    });
  }

  private lockName(id: string): string { return `vocal-package:${id}`; }

  /** Where a finished installation stores its manifest. The manifest is written last. */
  private manifestUrl(id: string): string { return new URL('manifest.json', packageBase(id, this.environment.origin)).href; }

  /**
   * Where an unfinished download stores the manifest it is downloading. A query keeps the key
   * apart from asset paths, which cannot contain '?'.
   */
  private partialManifestUrl(id: string): string { return `${this.manifestUrl(id)}?installing`; }

  /** The identities of every package cache, finished or not. */
  private async storedIds(): Promise<string[]> {
    return (await this.environment.caches.keys())
      .filter(name => name.startsWith(PACKAGE_CACHE_PREFIX))
      .map(name => decodeURIComponent(name.slice(PACKAGE_CACHE_PREFIX.length)));
  }

  private forget(id: string): void {
    this.changes += 1;
    this.verified.delete(id);
  }

  /**
   * Records a change to a stored package here and in the application's other tabs, so the
   * next `status` or `acquire` verifies its assets again. Also called when a worker rejects
   * the package's files.
   */
  changed(id: string): void {
    this.forget(id);
    this.environment.channel?.postMessage({ id });
  }

  private damaged(id: string, cause: unknown): PackageDamagedError {
    this.changed(id);
    return new PackageDamagedError(id, cause);
  }

  private async readVerified(id: string, cache: Cache, manifestUrl: string, asset: Asset): Promise<Uint8Array> {
    const stored = await cache.match(new URL(asset.path, manifestUrl));
    const data = stored ? new Uint8Array(await stored.arrayBuffer()) : null;
    try {
      if (!data) throw new Error(`Asset is missing: ${asset.path}`);
      await verifyAsset(data, asset);
    } catch (error) {
      throw this.damaged(id, error);
    }
    return data;
  }

  /**
   * Verifies an installed package. Returns null when it is absent or its installation never
   * finished (the manifest is written last). Throws PackageDamagedError when a finished
   * installation no longer verifies; storage errors propagate. Assets are hashed once per page
   * for each stored manifest; later calls compare the stored manifest bytes only.
   */
  async status(id: string): Promise<InstalledPackage | null> {
    const changes = this.changes;
    const name = packageCache(id);
    if (!(await this.environment.caches.has(name))) return null;
    const cache = await this.environment.caches.open(name);
    const manifestUrl = this.manifestUrl(id);
    const response = await cache.match(manifestUrl);
    if (!response) return null;
    const bytes = new Uint8Array(await response.arrayBuffer());
    const known = this.verified.get(id);
    if (known && sameBytes(known.manifestBytes, bytes)) return known.installed;
    let manifest: PackageManifest;
    try {
      manifest = parsePackageManifest(JSON.parse(new TextDecoder().decode(bytes)));
      if (packageId(manifest) !== id) throw new Error('Manifest names a different package');
    } catch (error) {
      throw this.damaged(id, error);
    }
    for (const asset of packageAssets(manifest)) await this.readVerified(id, cache, manifestUrl, asset);
    const installed = { id, manifestUrl, manifest, manifestSha256: await sha256Hex(bytes) };
    if (this.changes === changes) this.verified.set(id, { manifestBytes: bytes, installed });
    return installed;
  }

  /** Every package with a finished installation, or the damage that makes it unusable. */
  async list(): Promise<(InstalledPackage | PackageDamagedError)[]> {
    const results: (InstalledPackage | PackageDamagedError)[] = [];
    for (const id of await this.storedIds()) {
      try {
        const installed = await this.status(id);
        if (installed) results.push(installed);
      } catch (error) {
        if (!(error instanceof PackageDamagedError)) throw error;
        results.push(error);
      }
    }
    return results;
  }

  /** A damaged package is treated as absent here, because installing it again repairs it. */
  private async reusable(id: string): Promise<InstalledPackage | null> {
    try {
      return await this.status(id);
    } catch (error) {
      if (error instanceof PackageDamagedError) return null;
      throw error;
    }
  }

  /** The installed package that `install` with these options returns without downloading. */
  private async installedMatch(options: InstallOptions): Promise<InstalledPackage | null> {
    if (!options.packageId) return null;
    const cached = await this.reusable(options.packageId);
    return cached && (!options.expectedManifestSha256 || cached.manifestSha256 === options.expectedManifestSha256) ? cached : null;
  }

  /** True when `install` with these options would return without downloading. Reads only local storage. */
  async installed(options: Pick<InstallOptions, 'packageId' | 'expectedManifestSha256'>): Promise<boolean> {
    return (await this.installedMatch(options)) !== null;
  }

  private async fetchManifest(remote: string, options: InstallOptions): Promise<{ manifestBytes: Uint8Array<ArrayBuffer>; manifest: PackageManifest }> {
    const response = await fetch(remote, { signal: options.signal, cache: 'no-store' });
    if (!response.ok) throw new Error(`Package manifest download failed (${response.status})`);
    const manifestBytes = new Uint8Array(await response.arrayBuffer());
    if (options.expectedManifestSha256) {
      await verifyAsset(manifestBytes, { path: 'manifest.json', sha256: options.expectedManifestSha256, size_bytes: manifestBytes.byteLength });
    }
    return { manifestBytes, manifest: parsePackageManifest(JSON.parse(new TextDecoder().decode(manifestBytes))) };
  }

  /**
   * The bytes that `install` with the same arguments would download: 0 when the package is
   * installed, otherwise the size of the assets that an unfinished download of the same manifest
   * has not stored. Downloads only the manifest.
   */
  async downloadSize(manifestUrl: string, options: Pick<InstallOptions, 'packageId' | 'expectedManifestSha256' | 'signal'> = {}): Promise<number> {
    if (await this.installedMatch(options)) return 0;
    const { manifestBytes, manifest } = await this.fetchManifest(new URL(manifestUrl, this.environment.origin).href, options);
    const id = packageId(manifest);
    const partial = await this.resumable(id, manifestBytes);
    return sizeOf(partial ? await this.missingAssets(id, partial, packageAssets(manifest)) : packageAssets(manifest));
  }

  async install(manifestUrl: string, options: InstallOptions = {}): Promise<InstalledPackage> {
    const required = ['cache-storage', 'crypto-subtle', 'web-locks'];
    if (required.some(name => !this.environment.capabilities.has(name))) throw new Error('Package installation requires secure browser storage and Web Locks');
    options.signal?.throwIfAborted();
    const cached = await this.installedMatch(options);
    if (cached) {
      const totalBytes = sizeOf(packageAssets(cached.manifest));
      options.onProgress?.({ state: 'installed', id: cached.id, receivedBytes: totalBytes, totalBytes });
      return cached;
    }
    const remote = new URL(manifestUrl, this.environment.origin).href;
    const { manifestBytes, manifest } = await this.fetchManifest(remote, options);
    for (const name of manifest.required_capabilities ?? []) {
      if (!this.environment.capabilities.has(name)) throw new Error(`Package requires ${name}`);
    }
    const id = packageId(manifest);
    if (options.packageId && id !== options.packageId) throw new Error('Package manifest identity does not match the release');
    const assets = packageAssets(manifest);
    const totalBytes = sizeOf(assets);
    let receivedBytes = 0;
    const publish = (state: InstallState, extra: Partial<InstallProgress> = {}) => options.onProgress?.({ state, id, receivedBytes, totalBytes, ...extra });
    const reuse = async () => {
      const existing = await this.reusable(id);
      if (!existing) return null;
      if (JSON.stringify(existing.manifest) !== JSON.stringify(manifest)) {
        // A release names its runtime by manifest hash, so its manifest replaces a stored
        // package that reused the same identity. Without a pinned hash the identity is immutable.
        if (options.expectedManifestSha256) return null;
        throw new Error('Package version already exists with different contents');
      }
      publish('installed', { receivedBytes: totalBytes });
      return existing;
    };
    const present = await reuse();
    if (present) return present;
    return this.environment.locks.request(this.lockName(id), { mode: 'exclusive', signal: options.signal }, async () => {
      const existing = await reuse();
      if (existing) return existing;
      const name = packageCache(id);
      const local = this.manifestUrl(id);
      const partial = this.partialManifestUrl(id);
      if (!(await this.resumable(id, manifestBytes))) await this.environment.caches.delete(name);
      try {
        const cache = await this.environment.caches.open(name);
        await cache.put(partial, new Response(manifestBytes, { headers: { 'Content-Type': 'application/json' } }));
        const missing = await this.missingAssets(id, cache, assets);
        receivedBytes = totalBytes - sizeOf(missing);
        const estimate = await this.environment.estimate();
        if (estimate.quota !== undefined && estimate.usage !== undefined && estimate.quota - estimate.usage < sizeOf(missing)) throw new DOMException('Not enough browser storage for this package', 'QuotaExceededError');
        for (const asset of missing) {
          options.signal?.throwIfAborted();
          publish('downloading', { asset: asset.path });
          const data = await fetchVerifiedAsset(remote, asset, { signal: options.signal,
            onProgress: downloaded => publish('downloading', { asset: asset.path, receivedBytes: receivedBytes + downloaded }),
          });
          publish('verifying', { asset: asset.path });
          await cache.put(new URL(asset.path, local), new Response(data as Uint8Array<ArrayBuffer>, { headers: { 'Content-Type': mime(asset.path), 'Content-Length': String(asset.size_bytes) } }));
          receivedBytes += asset.size_bytes;
        }
        options.signal?.throwIfAborted();
        await cache.put(local, new Response(manifestBytes, { headers: { 'Content-Type': 'application/json' } }));
        await cache.delete(partial);
        const installed = { id, manifestUrl: local, manifest, manifestSha256: await sha256Hex(manifestBytes) };
        // Every asset was verified before it was stored.
        this.changed(id);
        this.verified.set(id, { manifestBytes, installed });
        publish('installed');
        return installed;
      } catch (error) {
        // A failed download keeps the verified assets for a retry; a cancel or a full storage
        // quota gives the space back.
        const cancelled = options.signal?.aborted ?? false;
        if (cancelled || (error instanceof DOMException && error.name === 'QuotaExceededError')) await this.environment.caches.delete(name);
        this.changed(id);
        publish(cancelled ? 'cancelled' : 'failed', { error: String(error) });
        throw error;
      }
    });
  }

  /**
   * The package cache when it holds an unfinished download of these manifest bytes, otherwise
   * null. A finished installation reaches `install`'s download only when it is damaged or has
   * another manifest, so it is never resumed.
   */
  private async resumable(id: string, manifestBytes: Uint8Array): Promise<Cache | null> {
    const name = packageCache(id);
    if (!(await this.environment.caches.has(name))) return null;
    const cache = await this.environment.caches.open(name);
    if (await cache.match(this.manifestUrl(id))) return null;
    const stored = await cache.match(this.partialManifestUrl(id));
    return stored !== undefined && sameBytes(new Uint8Array(await stored.arrayBuffer()), manifestBytes) ? cache : null;
  }

  /** The assets that `cache` holds no verified copy of. */
  private async missingAssets(id: string, cache: Cache, assets: Asset[]): Promise<Asset[]> {
    const missing: Asset[] = [];
    for (const asset of assets) {
      const stored = await cache.match(new URL(asset.path, this.manifestUrl(id)));
      const intact = stored !== undefined && await verifyAsset(new Uint8Array(await stored.arrayBuffer()), asset).then(() => true, () => false);
      if (!intact) missing.push(asset);
    }
    return missing;
  }

  /** Acoustic runtimes whose download failed or is still running. */
  private async unfinishedRuntimes(): Promise<string[]> {
    const ids: string[] = [];
    for (const id of await this.storedIds()) {
      const cache = await this.environment.caches.open(packageCache(id));
      if (await cache.match(this.manifestUrl(id))) continue;
      const stored = await cache.match(this.partialManifestUrl(id));
      if (!stored) continue;
      try {
        parseRuntimeManifest(JSON.parse(await stored.text()));
      } catch {
        // Not a runtime: a model package's download, or a manifest copy that storage damaged.
        continue;
      }
      ids.push(id);
    }
    return ids;
  }

  async acquire(id: string): Promise<PackageLease> {
    const release = await holdLock(this.environment.locks, this.lockName(id), { mode: 'shared' });
    try {
      const installed = await this.status(id);
      if (!installed) throw new PackageNotInstalledError(id);
      const cache = await this.environment.caches.open(packageCache(id));
      let active = true;
      return { ...installed, release: () => { active = false; void release(); }, readAsset: async path => {
        if (!active) throw new Error('Package lease has been released');
        const asset = packageAssets(installed.manifest).find(item => item.path === path);
        if (!asset) throw new Error(`Asset is not part of package: ${path}`);
        return this.readVerified(id, cache, installed.manifestUrl, asset);
      } };
    } catch (error) { await release(); throw error; }
  }

  async remove(id: string): Promise<void> {
    await this.environment.locks.request(this.lockName(id), { mode: 'exclusive', ifAvailable: true }, async lock => {
      if (!lock) throw new PackageInUseError(id);
      await this.environment.caches.delete(packageCache(id));
      this.changed(id);
    });
  }

  /**
   * Removes every acoustic runtime except `keep`: finished installations, and downloads that
   * failed and would otherwise stay in storage once a release names another runtime. A runtime
   * that a lease or a running installation holds is kept for a later call. Returns the removed
   * identities.
   */
  async removeUnusedRuntimes(keep: string): Promise<string[]> {
    const unused: string[] = [];
    for (const entry of await this.list()) {
      if (!(entry instanceof PackageDamagedError) && 'runtime_id' in entry.manifest) unused.push(entry.id);
    }
    unused.push(...await this.unfinishedRuntimes());
    const removed: string[] = [];
    for (const id of unused) {
      if (id === keep) continue;
      try {
        await this.remove(id);
        removed.push(id);
      } catch (error) {
        if (!(error instanceof PackageInUseError)) throw error;
      }
    }
    return removed;
  }
}
