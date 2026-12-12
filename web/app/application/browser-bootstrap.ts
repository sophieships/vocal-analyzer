import { ApplicationError } from './contracts';
import type { BrowserContext } from './browser';
import type { AnalysisSettings } from './contracts';
import { openBrowserStore } from '../storage/store';
import { BrowserAnalysisRuntime } from '../worker/scheduler';
import { createBrowserLiveRuntime } from '../worker/live-capture';
import { openTakeLog } from '../storage/takes';
import { PackageDamagedError, PackageInstaller } from '../packages/installer';
import { PackageNotInstalledError } from '../packages/errors';
import type { InstallProgress, PackageLease } from '../packages/installer';
import type { LiveLease } from '../worker/scheduler';
import { registerPackageWorker } from '../packages/register';
import { BrowserSpeakerInference } from '../inference/speaker';
import { recomputeFailedSpeakerVectors, speakerAnalysisHooks } from '../inference/speaker-analysis';
import { BrowserSpeakerHistory } from '../inference/speaker-history';
import { SPEAKER_PACKAGE_ID } from '../inference/speaker-identity';
import { showReleaseLinks } from './release-links';
import { storageUsage } from '../storage/blobs';
import {
  createDeviceOperations,
  type DeviceOperations,
  type SpeakerPackageRelease,
} from './device';

interface BrowserRelease {
  schema_version: 1;
  releaseId: string;
  runtimeManifestUrl: string;
  runtimeManifestSha256: string;
  runtimeId: string;
  runtimeTransferBytes: Record<string, number>;
  noticesUrl: string;
  sourcesUrl: string;
  speakerPackage?: SpeakerPackageRelease;
}
const byteCounts = (value: unknown) =>
  !!value &&
  typeof value === 'object' &&
  Object.values(value).every((bytes) => Number.isSafeInteger(bytes) && (bytes as number) >= 0);
// The speaker package the release publishes (web/deploy/assemble.mjs), when it is the one this
// application's speaker inference pins; Settings offers no other.
function speakerPackageDescriptor(value: unknown): SpeakerPackageRelease | undefined {
  if (value === undefined) return undefined;
  const entry = (value && typeof value === 'object' ? value : {}) as Partial<SpeakerPackageRelease>;
  if (
    typeof entry.packageId !== 'string' ||
    typeof entry.manifestUrl !== 'string' ||
    !/^[a-f0-9]{64}$/.test(entry.manifestSha256 ?? '') ||
    !Number.isSafeInteger(entry.downloadBytes) ||
    (entry.downloadBytes as number) < 0
  ) {
    throw new ApplicationError('RELEASE_INVALID', 'The speaker package metadata is invalid.');
  }
  const manifestUrl = new URL(entry.manifestUrl, location.href);
  if (manifestUrl.origin !== location.origin)
    throw new ApplicationError(
      'RELEASE_INVALID',
      'The speaker package must be hosted on this origin.'
    );
  if (entry.packageId !== SPEAKER_PACKAGE_ID) return undefined;
  return { ...entry, manifestUrl: manifestUrl.href } as SpeakerPackageRelease;
}
function releaseDescriptor(value: unknown): BrowserRelease {
  if (!value || typeof value !== 'object')
    throw new ApplicationError('RELEASE_INVALID', 'Browser release metadata is missing.');
  const entry = value as Partial<BrowserRelease>;
  if (
    entry.schema_version !== 1 ||
    !entry.releaseId ||
    !entry.runtimeId ||
    !entry.runtimeManifestUrl ||
    !entry.runtimeManifestSha256 ||
    !/^[a-f0-9]{64}$/.test(entry.runtimeManifestSha256) ||
    !byteCounts(entry.runtimeTransferBytes) ||
    !entry.noticesUrl ||
    !entry.sourcesUrl
  ) {
    throw new ApplicationError('RELEASE_INVALID', 'Browser release metadata is invalid.');
  }
  const [runtimeManifestUrl, noticesUrl, sourcesUrl] = [
    entry.runtimeManifestUrl,
    entry.noticesUrl,
    entry.sourcesUrl,
  ].map((value) => new URL(value, location.href));
  if ([runtimeManifestUrl, noticesUrl, sourcesUrl].some((url) => url.origin !== location.origin)) {
    throw new ApplicationError(
      'RELEASE_INVALID',
      'The analyzer and its source must be hosted on this origin.'
    );
  }
  return {
    ...entry,
    runtimeManifestUrl: runtimeManifestUrl.href,
    noticesUrl: noticesUrl.href,
    sourcesUrl: sourcesUrl.href,
    speakerPackage: speakerPackageDescriptor(entry.speakerPackage),
  } as BrowserRelease;
}

