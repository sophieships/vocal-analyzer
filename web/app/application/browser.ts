import catalogData from './catalog.json';
import { ANALYSIS_MAX_SECONDS, checkAnalysisLength } from './audio-length';
import { ApplicationError, validate, validateSettings } from './contracts';
import { catalogDefaults } from './catalog-defaults';
import type { AnalysisReport, AnalysisSettings, Contracts, ErrorInfo } from './contracts';
import { analysisTask, inputHashes, jobProvenance } from './job-provenance';
import type { AnalysisSource } from './job-provenance';
import { createRequestCache } from './request-cache';
import { settleUnchosenGoalProfile } from './goal-settlement';
import { resolveTargets } from './targets';
import { audioArtifact } from './operations';
import { analyzableFile } from './upload-formats';
import { browserPracticeRecords } from '../adapters/browser-practice-records';
import type { ApplicationOperations, JobEvent, LiveCapture, TranscriptSource } from './operations';
import { validatePreferencesPatch } from '../storage/preferences';
import { sha256 } from '../storage/blobs';
import type { BrowserStore } from '../storage/store';
import type { AnalysisProvenance } from '../storage/types';
import type { BrowserAnalysisRuntime, AnalysisTask, TranscriptEditInput } from '../worker/scheduler';
import { editConsumer, editToAnalyze, noEditedTranscript, saveTranscriptEdit } from './browser-transcript';

export interface BrowserContext {
  store: BrowserStore;
  runtime: Pick<BrowserAnalysisRuntime, 'analyze' | 'presentReport' | 'cancel' | 'dispose'>;
  identity: AnalysisProvenance['runtime'];
  models?: AnalysisProvenance['models'];
  live?: Pick<ApplicationOperations, 'startLive'>;
  beforeAnalysis?: (task: AnalysisTask, signal: AbortSignal) => Promise<AnalysisTask>;
  /** Saves the session's speaker vector; resolves to the failure the completed job records, or null. */
  saveSpeakerVector?: (session: Contracts['Session'], task: AnalysisTask) => Promise<ErrorInfo | null>;
  /** Asks the browser to keep stored recordings when the device runs low on space. */
  requestPersistence?: () => Promise<unknown>;
  capabilities?: () => Promise<Contracts['AppConfig']['capabilities']>;
  /** Builds the exercise library from saved reports with the analysis runtime, which downloads it when it is not on this device. */
  exercises: (reports: AnalysisReport[], context: Pick<AnalysisTask, 'config' | 'preferences'>) => Promise<Contracts['ExerciseLibrary']>;
  /** The edited transcript the analysis runtime's Python makes of a save, which downloads the runtime when it is not on this device. */
  editTranscript: (input: TranscriptEditInput) => Promise<Contracts['EditedTranscript']>;
  references?: Pick<ApplicationOperations, 'listReferences' | 'createReference' | 'deleteReference' | 'similarityTrajectory'>;
  dispose?(): void;
}
export interface BrowserApplication extends ApplicationOperations {
  dispose(): void;
}
const defaults = catalogDefaults;
const unavailable = (feature: string): never => { throw new ApplicationError('CAPABILITY_UNAVAILABLE', `${feature} is unavailable in this browser.`); };
const failure = (error: unknown): ErrorInfo => error instanceof ApplicationError
  ? { code: error.code, message: error.message, details: error.details }
  : { code: 'ANALYSIS_FAILED', message: error instanceof Error ? error.message : String(error) };

