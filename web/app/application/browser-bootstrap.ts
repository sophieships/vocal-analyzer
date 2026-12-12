import { ApplicationError } from './contracts';
import type { BrowserContext } from './browser';
import type { AnalysisSettings } from './contracts';
import { openBrowserStore } from '../storage/store';
import { BrowserAnalysisRuntime } from '../worker/scheduler';
import { createBrowserLiveRuntime } from '../worker/live-capture';
import { openTakeLog } from '../storage/takes';
import { PackageInstaller } from '../packages/installer';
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
  void packages
    .removeUnusedRuntimes('')
    .catch((error) => console.warn('Runtime cleanup failed', error));
  const runtime = new BrowserAnalysisRuntime();
  const speaker = new BrowserSpeakerInference({ packages, runtime });
  const history = new BrowserSpeakerHistory(store, speaker);
  return {
    store,
    identity: { id: 'vocal-core-wasm', version: release.releaseId },
    core: () => import('../worker/live-core').then((module) => module.liveCore()),
    runtime: {
      analyze: (task, progress, signal) => runtime.analyze(task, progress, signal),
      prepare: (task) => runtime.prepare(task),
      cancel: (id) => runtime.cancel(id),
      dispose: () => {
        speaker.cancel();
        runtime.dispose();
      },
    },
    live: createBrowserLiveRuntime({
      runtime,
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
    editTranscript: (input) => runtime.editTranscript(input),
    // Asked when a recording is saved, because the browser may otherwise delete stored recordings.
    requestPersistence: () => storageUsage(true),
    device: createDeviceOperations({
      store,
      packages,
      release,
      speaker,
    }),
    dispose: () => {
      store.close();
      takes.close();
    },
  };
}
