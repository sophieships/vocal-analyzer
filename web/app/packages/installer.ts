import { packageBase, packageCache, PACKAGE_CACHE_PREFIX } from './cache';
import {
  fetchVerifiedAsset, packageAssets, packageId, parsePackageManifest, verifyAsset,
  type PackageManifest,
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
    estimate: () => navigator.storage.estimate(), capabilities };
}

function mime(path: string): string {
  if (/\.m?js$/.test(path)) return 'text/javascript';
  if (path.endsWith('.wasm')) return 'application/wasm';
  if (path.endsWith('.json')) return 'application/json';
  return 'application/octet-stream';
}

export class PackageInstaller {
  constructor(private readonly environment: PackageEnvironment = browserPackageEnvironment()) {}

  private lockName(id: string): string { return `vocal-package:${id}`; }

  async status(id: string): Promise<InstalledPackage | null> {
    const name = packageCache(id);
    if (!(await this.environment.caches.has(name))) return null;
    const cache = await this.environment.caches.open(name);
    const manifestUrl = new URL('manifest.json', packageBase(id, this.environment.origin)).href;
    const response = await cache.match(manifestUrl);
    if (!response) return null;
    try {
      const manifest = parsePackageManifest(await response.json());
      if (packageId(manifest) !== id) return null;
      for (const asset of packageAssets(manifest)) {
        const stored = await cache.match(new URL(asset.path, manifestUrl));
        if (!stored) return null;
        await verifyAsset(new Uint8Array(await stored.arrayBuffer()), asset);
      }
      return { id, manifestUrl, manifest };
    } catch {
      return null;
    }
  }

  async list(): Promise<InstalledPackage[]> {
    const results: InstalledPackage[] = [];
    for (const name of await this.environment.caches.keys()) {
      if (!name.startsWith(PACKAGE_CACHE_PREFIX)) continue;
      const installed = await this.status(decodeURIComponent(name.slice(PACKAGE_CACHE_PREFIX.length)));
      if (installed) results.push(installed);
    }
    return results;
  }

  async install(manifestUrl: string, options: InstallOptions = {}): Promise<InstalledPackage> {
    const required = ['cache-storage', 'crypto-subtle', 'web-locks'];
    if (required.some(name => !this.environment.capabilities.has(name))) throw new Error('Package installation requires secure browser storage and Web Locks');
    options.signal?.throwIfAborted();
    if (options.packageId) {
      const cached = await this.status(options.packageId);
      if (cached) {
        if (options.expectedManifestSha256) {
          const cache = await this.environment.caches.open(packageCache(cached.id));
          const response = await cache.match(cached.manifestUrl);
          if (!response) throw new Error('Installed package manifest is missing');
          const bytes = new Uint8Array(await response.arrayBuffer());
          await verifyAsset(bytes, { path: 'manifest.json', sha256: options.expectedManifestSha256, size_bytes: bytes.byteLength });
        }
        const totalBytes = packageAssets(cached.manifest).reduce((sum, asset) => sum + asset.size_bytes, 0);
        options.onProgress?.({ state: 'installed', id: cached.id, receivedBytes: totalBytes, totalBytes });
        return cached;
      }
    }
    const remote = new URL(manifestUrl, this.environment.origin).href;
    const response = await fetch(remote, { signal: options.signal, cache: 'no-store' });
    if (!response.ok) throw new Error(`Package manifest download failed (${response.status})`);
    const manifestBytes = new Uint8Array(await response.arrayBuffer());
    if (options.expectedManifestSha256) {
      await verifyAsset(manifestBytes, { path: 'manifest.json', sha256: options.expectedManifestSha256, size_bytes: manifestBytes.byteLength });
    }
    const manifest = parsePackageManifest(JSON.parse(new TextDecoder().decode(manifestBytes)));
    for (const name of manifest.required_capabilities ?? []) {
      if (!this.environment.capabilities.has(name)) throw new Error(`Package requires ${name}`);
    }
    const id = packageId(manifest);
    if (options.packageId && id !== options.packageId) throw new Error('Package manifest identity does not match the release');
    const assets = packageAssets(manifest);
    const totalBytes = assets.reduce((sum, asset) => sum + asset.size_bytes, 0);
    let receivedBytes = 0;
    const publish = (state: InstallState, extra: Partial<InstallProgress> = {}) => options.onProgress?.({ state, id, receivedBytes, totalBytes, ...extra });
    const reuse = async () => {
      const existing = await this.status(id);
      if (existing) {
        if (JSON.stringify(existing.manifest) !== JSON.stringify(manifest)) throw new Error('Package version already exists with different contents');
        publish('installed', { receivedBytes: totalBytes });
      }
      return existing;
    };
    const present = await reuse();
    if (present) return present;
    return this.environment.locks.request(this.lockName(id), { mode: 'exclusive', signal: options.signal }, async () => {
      const existing = await reuse();
      if (existing) return existing;
      const name = packageCache(id);
      await this.environment.caches.delete(name);
      try {
        const estimate = await this.environment.estimate();
        if (estimate.quota !== undefined && estimate.usage !== undefined && estimate.quota - estimate.usage < totalBytes) throw new DOMException('Not enough browser storage for this package', 'QuotaExceededError');
        const cache = await this.environment.caches.open(name);
        const local = new URL('manifest.json', packageBase(id, this.environment.origin)).href;
        for (const asset of assets) {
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
        publish('installed');
        return { id, manifestUrl: local, manifest };
      } catch (error) {
        await this.environment.caches.delete(name);
        publish(options.signal?.aborted ? 'cancelled' : 'failed', { error: String(error) });
        throw error;
      }
    });
  }

  async acquire(id: string): Promise<PackageLease> {
    let release!: () => void;
    const released = new Promise<void>(resolve => { release = resolve; });
    let resolveLease!: (lease: PackageLease) => void;
    let rejectLease!: (error: unknown) => void;
    const ready = new Promise<PackageLease>((resolve, reject) => { resolveLease = resolve; rejectLease = reject; });
    void this.environment.locks.request(this.lockName(id), { mode: 'shared' }, async () => {
      const installed = await this.status(id);
      if (!installed) throw new Error(`Package is not installed: ${id}`);
      const cache = await this.environment.caches.open(packageCache(id));
      let active = true;
      resolveLease({ ...installed, release: () => { active = false; release(); }, readAsset: async path => {
        if (!active) throw new Error('Package lease has been released');
        const asset = packageAssets(installed.manifest).find(item => item.path === path);
        if (!asset) throw new Error(`Asset is not part of package: ${path}`);
        const response = await cache.match(new URL(path, installed.manifestUrl));
        if (!response) throw new Error(`Installed package asset is missing: ${path}`);
        const data = new Uint8Array(await response.arrayBuffer());
        await verifyAsset(data, asset);
        return data;
      } });
      await released;
    }).catch(rejectLease);
    return ready;
  }

  async remove(id: string): Promise<void> {
    await this.environment.locks.request(this.lockName(id), { mode: 'exclusive', ifAvailable: true }, async lock => {
      if (!lock) throw new Error('This package is in use by an open Vocal Analyzer page. Close other Vocal Analyzer tabs and reload this one, then remove it before analyzing or practicing.');
      await this.environment.caches.delete(packageCache(id));
    });
  }
}
