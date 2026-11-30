import { packageCache } from './cache';
import { holdLock } from '../shared/web-locks';
import { PackageInUseError, PackageNotInstalledError, PackageUnsupportedError } from './errors';
import { sha256Hex } from '../application/sha256';
import { browserPackageEnvironment, type PackageEnvironment } from './environment';
import {
  fetchVerifiedAsset,
  packageAssets,
  packageId,
  parsePackageManifest,
  verifyAsset,
  type Asset,
  type PackageManifest,
} from './manifest';
import { sameBytes, StoredPackages } from './stored';

type InstallState = 'downloading' | 'verifying' | 'installed' | 'cancelled' | 'failed';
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
  /**
   * Bytes the browser receives for each asset path when the host compresses it. Progress and
   * `downloadSize` count these; an asset without an entry counts its stored size.
   */
  transferBytes?: Readonly<Record<string, number>>;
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
  constructor(
    readonly id: string,
    cause: unknown
  ) {
    super(
      `Installed package is damaged: ${id} (${cause instanceof Error ? cause.message : String(cause)})`,
      { cause }
    );
    this.name = 'PackageDamagedError';
  }
}
export interface PackageLease extends InstalledPackage {
  readAsset(path: string): Promise<Uint8Array>;
  release(): void;
}
const sizeOf = (assets: Asset[]) => assets.reduce((sum, asset) => sum + asset.size_bytes, 0);
const sentBytes = (asset: Asset, transfer?: Readonly<Record<string, number>>) =>
  transfer?.[asset.path] ?? asset.size_bytes;
const sentOf = (assets: Asset[], transfer?: Readonly<Record<string, number>>) =>
  assets.reduce((sum, asset) => sum + sentBytes(asset, transfer), 0);

function mime(path: string): string {
  if (/\.m?js$/.test(path)) return 'text/javascript';
  if (path.endsWith('.wasm')) return 'application/wasm';
  if (path.endsWith('.json')) return 'application/json';
  return 'application/octet-stream';
}

const assetResponse = (data: Uint8Array, asset: Asset) =>
  new Response(data as Uint8Array<ArrayBuffer>, {
    headers: { 'Content-Type': mime(asset.path), 'Content-Length': String(asset.size_bytes) },
  });

export class PackageInstaller {
  /**
   * Packages whose assets this page has verified, with the stored manifest bytes they were
   * verified against. An installation, removal or damage in any tab drops the entry.
   */
  private readonly verified = new Map<
    string,
    { manifestBytes: Uint8Array; installed: InstalledPackage }
  >();
  /** Counts dropped entries, so a verification that overlapped a change is not remembered. */
  private changes = 0;
  private readonly stored: StoredPackages;