export async function openBrowserContext(
  finalize: (
    file: File,
    settings: AnalysisSettings,
    mode: 'hold' | 'analyze',
    label?: string,
    recordId?: string
  ) => Promise<{ job_id: string }>
): Promise<BrowserContext & { device: DeviceOperations }> {
  const store = await openBrowserStore();
  const takes = await openTakeLog();
  const response = await fetch('/release.json', { cache: 'no-cache' });
  if (!response.ok)
    throw new ApplicationError(
      'RELEASE_UNAVAILABLE',
      `Browser release metadata could not be loaded (${response.status}).`
    );
  const release = releaseDescriptor(await response.json());
  const releaseLinks = document.getElementById('release-links');
  if (!releaseLinks) throw new Error('The page has no place for the source and license links.');
  showReleaseLinks(releaseLinks, release);
  const packages = new PackageInstaller();
  let engine: BrowserAnalysisRuntime | undefined;
  // The runtime the acoustic worker loads for analyses and speaker jobs, set by the first lease of
  // the installed analyzer. Live takes run on the live core the page ships with and need none.
  let engineIdentity: { manifestUrl: string; expectedApplicationSha256: string } | undefined;
  let registered: Promise<unknown> | undefined;
  let pruned = false;
  let disposed = false;
  const downloadListeners = new Set<(progress: InstallProgress) => void>();
  // The next acquire verifies the runtime again and reinstalls it if it is damaged.
  const runtimeRejected = () => packages.changed(release.runtimeId);
  const closed = () =>
    new ApplicationError('APPLICATION_CLOSED', 'The browser application is closed.');
  // The release names its runtime by manifest hash. An installed package with the same identity
  // but other contents, or one that no longer verifies, is installed again.
  async function acquireRuntime(): Promise<PackageLease> {
    try {
      const lease = await packages.acquire(release.runtimeId);
      if (lease.manifestSha256 === release.runtimeManifestSha256) return lease;
      lease.release();
    } catch (error) {
      if (!(error instanceof PackageNotInstalledError || error instanceof PackageDamagedError))
        throw error;
    }
    await packages.install(release.runtimeManifestUrl, {
      packageId: release.runtimeId,
      expectedManifestSha256: release.runtimeManifestSha256,
      transferBytes: release.runtimeTransferBytes,
      onProgress: (update) => {
        for (const listener of downloadListeners) listener(update);
      },
    });
    const lease = await packages.acquire(release.runtimeId);
    if (lease.manifestSha256 !== release.runtimeManifestSha256) {
      lease.release();
      throw new ApplicationError(
        'RELEASE_INVALID',
        "Another version of the analyzer replaced this release's."
      );
    }
    return lease;
  }
  const runtimeIdentity = () => {
    if (!engineIdentity)
      throw new ApplicationError('RUNTIME_UNAVAILABLE', 'The analyzer is not loaded.');
    return engineIdentity;
  };
  // One acoustic worker runs live takes, analyses and speaker jobs, one at a time. It reads the
  // runtime identity only when it posts an analysis, which a lease of the analyzer precedes.
  function acousticEngine(): BrowserAnalysisRuntime {
    if (disposed) throw closed();
    engine ??= new BrowserAnalysisRuntime({
      get manifestUrl() {
        return runtimeIdentity().manifestUrl;
      },
      get expectedApplicationSha256() {
        return runtimeIdentity().expectedApplicationSha256;
      },
      onPackageFailure: runtimeRejected,
    });
    return engine;
  }
  // The runtime package lease is held for one analysis or speaker job, so the package can be
  // removed or replaced while the application is idle or a live take runs. The acoustic worker
  // keeps the runtime it has already loaded and verified.
  async function leaseRuntime(): Promise<{ lease: PackageLease; engine: BrowserAnalysisRuntime }> {
    if (disposed) throw closed();
    registered ??= registerPackageWorker().catch((error) => {
      registered = undefined;
      throw error;
    });
    await registered;
    const lease = await acquireRuntime();
    try {
      if (!('application' in lease.manifest))
        throw new ApplicationError('RELEASE_INVALID', 'The selected download is not the analyzer.');
      engineIdentity ??= {
        manifestUrl: lease.manifestUrl,
        expectedApplicationSha256: lease.manifest.application.sha256,
      };
      const runtime = acousticEngine();
      if (!pruned) {
        pruned = true;
        void packages
          .removeUnusedRuntimes(release.runtimeId)
          .catch((error) => console.warn('Removing old analyzers failed:', error));
      }
      return { lease, engine: runtime };
    } catch (error) {
      lease.release();
      throw error;
    }
  }
  async function withRuntime<T>(
    operation: (runtime: BrowserAnalysisRuntime) => Promise<T>
  ): Promise<T> {
    const { lease, engine: runtime } = await leaseRuntime();
    try {
      return await operation(runtime);
    } finally {
      lease.release();
    }
  }
  // Speaker jobs run Python in the acoustic worker, so their lease holds the analyzer.
  async function reserveWithRuntime(signal?: AbortSignal): Promise<LiveLease> {
    const { lease, engine: runtime } = await leaseRuntime();
    try {
      const live = await runtime.reserveLive(signal);
      return {
        ...live,
        release: (reusable) => {
          live.release(reusable);
          lease.release();
        },
      };
    } catch (error) {
      lease.release();
      throw error;
    }
  }
  const speaker = new BrowserSpeakerInference({
    packages,
    runtime: { reserveLive: reserveWithRuntime },
    get manifestUrl() {
      return runtimeIdentity().manifestUrl;
    },
    get expectedApplicationSha256() {
      return runtimeIdentity().expectedApplicationSha256;
    },
  });
  const history = new BrowserSpeakerHistory(store, speaker);
  // A visitor who installed an earlier release's runtime agreed to the analyzer, so this release's
  // runtime, mostly copied from the stored one, is fetched now while the page is online. The
  // earlier runtime then goes at once: left until the first analysis, it would let Settings'
  // Remove of this runtime keep the agreement.
  void packages
    .installed({
      packageId: release.runtimeId,
      expectedManifestSha256: release.runtimeManifestSha256,
    })
    .then(async (installed) => {
      if (installed || !(await packages.storesOtherRuntime(release.runtimeId))) return;
      (await acquireRuntime()).release();
      await packages.removeUnusedRuntimes(release.runtimeId);
    })
    .catch((error) => console.warn('Updating the acoustic runtime failed:', error));
  return {
    store,
    identity: { id: release.runtimeId, version: release.runtimeManifestSha256 },
    core: () => import('../worker/live-core').then((module) => module.liveCore()),
    runtime: {
      analyze: (task, progress, signal) =>
        withRuntime((runtime) => runtime.analyze(task, progress, signal)),
      presentReport: (report, context) =>
        withRuntime((runtime) => runtime.presentReport(report, context)),
      cancel: (id) => engine?.cancel(id),
      dispose: () => {
        disposed = true;
        speaker.cancel();
        engine?.dispose();
      },
    },
    // A live take needs no analyzer: Practice runs before the download, and Save asks for it.
    live: createBrowserLiveRuntime({
      runtime: { reserveLive: async (signal) => acousticEngine().reserveLive(signal) },
      finalize,
      takes,
    }),
    ...speakerAnalysisHooks(speaker, history),
    capabilities: async () => {
      const capability = await speaker.capability();
      return {
        transcription: { faster_whisper: false, mlx: false },
        speaker_similarity: {
          onnxruntime: capability.state !== 'unsupported',
          model_present: capability.state === 'available',
          available: capability.state === 'available',
          uninstalled: capability.state === 'uninstalled',
          incompatible: capability.state === 'incompatible',
          unsupported: capability.state === 'unsupported',
          failed: capability.state === 'failed',
          // No control names an enrolled reference for an analysis or Progress yet, so
          // Settings hides enrollment; stored references stay in the profile.
          references: false,
        },
      };
    },
    references: {
      listReferences: () => history.listReferences(),
      createReference: async (name, file) => {
        const reference = await history.enroll(file, name);
        return {
          name: reference.name,
          created_at: reference.created_at,
          embedding_model_name: reference.speaker.model_name,
          embedding_model_version: reference.speaker.model_version,
        };
      },
      deleteReference: (name) => history.deleteReference(name),
      similarityTrajectory: async (reference) => {
        await recomputeFailedSpeakerVectors(store, speaker, history);
        return history.trajectory(await store.listSessionIds(), reference);
      },
    },
    exercises: (reports, context) => withRuntime((runtime) => runtime.exercises(reports, context)),
    editTranscript: (input) => withRuntime((runtime) => runtime.editTranscript(input)),
    // Asked when a recording is saved, because the browser may otherwise delete stored recordings.
    requestPersistence: () => storageUsage(true),
    device: createDeviceOperations({
      store,
      packages,
      release,
      watchRuntimeDownload: (listener) => {
        downloadListeners.add(listener);
        return () => downloadListeners.delete(listener);
      },
      downloadRuntime: async () => {
        (await acquireRuntime()).release();
      },
      speaker,
    }),
    dispose: () => {
      store.close();
      takes.close();
    },
  };
}
