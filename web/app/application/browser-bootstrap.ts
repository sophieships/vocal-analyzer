import { ApplicationError } from './contracts';
import type { BrowserContext } from './browser';
import type { AnalysisSettings } from './contracts';
import { openBrowserStore } from '../storage/store';
import { BrowserAnalysisRuntime } from '../worker/scheduler';
import { createBrowserLiveRuntime } from '../worker/live-capture';
import { PackageInstaller } from '../packages/installer';
import type { InstallProgress, PackageLease } from '../packages/installer';
import { registerPackageWorker } from '../packages/register';
import { storageUsage } from '../storage/blobs';
import { createDeviceOperations, type DeviceOperations } from './device';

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

export async function openBrowserContext(finalize: (file: File, settings: AnalysisSettings, mode: 'hold' | 'analyze', label?: string) => Promise<{job_id: string}>): Promise<BrowserContext & {device: DeviceOperations}> {
  const store = await openBrowserStore();
  const response = await fetch('/release.json', {cache: 'no-cache'});
  if (!response.ok) throw new ApplicationError('RELEASE_UNAVAILABLE', `Browser release metadata could not be loaded (${response.status}).`);
  const release = releaseDescriptor(await response.json());
  const packages = new PackageInstaller();
  let lease: PackageLease | undefined;
  let engine: BrowserAnalysisRuntime | undefined;
  let loading: Promise<BrowserAnalysisRuntime> | undefined;
  let disposed = false;
  const downloadListeners = new Set<(progress: InstallProgress) => void>();
  async function runtime(): Promise<BrowserAnalysisRuntime> {
    if (disposed) throw new ApplicationError('APPLICATION_CLOSED', 'The browser application is closed.');
    if (engine) return engine;
    if (!loading) {
      loading = (async () => {
        await registerPackageWorker();
        if (!await packages.status(release.runtimeId)) await packages.install(release.runtimeManifestUrl, {
          packageId: release.runtimeId, expectedManifestSha256: release.runtimeManifestSha256,
          onProgress: update => { for (const listener of downloadListeners) listener(update); },
        });
        lease = await packages.acquire(release.runtimeId);
        if (!('application' in lease.manifest)) throw new ApplicationError('RELEASE_INVALID', 'The selected package is not an acoustic runtime.');
        if (disposed) {lease.release(); throw new ApplicationError('APPLICATION_CLOSED', 'The browser application is closed.');}
        engine = new BrowserAnalysisRuntime({manifestUrl: lease.manifestUrl, expectedApplicationSha256: lease.manifest.application.sha256});
        return engine;
      })().catch(error => {loading = undefined; lease?.release(); lease = undefined; throw error;});
    }
    return loading;
  }
  return {
    store,
    identity: {id: release.runtimeId, version: release.runtimeManifestSha256},
    runtime: {
      analyze: async (task, progress, signal) => (await runtime()).analyze(task, progress, signal),
      presentReport: async (report, context) => (await runtime()).presentReport(report, context),
      cancel: id => engine?.cancel(id),
      dispose: () => {disposed = true; engine?.dispose(); lease?.release();},
    },
    live: createBrowserLiveRuntime({runtime: {reserveLive: async signal => (await runtime()).reserveLive(signal)}, manifestUrl: release.runtimeManifestUrl, finalize}),
    metadata: async (config, preferences) => (await runtime()).practice((await store.listSessions()).slice(0, 100).map(session => session.result), config, preferences),
    // Asked when a recording is saved, because the browser may otherwise delete stored recordings.
    requestPersistence: () => storageUsage(true),
    device: createDeviceOperations({store, packages, release, watchRuntimeDownload: listener => {
      downloadListeners.add(listener);
      return () => downloadListeners.delete(listener);
    }}),
    dispose: () => store.close(),
  };
}