/** Durable original recordings precede claims; worker generations fence every completion. */
export function createBrowserApplication(context: BrowserContext | Promise<BrowserContext>): BrowserApplication {
  const owner = crypto.randomUUID();
  const ready = Promise.resolve(context).then(value => { current = value; return value; });
  let current: BrowserContext | undefined;
  let revision: number | undefined;
  let closed = false;
  const active = new Map<string, AbortController>();
  const listeners = new Map<string, Set<(event: JobEvent) => void>>();
  const progress = new Map<string, Contracts['JobProgress']>();
  // Holds the exercise library until the saved sessions, goal or targets change, in this tab or another one.
  const exercises = createRequestCache();
  const emit = (id: string, event: JobEvent) => { for (const callback of listeners.get(id) ?? []) callback(event); };
  async function contextForUse() {
    if (closed) throw new ApplicationError('APPLICATION_CLOSED', 'The browser application is closed.');
    return ready;
  }
  async function publish(id: string) {
    try {
      const job = await (await contextForUse()).store.getJob(id);
      if (job.status === 'done') emit(id, { type: 'done', jobId: id });
      else if (job.status === 'error') emit(id, { type: 'error', error: job.error ?? { code: 'ANALYSIS_FAILED', message: 'Analysis failed.' } });
      else emit(id, { type: 'progress', progress: progress.get(id) ?? { phase: job.status, fraction: 0, message: job.progress ?? job.status, filename: job.filename ?? null } });
    } catch (error) { emit(id, { type: 'error', error: failure(error) }); }
  }
  let unsubscribe: (() => void) | undefined;
  // Operations reject with the same context error; this reports failures of the startup work itself.
  ready.then(async ({store}) => {
    if (closed) return;
    unsubscribe = store.subscribe(change => {
      if (change.kind === 'sessions' || change.kind === 'preferences' || (change.kind === 'settings' && change.id === 'app-config')) exercises.clear();
      if (change.kind === 'jobs') {
        for (const id of change.id ? [change.id] : listeners.keys()) void publish(id);
      }
    });
    for (const job of await store.listJobs()) if (job.status === 'queued') void run(job.id);
  }).catch(error => console.error('The browser application could not start its saved analysis queue.', error));

  async function run(id: string): Promise<void> {
    if (active.has(id) || closed) return;
    const controller = new AbortController();
    active.set(id, controller);
    let heartbeat: ReturnType<typeof setInterval> | undefined;
    let claim: Awaited<ReturnType<BrowserStore['claimJob']>> = null;
    let ctx: BrowserContext | undefined;
    try {
      ctx = await contextForUse();
      claim = await ctx.store.claimJob(id, owner);
      if (!claim) return;
      const generation = claim.generation;
      const {store, runtime} = ctx;
      heartbeat = setInterval(() => {
        void store.renewClaim(id, generation, owner).then(owned => {
          if (!owned) controller.abort();
        }, () => controller.abort());
      }, 20_000);
      let task = analysisTask(id, claim, ctx.identity);
      const edited = await editToAnalyze(store, claim.job, claim.provenance.rerun_of);
      const takenAt = new Date(store.now()).toISOString();
      if (edited) task.editedTranscript = edited;
      if (ctx.beforeAnalysis) task = await ctx.beforeAnalysis(task, controller.signal);
      const result = validate('AnalysisReport', await runtime.analyze(task, update => { progress.set(id, update); emit(id, {type: 'progress', progress: update}); }, controller.signal));
      const session: Contracts['Session'] = {
        id, filename: claim.job.filename ?? null, label: claim.job.label ?? null,
        timestamp: claim.job.timestamp ?? claim.job.created_at ?? new Date().toISOString(),
        has_audio: true, result,
      };
      const speakerVectorError = await ctx.saveSpeakerVector?.(session, task) ?? null;
      const consumer = edited ? editConsumer(id, result, takenAt) : undefined;
      if (!await store.completeJob(id, generation, owner, session, task.modelProvenance, speakerVectorError, consumer)) await publish(id);
    } catch (error) {
      if (ctx && claim) {
        try { if (!await ctx.store.failJob(id, claim.generation, owner, failure(error))) await publish(id); }
        catch (saveError) { emit(id, { type: 'error', error: failure(saveError) }); }
      } else emit(id, { type: 'error', error: failure(error) });
    } finally {
      clearInterval(heartbeat);
      await claim?.release();
      active.delete(id);
      progress.delete(id);
    }
  }
  async function enqueue(upload: File, settings: AnalysisSettings, mode: 'queued' | 'held' = 'queued', label: string | null = null, recordId?: string, source: AnalysisSource = {}, transcriptSource?: TranscriptSource) {
    validateSettings(settings);
    if (recordId !== undefined) validate('RecordId', recordId);
    const {store, identity, models, requestPersistence} = await contextForUse();
    const file = await analyzableFile(upload);
    await checkAnalysisLength(file);
    const provenance = jobProvenance(defaults.profiles, settings, await operations.getConfig(), (await readPreferences()).value, identity, models ?? [], await inputHashes(upload, file, source, sha256));
    const id = crypto.randomUUID();
    const now = new Date().toISOString();
    const accepted = await store.createJob({id, status: mode, kind: 'analyze', filename: file.name, label, timestamp: source.recordedAt ?? now, created_at: now, updated_at: now, input: {settings, ...(recordId ? { record_id: recordId } : {}), ...(transcriptSource ? { transcript_source: transcriptSource } : {})}, error: null}, file, provenance);
    // A failed request leaves storage best-effort; the recording is already saved.
    if (requestPersistence) void requestPersistence().catch(error => console.warn('Persistent storage request failed', error));
    if (mode === 'queued' && accepted === id) void run(id);
    return {job_id: accepted};
  }
  /**
   * Reads preferences without changing the revision that `patchPreferences` checks. Only the
   * public `getPreferences` and a successful patch set that revision, so a write is accepted only
   * when it is based on the latest preferences the caller has read. Reads made for targets,
   * exercises, reports or job provenance must not mark a stale edit form as current.
   */
  async function readPreferences() {
    const snapshot = await (await contextForUse()).store.getPreferences();
    return {snapshot, value: {...structuredClone(defaults.preferences), ...snapshot.value}};
  }
  const operations: BrowserApplication = {
    async getProfiles() { return structuredClone(defaults.profiles); },
    async getConfig() {
      const ctx = await contextForUse();
      const stored = await settleUnchosenGoalProfile(ctx.store, defaults.config);
      return validate('AppConfig', {...structuredClone(defaults.config), ...stored, capabilities: ctx.capabilities ? await ctx.capabilities() : defaults.config.capabilities});
    },
    async updateConfig(update) {
      validate('ConfigUpdate', update);
      const config = await operations.getConfig();
      if (update.goal_profile != null && !defaults.profiles.profiles.some(profile => profile.key === update.goal_profile)) throw new ApplicationError('PROFILE_INVALID', 'Unknown goal profile.');
      if (update.whisper_model != null || update.whisper_backend != null) unavailable('Native transcription settings');
      if (update.goal_profile != null) {config.goal_profile = update.goal_profile; config.goal_profile_chosen = true; config.goal_profile_origin = null; config.analysis_settings.goal_profile = validateSettings({goal_profile: update.goal_profile}).goal_profile;}
      if (update.show_classification != null) config.show_classification = update.show_classification;
      const {pitch_floor, pitch_ceiling, formant_mode, sibilant_method} = update;
      const analysisDefaults = Object.fromEntries(Object.entries({pitch_floor, pitch_ceiling, formant_mode, sibilant_method}).filter(([, value]) => value != null));
      config.analysis_settings = validateSettings({...config.analysis_settings, ...analysisDefaults});
      await (await contextForUse()).store.putSetting('app-config', config);
      return config;
    },
    async getCapabilities() { const ctx = await contextForUse(); return {environment: 'browser', analysis: true, live: !!ctx.live, cancel: true, analysisMaxSeconds: ANALYSIS_MAX_SECONDS, liveMaxSeconds: ANALYSIS_MAX_SECONDS, optional: (await operations.getConfig()).capabilities}; },
    async getPreferences() {
      const {snapshot, value} = await readPreferences();
      revision = snapshot.revision;
      return value;
    },
    async patchPreferences(patch) {
      validatePreferencesPatch(patch);
      if (revision === undefined) await operations.getPreferences();
      const result = await (await contextForUse()).store.patchPreferences(patch, revision!);
      revision = result.revision;
      return {...structuredClone(defaults.preferences), ...result.value};
    },
    async getTargets() {
      return resolveTargets(await operations.getConfig(), (await readPreferences()).value);
    },
    async getExercises(runtimeUsable) {
      const ctx = await contextForUse();
      const library = await exercises.read('library', async () => {
        const analyses = (await ctx.store.listSessionSummaries()).flatMap(({analysis}) => analysis ? [{analysis}] : []);
        const config = await operations.getConfig();
        const preferences = (await readPreferences()).value;
        // Without saved recordings or a saved pitch anchor the library is the catalog's: no runtime needed.
        if (!analyses.length && preferences.target_overrides?.pitch?.anchor == null) return defaults.exercises[config.goal_profile];
        if (!await runtimeUsable()) throw new ApplicationError('CANCELLED', 'The exercise list needs the analysis runtime, which is not downloaded.');
        return ctx.exercises(analyses.slice(0, 100), {config, preferences});
      }, Infinity) as Contracts['ExerciseLibrary'];
      return structuredClone(library);
    },
    async listSessions() {
      const ctx = await contextForUse();
      const {store} = ctx;
      const sessions = await store.listSessionSummaries();
      const targets = await operations.getTargets();
      const jobs = await store.listJobs();
      return {items: sessions.map(row => row.summary), next_cursor: null,
      errored: jobs.filter(job => job.status === 'error').map(job => ({id: job.id, label: job.label ?? null, filename: job.filename ?? null, timestamp: job.timestamp ?? job.created_at ?? '', error: job.error?.message ?? 'Analysis failed.', code: job.error?.code ?? null, has_audio: true})), ...targets};
    },
    async getSession(id) {
      const ctx = await contextForUse();
      const {session, editedTranscript} = await ctx.store.getSessionRecord(id);
      return {...session, edited_transcript: editedTranscript ?? null, result: session.result && await ctx.runtime.presentReport(session.result, {config: await operations.getConfig(), preferences: (await readPreferences()).value})};
    },
    async deleteSession(id) { const ctx = await contextForUse(); active.get(id)?.abort(); ctx.runtime.cancel(id); await ctx.store.deleteSession(id); },
    async sessionAudio(id) { return audioArtifact(await (await contextForUse()).store.sessionAudio(id)); },
    async jobAudio(id) { return audioArtifact(await (await contextForUse()).store.jobAudio(id)); },
    startAnalysis(file, settings, original) { return enqueue(file, settings, 'queued', null, undefined, {original}); },
    finalizeRecording(file, settings, mode, label, recordId) { return enqueue(file, settings, mode === 'hold' ? 'held' : 'queued', label ?? null, recordId); },
    // A rerun's job input names its transcript source, as the installed job's does (JOB_CONTEXT_KEYS).
    async rerunSession(id, settings, transcriptSource = 'whisper') {
      const ctx = await contextForUse();
      const {session: original, editedTranscript} = await ctx.store.getSessionRecord(id);
      if (transcriptSource === 'edited' && !editedTranscript) throw noEditedTranscript();
      return enqueue(new File([await ctx.store.sessionAudio(id)], original.filename ?? 'recording.wav'), settings, 'queued', original.label, undefined, {sha256: original.result?.provenance?.input_sha256 ?? null, rerunOf: id, recordedAt: original.timestamp}, transcriptSource);
    },
    async putSessionTranscript(id, words, runtimeUsable) {
      const ctx = await contextForUse();
      return saveTranscriptEdit(ctx.store, ctx.editTranscript, id, words, runtimeUsable);
    },
    async submitHeldJob(id) {
      const {store} = await contextForUse();
      // A completed analysis restored from a backup keeps only its session; it answers as the server's done job does.
      const job = await store.getJob(id).catch(async (error: unknown) => {
        if (await store.hasAnalysis(id)) throw new ApplicationError('JOB_STATE', 'This recording was already submitted.', 409, {status: 'done'});
        throw error;
      });
      if (job.status === 'error') await store.retryJob(id); else await store.submitHeldJob(id);
      void run(id);
      return {job_id: id};
    },
    async getJob(id) { return (await contextForUse()).store.getJob(id); },
    async listActiveJobs() {
      const jobs = await (await contextForUse()).store.listJobs();
      return {items: jobs.filter(job => ['queued', 'analyzing', 'transcribing'].includes(job.status)).map(job => ({
        id: job.id, name: job.label || job.filename || job.id, session_id: job.id,
        phase: progress.get(job.id)?.phase ?? job.status, fraction: progress.get(job.id)?.fraction ?? 0,
      }))};
    },
    async hasAnalysis(id) { return (await contextForUse()).store.hasAnalysis(id); },
    watchJob(id, callback) {
      let callbacks = listeners.get(id); if (!callbacks) {callbacks = new Set(); listeners.set(id, callbacks);} callbacks.add(callback);
      void publish(id);
      return {close() {callbacks.delete(callback); if (!callbacks.size) listeners.delete(id);}};
    },
    async cancelJob(id) {const ctx = await contextForUse(); await ctx.store.cancelJob(id); active.get(id)?.abort(); ctx.runtime.cancel(id);},
    startLive(config, callback, finalize, settings): LiveCapture {
      if (!current) throw new ApplicationError('APPLICATION_LOADING', 'The browser application is still loading.');
      if (!current.live) return unavailable('Live analysis');
      return current.live.startLive(config, callback, finalize, settings);
    },
    ...browserPracticeRecords(async () => (await contextForUse()).store),
    async listReferences() {const ctx = await contextForUse(); return ctx.references ? ctx.references.listReferences() : {references: []};},
    async createReference(name, file) { const ctx = await contextForUse(); return ctx.references ? ctx.references.createReference(name, file) : unavailable('Speaker enrollment'); },
    async deleteReference(name) { const ctx = await contextForUse(); if (!ctx.references) return unavailable('Speaker enrollment'); await ctx.references.deleteReference(name); },
    async similarityTrajectory(reference) {const ctx = await contextForUse(); return ctx.references ? ctx.references.similarityTrajectory(reference) : unavailable('Speaker similarity');},
    async authStatus() {return {required: false};}, async checkAuth() {return {ok: true};},
    async getDocsLinks() {return validate('DocsLinks', catalogData.docs_links);},
    async getEvidenceStatus() {return validate('EvidenceCatalog', catalogData.evidence);},
    async getBenchmarkHistory() {return unavailable('Native benchmark history');},
    async getBenchmarkRun() {return unavailable('Native benchmark history');},
    async getBenchmarkResults() {return unavailable('Native benchmark results');},
    async getBenchmarkPerformance() {return unavailable('Native benchmark performance');},
    async getBenchmarkTolerances() {return unavailable('Native benchmark tolerances');},
    async compareBenchmarks() {return unavailable('Native benchmark comparison');},
    dispose() {closed = true; unsubscribe?.(); for (const controller of active.values()) controller.abort(); current?.runtime.dispose(); current?.dispose?.(); listeners.clear();},
  };
  return operations;
}