  constructor(private readonly environment: PackageEnvironment = browserPackageEnvironment()) {
    this.stored = new StoredPackages(environment);
    environment.channel?.addEventListener(
      'message',
      (event: MessageEvent<{ id?: unknown } | null>) => {
        if (typeof event.data?.id === 'string') this.forget(event.data.id);
      }
    );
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

  private async readVerified(
    id: string,
    cache: Cache,
    manifestUrl: string,
    asset: Asset
  ): Promise<Uint8Array> {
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
    const manifestUrl = this.stored.manifestUrl(id);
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
    for (const asset of packageAssets(manifest))
      await this.readVerified(id, cache, manifestUrl, asset);
    const installed = { id, manifestUrl, manifest, manifestSha256: await sha256Hex(bytes) };
    if (this.changes === changes) this.verified.set(id, { manifestBytes: bytes, installed });
    return installed;
  }

  /** Every package with a finished installation, or the damage that makes it unusable. */
  async list(): Promise<(InstalledPackage | PackageDamagedError)[]> {
    const results: (InstalledPackage | PackageDamagedError)[] = [];
    for (const id of await this.stored.ids()) {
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
    return cached &&
      (!options.expectedManifestSha256 || cached.manifestSha256 === options.expectedManifestSha256)
      ? cached
      : null;
  }

  /** True when `install` with these options would return without downloading. Reads only local storage. */
  async installed(
    options: Pick<InstallOptions, 'packageId' | 'expectedManifestSha256'>
  ): Promise<boolean> {
    return (await this.installedMatch(options)) !== null;
  }

  private async fetchManifest(
    remote: string,
    options: InstallOptions
  ): Promise<{ manifestBytes: Uint8Array<ArrayBuffer>; manifest: PackageManifest }> {
    const response = await fetch(remote, { signal: options.signal, cache: 'no-store' });
    if (!response.ok) throw new Error(`Package manifest download failed (${response.status})`);
    const manifestBytes = new Uint8Array(await response.arrayBuffer());
    if (options.expectedManifestSha256) {
      await verifyAsset(manifestBytes, {
        path: 'manifest.json',
        sha256: options.expectedManifestSha256,
        size_bytes: manifestBytes.byteLength,
      });
    }
    return {
      manifestBytes,
      manifest: parsePackageManifest(JSON.parse(new TextDecoder().decode(manifestBytes))),
    };
  }

  /**
   * The bytes that `install` with the same arguments would download: 0 when the package is
   * installed, otherwise the size of the assets that neither an unfinished download of the same
   * manifest nor another stored package holds, counted with `transferBytes`. Downloads only the
   * manifest.
   */
  async downloadSize(
    manifestUrl: string,
    options: Pick<
      InstallOptions,
      'packageId' | 'expectedManifestSha256' | 'signal' | 'transferBytes'
    > = {}
  ): Promise<number> {
    if (await this.installedMatch(options)) return 0;
    const { manifestBytes, manifest } = await this.fetchManifest(
      new URL(manifestUrl, this.environment.origin).href,
      options
    );
    const id = packageId(manifest);
    const partial = await this.stored.resumable(id, manifestBytes);
    const missing = partial
      ? await this.stored.missingAssets(id, partial, packageAssets(manifest))
      : packageAssets(manifest);
    const fetched: Asset[] = [];
    for (const asset of missing) if (!(await this.stored.copyOf(id, asset))) fetched.push(asset);
    return sentOf(fetched, options.transferBytes);
  }

  async install(manifestUrl: string, options: InstallOptions = {}): Promise<InstalledPackage> {
    const required = ['cache-storage', 'crypto-subtle', 'web-locks'];
    if (required.some((name) => !this.environment.capabilities.has(name)))
      throw new PackageUnsupportedError(
        'Package installation requires secure browser storage and Web Locks'
      );
    options.signal?.throwIfAborted();
    const cached = await this.installedMatch(options);
    if (cached) {
      const totalBytes = sentOf(packageAssets(cached.manifest), options.transferBytes);
      options.onProgress?.({
        state: 'installed',
        id: cached.id,
        receivedBytes: totalBytes,
        totalBytes,
      });
      return cached;
    }
    const remote = new URL(manifestUrl, this.environment.origin).href;
    const { manifestBytes, manifest } = await this.fetchManifest(remote, options);
    for (const name of manifest.required_capabilities ?? []) {
      if (!this.environment.capabilities.has(name))
        throw new PackageUnsupportedError(`Package requires ${name}`);
    }
    const id = packageId(manifest);
    if (options.packageId && id !== options.packageId)
      throw new Error('Package manifest identity does not match the release');
    const assets = packageAssets(manifest);
    const { transferBytes } = options;
    // Assets copied from another stored package leave the total, so progress counts downloaded bytes.
    let totalBytes = sentOf(assets, transferBytes);
    let receivedBytes = 0;
    const publish = (state: InstallState, extra: Partial<InstallProgress> = {}) =>
      options.onProgress?.({ state, id, receivedBytes, totalBytes, ...extra });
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
    return this.environment.locks.request(
      this.stored.lockName(id),
      { mode: 'exclusive', signal: options.signal },
      async () => {
        const existing = await reuse();
        if (existing) return existing;
        const name = packageCache(id);
        const local = this.stored.manifestUrl(id);
        const partial = this.stored.partialManifestUrl(id);
        if (!(await this.stored.resumable(id, manifestBytes)))
          await this.environment.caches.delete(name);
        try {
          const cache = await this.environment.caches.open(name);
          await cache.put(
            partial,
            new Response(manifestBytes, { headers: { 'Content-Type': 'application/json' } })
          );
          const missing = await this.stored.missingAssets(id, cache, assets);
          receivedBytes = totalBytes - sentOf(missing, transferBytes);
          const estimate = await this.environment.estimate();
          if (
            estimate.quota !== undefined &&
            estimate.usage !== undefined &&
            estimate.quota - estimate.usage < sizeOf(missing)
          )
            throw new DOMException(
              'Not enough browser storage for this package',
              'QuotaExceededError'
            );
          const fetched: Asset[] = [];
          for (const asset of missing) {
            options.signal?.throwIfAborted();
            const copy = await this.stored.copyOf(id, asset);
            if (!copy) {
              fetched.push(asset);
              continue;
            }
            await cache.put(new URL(asset.path, local), assetResponse(copy, asset));
            totalBytes -= sentBytes(asset, transferBytes);
          }
          for (const asset of fetched) {
            options.signal?.throwIfAborted();
            publish('downloading', { asset: asset.path });
            // The body arrives decompressed, so its bytes count in proportion to the bytes sent.
            const sent = sentBytes(asset, transferBytes);
            const data = await fetchVerifiedAsset(remote, asset, {
              signal: options.signal,
              onProgress: (downloaded) =>
                publish('downloading', {
                  asset: asset.path,
                  receivedBytes:
                    receivedBytes +
                    (asset.size_bytes ? Math.round((downloaded * sent) / asset.size_bytes) : 0),
                }),
            });
            publish('verifying', { asset: asset.path });
            await cache.put(new URL(asset.path, local), assetResponse(data, asset));
            receivedBytes += sent;
          }
          options.signal?.throwIfAborted();
          await cache.put(
            local,
            new Response(manifestBytes, { headers: { 'Content-Type': 'application/json' } })
          );
          await cache.delete(partial);
          const installed = {
            id,
            manifestUrl: local,
            manifest,
            manifestSha256: await sha256Hex(manifestBytes),
          };
          // Every asset was verified before it was stored.
          this.changed(id);
          this.verified.set(id, { manifestBytes, installed });
          publish('installed');
          return installed;
        } catch (error) {
          // A failed download keeps the verified assets for a retry; a cancel or a full storage
          // quota gives the space back.
          const cancelled = options.signal?.aborted ?? false;
          if (cancelled || (error instanceof DOMException && error.name === 'QuotaExceededError'))
            await this.environment.caches.delete(name);
          this.changed(id);
          publish(cancelled ? 'cancelled' : 'failed', { error: String(error) });
          throw error;
        }
      }
    );
  }

  /**
   * True when an acoustic runtime other than `id` finished installing: the visitor agreed to
   * download the analyzer on this device before. Reads only local storage.
   */
  storesOtherRuntime(id: string): Promise<boolean> {
    return this.stored.holdsOtherRuntime(id);
  }

  async acquire(id: string): Promise<PackageLease> {
    const release = await holdLock(this.environment.locks, this.stored.lockName(id), {
      mode: 'shared',
    });
    try {
      const installed = await this.status(id);
      if (!installed) throw new PackageNotInstalledError(id);
      const cache = await this.environment.caches.open(packageCache(id));
      let active = true;
      return {
        ...installed,
        release: () => {
          active = false;
          void release();
        },
        readAsset: async (path) => {
          if (!active) throw new Error('Package lease has been released');
          const asset = packageAssets(installed.manifest).find((item) => item.path === path);
          if (!asset) throw new Error(`Asset is not part of package: ${path}`);
          return this.readVerified(id, cache, installed.manifestUrl, asset);
        },
      };
    } catch (error) {
      await release();
      throw error;
    }
  }

  async remove(id: string): Promise<void> {
    await this.environment.locks.request(
      this.stored.lockName(id),
      { mode: 'exclusive', ifAvailable: true },
      async (lock) => {
        if (!lock) throw new PackageInUseError(id);
        await this.environment.caches.delete(packageCache(id));
        this.changed(id);
      }
    );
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
      if (!(entry instanceof PackageDamagedError) && 'runtime_id' in entry.manifest)
        unused.push(entry.id);
    }
    unused.push(...(await this.stored.unfinishedRuntimes()));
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
