import { ApplicationError } from './contracts';
import type { BrowserContext } from './browser';
import type { AnalysisSettings } from './contracts';
import { openBrowserStore } from '../storage/store';
import { BrowserAnalysisRuntime } from '../worker/scheduler';
import type { AnalysisTask, LiveLease } from '../worker/scheduler';
import { createBrowserLiveRuntime } from '../worker/live-capture';
import { PackageInstaller } from '../packages/installer';
import type { PackageLease } from '../packages/installer';
import { registerPackageWorker } from '../packages/register';
import { showReleaseLinks } from './release-links';
import { BrowserSpeakerInference } from '../inference/speaker';
import { BrowserSpeakerHistory } from '../inference/speaker-history';
import { asPipelineEmbedding, SPEAKER_IDENTITY, SPEAKER_PACKAGE_ID } from '../inference/speaker-identity';
import type { SpeakerEmbedding } from '../inference/speaker-identity';

export interface BrowserRelease {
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
const packageOwners = new Set<(id: string) => Promise<void>>();
export async function releaseBrowserPackage(id: string): Promise<void> {
  for (const release of packageOwners) await release(id);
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
  let activeOperations = 0;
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
  async function useRuntime<T>(operation: (engine: BrowserAnalysisRuntime) => Promise<T>): Promise<T> {
    activeOperations += 1;
    try { return await operation(await runtime()); }
    finally { activeOperations -= 1; }
  }
  const reserveLive = async (signal?: AbortSignal): Promise<LiveLease> => {
    activeOperations += 1;
    try {
      const owned = await (await runtime()).reserveLive(signal);
      let released = false;
      return { worker: owned.worker, release() {
        if (released) return;
        released = true;
        owned.release();
        activeOperations -= 1;
      } };
    } catch (error) { activeOperations -= 1; throw error; }
  };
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
  const embeddings = new WeakMap<AnalysisTask, SpeakerEmbedding>();
  const unload = () => { engine?.dispose(); engine = undefined; loading = undefined; lease?.release(); lease = undefined; };
  const releasePackage = async (id: string) => {
    if (id === SPEAKER_PACKAGE_ID) await speaker.unload();
    if (id === release.runtimeId) {
      if (activeOperations) throw new ApplicationError('PACKAGE_IN_USE', 'Finish or cancel active analysis before removing the acoustic package.');
      unload();
    }
  };
  packageOwners.add(releasePackage);
  return {
    store,
    identity: {id: release.runtimeId, version: release.runtimeManifestSha256},
    runtime: {
      analyze: (task, progress, signal) => useRuntime(engine => engine.analyze(task, progress, signal)),
      presentReport: (report, context) => useRuntime(engine => engine.presentReport(report, context)),
      cancel: id => engine?.cancel(id),
      dispose: () => {disposed = true; speaker.cancel(); unload();},
    },
    live: createBrowserLiveRuntime({ runtime: { reserveLive },
      get manifestUrl() { return runtimeIdentity().manifestUrl; },
      get expectedApplicationSha256() { return runtimeIdentity().expectedApplicationSha256; }, finalize }),
    beforeAnalysis: async (task, signal) => {
      task.modelProvenance = [];
      const capability = await speaker.capability();
      task.speakerUnavailableReason = capability.state === 'incompatible' ? 'embedding_model_mismatch' :
        capability.state === 'failed' ? 'inference_failed' : 'model_not_installed';
      if (capability.state !== 'available') return task;
      try {
        const embedding = await speaker.infer(task.file, signal);
        embeddings.set(task, embedding);
        task.speakerEmbedding = asPipelineEmbedding(embedding);
        task.modelProvenance = [
          { id: SPEAKER_IDENTITY.model_name, version: SPEAKER_IDENTITY.model_version, sha256: SPEAKER_IDENTITY.artifact_sha256 },
          { id: 'wespeaker-preprocessing', version: '1', sha256: SPEAKER_IDENTITY.preprocessing_id },
        ];
        if (task.settings.speaker_reference && task.settings.speaker_similarity_method !== 'off') {
          task.referenceEmbedding = asPipelineEmbedding(await history.reference(task.settings.speaker_reference));
        }
      } catch (error) {
        signal.throwIfAborted();
        embeddings.delete(task);
        task.speakerEmbedding = undefined;
        task.modelProvenance = [];
        task.speakerUnavailableReason = error instanceof ApplicationError && error.code === 'EMBEDDING_MODEL_MISMATCH'
          ? 'embedding_model_mismatch' : error instanceof ApplicationError && error.code === 'ENROLLMENT_NOT_FOUND'
            ? 'enrollment_not_found' : 'inference_failed';
      }
      return task;
    },
    beforeSessionSaved: async (session, task) => {
      const speaker = embeddings.get(task);
      if (speaker) await history.saveSession({ session_id: session.id, label: session.label ?? session.filename ?? session.id, timestamp: session.timestamp, speaker });
    },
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
    metadata: (config, preferences) => useRuntime(engine => store.listSessions().then(sessions => engine.practice(sessions.slice(0, 100).map(session => session.result), config, preferences))),
    dispose: () => { packageOwners.delete(releasePackage); store.close(); },
  };
}
