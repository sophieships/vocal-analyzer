import { ApplicationError } from './contracts';
import type { BrowserContext } from './browser';
import type { AnalysisSettings } from './contracts';
import { openBrowserStore } from '../storage/store';
import { BrowserAnalysisRuntime } from '../worker/scheduler';
import { createBrowserLiveRuntime } from '../worker/live-capture';
import { PackageDamagedError, PackageInstaller, PackageNotInstalledError } from '../packages/installer';
import type { PackageLease } from '../packages/installer';
import type { LiveLease } from '../worker/scheduler';
import { registerPackageWorker } from '../packages/register';
import { showReleaseLinks } from './release-links';

interface BrowserRelease {
  schema_version: 1;
  releaseId: string;
  runtimeManifestUrl: string;
  runtimeManifestSha256: string;
  runtimeId: string;
  noticesUrl: string;
  sourcesUrl: string;
}
function releaseDescriptor(value: unknown): BrowserRelease {
  if (!value || typeof value !== 'object') throw new ApplicationError('RELEASE_INVALID', 'Browser release metadata is missing.');
  const entry = value as Partial<BrowserRelease>;
  if (entry.schema_version !== 1 || !entry.releaseId || !entry.runtimeId || !entry.runtimeManifestUrl
    || !entry.runtimeManifestSha256 || !/^[a-f0-9]{64}$/.test(entry.runtimeManifestSha256)
    || !entry.noticesUrl || !entry.sourcesUrl) {
    throw new ApplicationError('RELEASE_INVALID', 'Browser release metadata is invalid.');
  }
  const [runtimeManifestUrl, noticesUrl, sourcesUrl] = [entry.runtimeManifestUrl, entry.noticesUrl, entry.sourcesUrl].map(value => new URL(value, location.href));
  if ([runtimeManifestUrl, noticesUrl, sourcesUrl].some(url => url.origin !== location.origin)) {
    throw new ApplicationError('RELEASE_INVALID', 'The acoustic runtime and its source must be hosted on this origin.');
  }
  return {...entry, runtimeManifestUrl: runtimeManifestUrl.href, noticesUrl: noticesUrl.href, sourcesUrl: sourcesUrl.href} as BrowserRelease;
}

export async function openBrowserContext(finalize: (file: File, settings: AnalysisSettings, mode: 'hold' | 'analyze', label?: string) => Promise<{job_id: string}>): Promise<BrowserContext> {
  const store = await openBrowserStore();
  const response = await fetch('/release.json', {cache: 'no-cache'});
  if (!response.ok) throw new ApplicationError('RELEASE_UNAVAILABLE', `Browser release metadata could not be loaded (${response.status}).`);
  const release = releaseDescriptor(await response.json());
  const footer = document.querySelector('body > footer');
  if (!footer) throw new Error('The page has no footer for the source and license links.');
  showReleaseLinks(footer, release);
  const packages = new PackageInstaller();
  let engine: BrowserAnalysisRuntime | undefined;
  let registered: Promise<unknown> | undefined;
  let pruned = false;
  let disposed = false;
  const closed = () => new ApplicationError('APPLICATION_CLOSED', 'The browser application is closed.');
  // The release names its runtime by manifest hash. An installed package with the same identity
  // but other contents, or one that no longer verifies, is installed again.
  async function acquireRuntime(): Promise<PackageLease> {
    try {
      const lease = await packages.acquire(release.runtimeId);
      if (lease.manifestSha256 === release.runtimeManifestSha256) return lease;
      lease.release();
    } catch (error) {
      if (!(error instanceof PackageNotInstalledError || error instanceof PackageDamagedError)) throw error;
    }
    await packages.install(release.runtimeManifestUrl, {packageId: release.runtimeId, expectedManifestSha256: release.runtimeManifestSha256});
    const lease = await packages.acquire(release.runtimeId);
    if (lease.manifestSha256 !== release.runtimeManifestSha256) {
      lease.release();
      throw new ApplicationError('RELEASE_INVALID', 'Another version of the acoustic runtime replaced this release\'s runtime.');
    }
    return lease;
  }
  // The runtime package lease is held for one operation (or one live capture), so the package
  // can be removed or replaced while the application is idle. The acoustic worker keeps the
  // runtime it has already loaded and verified.
  async function leaseRuntime(): Promise<{lease: PackageLease; engine: BrowserAnalysisRuntime}> {
    if (disposed) throw closed();
    registered ??= registerPackageWorker().catch(error => {registered = undefined; throw error;});
    await registered;
    const lease = await acquireRuntime();
    try {
      if (!('application' in lease.manifest)) throw new ApplicationError('RELEASE_INVALID', 'The selected package is not an acoustic runtime.');
      if (disposed) throw closed();
      engine ??= new BrowserAnalysisRuntime({manifestUrl: lease.manifestUrl, expectedApplicationSha256: lease.manifest.application.sha256});
      if (!pruned) {
        pruned = true;
        void packages.removeUnusedRuntimes(release.runtimeId).catch(error => console.warn('Removing old acoustic runtimes failed:', error));
      }
      return {lease, engine};
    } catch (error) {
      lease.release();
      throw error;
    }
  }
  async function withRuntime<T>(operation: (runtime: BrowserAnalysisRuntime) => Promise<T>): Promise<T> {
    const {lease, engine: runtime} = await leaseRuntime();
    try {
      return await operation(runtime);
    } finally {
      lease.release();
    }
  }
  async function reserveLive(signal?: AbortSignal): Promise<LiveLease> {
    const {lease, engine: runtime} = await leaseRuntime();
    try {
      const live = await runtime.reserveLive(signal);
      return {...live, release: () => {live.release(); lease.release();}};
    } catch (error) {
      lease.release();
      throw error;
    }
  }
  return {
    store,
    identity: {id: release.runtimeId, version: release.runtimeManifestSha256},
    runtime: {
      analyze: (task, progress, signal) => withRuntime(runtime => runtime.analyze(task, progress, signal)),
      presentReport: (report, context) => withRuntime(runtime => runtime.presentReport(report, context)),
      cancel: id => engine?.cancel(id),
      dispose: () => {disposed = true; engine?.dispose();},
    },
    live: createBrowserLiveRuntime({runtime: {reserveLive: signal => reserveLive(signal)}, manifestUrl: release.runtimeManifestUrl, finalize}),
    metadata: async (config, preferences) => {
      const reports = (await store.listSessions()).slice(0, 100).map(session => session.result);
      return withRuntime(runtime => runtime.practice(reports, config, preferences));
    },
    dispose: () => store.close(),
  };
}
