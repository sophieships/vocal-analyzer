import { ApplicationError } from './contracts';
import type { BrowserContext } from './browser';
import type { AnalysisSettings } from './contracts';
import { openBrowserStore } from '../storage/store';
import { BrowserAnalysisRuntime } from '../worker/scheduler';
import { createBrowserLiveRuntime } from '../worker/live-capture';
import { PackageInstaller } from '../packages/installer';
import type { PackageLease } from '../packages/installer';
import { registerPackageWorker } from '../packages/register';
import { BrowserSpeakerInference } from '../inference/speaker';
import { speakerAnalysisHooks } from '../inference/speaker-analysis';
import { BrowserSpeakerHistory } from '../inference/speaker-history';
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
  let lease: PackageLease | undefined;
  let engine: BrowserAnalysisRuntime | undefined;
  let loading: Promise<BrowserAnalysisRuntime> | undefined;
  let disposed = false;
  async function runtime(): Promise<BrowserAnalysisRuntime> {
    if (disposed) throw new ApplicationError('APPLICATION_CLOSED', 'The browser application is closed.');
    if (engine) return engine;
    if (!loading) {
      loading = (async () => {
        await registerPackageWorker();
        if (!await packages.status(release.runtimeId)) await packages.install(release.runtimeManifestUrl, {expectedManifestSha256: release.runtimeManifestSha256});
        lease = await packages.acquire(release.runtimeId);
        if (!('application' in lease.manifest)) throw new ApplicationError('RELEASE_INVALID', 'The selected package is not an acoustic runtime.');
        if (disposed) {lease.release(); throw new ApplicationError('APPLICATION_CLOSED', 'The browser application is closed.');}
        engine = new BrowserAnalysisRuntime({manifestUrl: lease.manifestUrl, expectedApplicationSha256: lease.manifest.application.sha256});
        return engine;
      })().catch(error => {loading = undefined; lease?.release(); lease = undefined; throw error;});
    }
    return loading;
  }
  const reserveLive = async (signal?: AbortSignal) => (await runtime()).reserveLive(signal);
  const runtimeIdentity = () => {
    if (!lease || !('application' in lease.manifest)) throw new ApplicationError('RUNTIME_UNAVAILABLE', 'The acoustic package has no active lease.');
    return { manifestUrl: lease.manifestUrl, expectedApplicationSha256: lease.manifest.application.sha256 };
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
      analyze: async (task, progress, signal) => (await runtime()).analyze(task, progress, signal),
      presentReport: async (report, context) => (await runtime()).presentReport(report, context),
      cancel: id => engine?.cancel(id),
      dispose: () => {disposed = true; speaker.cancel(); engine?.dispose(); lease?.release();},
    },
    live: createBrowserLiveRuntime({ runtime: { reserveLive },
      get manifestUrl() { return runtimeIdentity().manifestUrl; },
      get expectedApplicationSha256() { return runtimeIdentity().expectedApplicationSha256; }, finalize }),
    ...speakerAnalysisHooks(speaker, history),
    capabilities: async () => {
      const capability = await speaker.capability();
      return {
        transcription: { faster_whisper: false, mlx: false },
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
      similarityTrajectory: async reference => history.trajectory((await store.listSessions()).map(session => session.id), reference),
    },
    metadata: async (config, preferences) => (await runtime()).practice((await store.listSessions()).slice(0, 100).map(session => session.result), config, preferences),
    dispose: () => store.close(),
  };
}
