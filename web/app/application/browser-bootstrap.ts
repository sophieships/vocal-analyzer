import { ApplicationError } from './contracts';
import type { BrowserContext } from './browser';
import type { AnalysisSettings } from './contracts';
import { openBrowserStore } from '../storage/store';
import { BrowserAnalysisRuntime } from '../worker/scheduler';
import { createBrowserLiveRuntime } from '../worker/live-capture';
import { createTakeRecovery } from '../worker/take-recovery';
import { openTakeLog } from '../storage/takes';
import { PackageDamagedError, PackageInstaller, PackageNotInstalledError } from '../packages/installer';
import type { InstallProgress, PackageLease } from '../packages/installer';
import type { LiveLease } from '../worker/scheduler';
import { registerPackageWorker } from '../packages/register';
import { BrowserSpeakerInference } from '../inference/speaker';
import { recomputeFailedSpeakerVectors, speakerAnalysisHooks } from '../inference/speaker-analysis';
import { BrowserSpeakerHistory } from '../inference/speaker-history';
import { showReleaseLinks } from './release-links';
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

export async function openBrowserContext(finalize: (file: File, settings: AnalysisSettings, mode: 'hold' | 'analyze', label?: string, recordId?: string) => Promise<{job_id: string}>): Promise<BrowserContext & {device: DeviceOperations}> {
  const store = await openBrowserStore();
  const takes = await openTakeLog();
  const response = await fetch('/release.json', {cache: 'no-cache'});
  if (!response.ok) throw new ApplicationError('RELEASE_UNAVAILABLE', `Browser release metadata could not be loaded (${response.status}).`);
  const release = releaseDescriptor(await response.json());
  const releaseLinks = document.getElementById('release-links');
  if (!releaseLinks) throw new Error('The page has no place for the source and license links.');
  showReleaseLinks(releaseLinks, release);
  const packages = new PackageInstaller();
  let engine: BrowserAnalysisRuntime | undefined;
  // The runtime the acoustic worker loaded; live capture and speaker jobs load the same one.
  let engineIdentity: {manifestUrl: string; expectedApplicationSha256: string} | undefined;
  let registered: Promise<unknown> | undefined;
  let pruned = false;
  let disposed = false;
  const downloadListeners = new Set<(progress: InstallProgress) => void>();
  // The next acquire verifies the runtime again and reinstalls it if it is damaged.
  const runtimeRejected = () => packages.changed(release.runtimeId);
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
    await packages.install(release.runtimeManifestUrl, {
      packageId: release.runtimeId, expectedManifestSha256: release.runtimeManifestSha256,
      onProgress: update => { for (const listener of downloadListeners) listener(update); },
    });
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
      if (!engine) {
        engineIdentity = {manifestUrl: lease.manifestUrl, expectedApplicationSha256: lease.manifest.application.sha256};
        engine = new BrowserAnalysisRuntime({...engineIdentity, onPackageFailure: runtimeRejected});
      }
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
      return {...live, release: reusable => {live.release(reusable); lease.release();}};
    } catch (error) {
      lease.release();
      throw error;
    }
  }
  // Read only after reserveLive resolves, which creates the engine.
  const runtimeIdentity = () => {
    if (!engineIdentity) throw new ApplicationError('RUNTIME_UNAVAILABLE', 'The acoustic runtime is not loaded.');
    return engineIdentity;
  };
  const speaker = new BrowserSpeakerInference({
    packages, runtime: { reserveLive },
    get manifestUrl() { return runtimeIdentity().manifestUrl; },
    get expectedApplicationSha256() { return runtimeIdentity().expectedApplicationSha256; },
  });
  const history = new BrowserSpeakerHistory(store, speaker);
  return {
    store,
    identity: {id: release.runtimeId, version: release.runtimeManifestSha256},
    runtime: {
      analyze: (task, progress, signal) => withRuntime(runtime => runtime.analyze(task, progress, signal)),
      presentReport: (report, context) => withRuntime(runtime => runtime.presentReport(report, context)),
      synthesize: (sketch, report, context) => withRuntime(runtime => runtime.synthesize(sketch, report, context)),
      cancel: id => engine?.cancel(id),
      dispose: () => {disposed = true; speaker.cancel(); engine?.dispose();},
    },
    live: createBrowserLiveRuntime({ runtime: { reserveLive },
      get manifestUrl() { return runtimeIdentity().manifestUrl; },
      get expectedApplicationSha256() { return runtimeIdentity().expectedApplicationSha256; }, finalize, takes,
      onPackageFailure: runtimeRejected }),
    ...speakerAnalysisHooks(speaker, history),
    capabilities: async () => {
      const capability = await speaker.capability();
      return {
        transcription: { faster_whisper: false, mlx: false },
        // The release's runtime carries klattwerk's render wheel (web/browser-runtime/build.py).
        synthesis: { klattwerk: true },
        speaker_similarity: { onnxruntime: capability.state !== 'unsupported', model_present: capability.state === 'available',
          available: capability.state === 'available', uninstalled: capability.state === 'uninstalled', incompatible: capability.state === 'incompatible',
          unsupported: capability.state === 'unsupported', failed: capability.state === 'failed' },
      };
    },
    references: {
      listReferences: () => history.listReferences(),
      createReference: async (name, file) => {
        const reference = await history.enroll(file, name);
        return { name: reference.name, created_at: reference.created_at, embedding_model_name: reference.speaker.model_name, embedding_model_version: reference.speaker.model_version };
      },
      deleteReference: name => history.deleteReference(name),
      similarityTrajectory: async reference => {
        await recomputeFailedSpeakerVectors(store, speaker, history);
        return history.trajectory(await store.listSessionIds(), reference);
      },
    },
    exercises: (reports, context) => withRuntime(runtime => runtime.exercises(reports, context)),
    // Asked when a recording is saved, because the browser may otherwise delete stored recordings.
    requestPersistence: () => storageUsage(true),
    device: createDeviceOperations({store, packages, release, takes: createTakeRecovery(takes, finalize), watchRuntimeDownload: listener => {
      downloadListeners.add(listener);
      return () => downloadListeners.delete(listener);
    }}),
    dispose: () => {store.close(); takes.close();},
  };
}
