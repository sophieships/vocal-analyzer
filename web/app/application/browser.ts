import { APP_CANCELED } from '../shared/cancellation';
import { captureSummary } from './headlines';
import catalogData from './catalog.json';
import { ANALYSIS_MAX_SECONDS, LIVE_MAX_SECONDS, checkAnalysisLength } from './audio-length';
import { ApplicationError, validate, validateSettings } from './contracts';
import { catalogDefaults } from './catalog-defaults';
import type { AnalysisSettings, Contracts } from './contracts';
import { analysisTask, inputHashes, jobProvenance } from './job-provenance';
import type { AnalysisSource } from './job-provenance';
import { createRequestCache } from './request-cache';
import { settleUnchosenGoalProfile } from './goal-settlement';
import { saveConfigUpdate } from './stored-config';
import { presentReport } from './presentation';
import { resolveTargets } from './targets';
import type { VocalCore } from '../../vocal-core/vocal-core';
import { audioArtifact } from './operations';
import { analyzableFile } from './upload-formats';
import { browserPracticeRecords } from '../adapters/browser-practice-records';
import type { ApplicationOperations, JobEvent, LiveCapture, TranscriptSource } from './operations';
import { validatePreferencesPatch } from '../storage/preferences';
import { sha256 } from '../storage/blobs';
import { ARCHIVE_LIMITS } from '../storage/archive-format';
import type { AnalysisProvenance } from '../storage/types';
import {
  captured,
  type BrowserAnalysisRuntime,
  type TranscriptEditInput,
} from '../worker/scheduler';
import { noEditedTranscript, saveTranscriptEdit } from './browser-transcript';
import {
  createBrowserAnalysis,
  failure,
  type BrowserAnalysisContext,
} from '../adapters/browser-analysis';

export interface BrowserContext extends BrowserAnalysisContext {
  runtime: Pick<BrowserAnalysisRuntime, 'analyze' | 'cancel' | 'dispose'> &
    Partial<Pick<BrowserAnalysisRuntime, 'prepare'>>;
  core: () => Promise<VocalCore>;
  models?: AnalysisProvenance['models'];
  live?: Pick<ApplicationOperations, 'startLive'>;
  /** Asks the browser to keep stored recordings when the device runs low on space. */
  requestPersistence?: () => Promise<unknown>;
  capabilities?: () => Promise<Contracts['AppConfig']['capabilities']>;
  /** Times edited words in the worker without loading the analysis runtime. */
  editTranscript: (input: TranscriptEditInput) => Promise<Contracts['EditedTranscript']>;
  references?: Pick<
    ApplicationOperations,
    'listReferences' | 'createReference' | 'deleteReference' | 'similarityTrajectory'
  >;
  dispose?(): void;
}
export interface BrowserApplication extends ApplicationOperations {
  dispose(): void;
}
const defaults = catalogDefaults;
const unavailable = (feature: string) =>
  new ApplicationError('CAPABILITY_UNAVAILABLE', `${feature} is unavailable in this browser.`);

/** Durable original recordings precede claims; worker generations fence every completion. */
export function createBrowserApplication(
  context: BrowserContext | Promise<BrowserContext>
): BrowserApplication {
  const owner = crypto.randomUUID();
  const ready = Promise.resolve(context).then((value) => {
    current = value;
    return value;
  });
  let current: BrowserContext | undefined;
  let revision: number | undefined;
  let closed = false;
  const listeners = new Map<string, Set<(event: JobEvent) => void>>();
  // Holds the exercise library until the saved sessions, goal or targets change, in this tab or another one.
  const exercises = createRequestCache();
  const emit = (id: string, event: JobEvent) => {
    for (const callback of listeners.get(id) ?? []) callback(event);
  };
  async function contextForUse() {
    if (closed)
      throw new ApplicationError('APPLICATION_CLOSED', 'The browser application is closed.');
    return ready;
  }
  async function publish(id: string) {
    try {
      const job = await (await contextForUse()).store.getJob(id, false);
      if (job.status === 'done') emit(id, { type: 'done', jobId: id });
      else if (job.status === 'error')
        emit(id, {
          type: 'error',
          error: job.error ?? { code: 'ANALYSIS_FAILED', message: 'Analysis failed.' },
        });
      else
        emit(id, {
          type: 'progress',
          progress: progress.get(id) ?? {
            phase: job.status,
            fraction: 0,
            message: job.progress ?? job.status,
            filename: job.filename ?? null,
          },
        });
    } catch (error) {
      emit(id, { type: 'error', error: failure(error) });
    }
  }
  const { run, active, progress } = createBrowserAnalysis(
    owner,
    contextForUse,
    () => closed,
    publish,
    emit
  );
  let unsubscribe: (() => void) | undefined;
  // Operations reject with the same context error; this reports failures of the startup work itself.
  ready
    .then(async ({ store }) => {
      if (closed) return;
      unsubscribe = store.subscribe((change) => {
        if (
          change.kind === 'sessions' ||
          change.kind === 'preferences' ||
          (change.kind === 'settings' && change.id === 'app-config')
        )
          exercises.clear();
        if (change.kind === 'jobs') {
          for (const id of change.id ? [change.id] : listeners.keys()) void publish(id);
        }
      });
      for (const job of await store.listJobs('queued')) void run(job.id);
    })
    .catch((error) =>
      console.error('The browser application could not start its saved analysis queue.', error)
    );

  async function enqueue(
    upload: File,
    settings: AnalysisSettings,
    mode: 'queued' | 'held' = 'queued',
    label: string | null = null,
    recordId?: string,
    source: AnalysisSource = {},
    transcriptSource?: TranscriptSource
  ) {
    validateSettings(settings);
    if (recordId !== undefined) validate('RecordId', recordId);
    const { store, identity, models, requestPersistence } = await contextForUse();
    const file = await analyzableFile(upload);
    await checkAnalysisLength(file);
    if (file.size > ARCHIVE_LIMITS.artifactBytes)
      throw new ApplicationError('INVALID_AUDIO', 'This recording is too large to back up.');
    const provenance = jobProvenance(
      defaults.profiles,
      settings,
      await operations.getConfig(),
      (await readPreferences()).value,
      identity,
      models ?? [],
      await inputHashes(upload, file, source, sha256)
    );
    const id = crypto.randomUUID();
    const now = new Date().toISOString();
    const accepted = await store.createJob(
      {
        id,
        status: mode,
        kind: 'analyze',
        filename: file.name,
        label,
        timestamp: source.recordedAt ?? now,
        created_at: now,
        updated_at: now,
        input: {
          settings,
          ...(recordId ? { record_id: recordId } : {}),
          ...(transcriptSource ? { transcript_source: transcriptSource } : {}),
        },
        error: null,
      },
      file,
      provenance
    );
    const pcm = captured.get(file);
    if (pcm && accepted === id && !settings.speaker_reference) {
      const job = { id, status: mode, filename: file.name };
      const task = analysisTask(id, { job, generation: 0, audio: file, provenance }, identity);
      current?.runtime.prepare?.({ ...task, pcm });
    }
    if (requestPersistence)
      void requestPersistence().catch((error) =>
        console.warn('Persistent storage request failed', error)
      );
    if (mode === 'queued' && accepted === id) void run(id);
    return { job_id: accepted };
  }
  /**
   * Reads preferences without changing the revision that `patchPreferences` checks. Only the
   * public `getPreferences` and a successful patch set that revision, so a write is accepted only
   * when it is based on the latest preferences the caller has read. Reads made for targets,
   * exercises, reports or job provenance must not mark a stale edit form as current.
   */
  async function readPreferences() {
    const snapshot = await (await contextForUse()).store.getPreferences();
    return { snapshot, value: { ...structuredClone(defaults.preferences), ...snapshot.value } };
  }
  async function currentTargets(core: VocalCore) {
    return resolveTargets(await operations.getConfig(), (await readPreferences()).value, core);
  }
  const operations: BrowserApplication = {
    getProfiles: () => new Promise((resolve) => resolve(structuredClone(defaults.profiles))),
    async getConfig() {
      const ctx = await contextForUse();
      const stored = await settleUnchosenGoalProfile(ctx.store, defaults.config);
      return validate('AppConfig', {
        ...structuredClone(defaults.config),
        ...stored,
        capabilities: ctx.capabilities ? await ctx.capabilities() : defaults.config.capabilities,
      });
    },
    async updateConfig(update) {
      validate('ConfigUpdate', update);
      if (
        update.goal_profile != null &&
        !defaults.profiles.profiles.some((profile) => profile.key === update.goal_profile)
      )
        throw new ApplicationError('PROFILE_INVALID', 'Unknown goal profile.');
      if (update.whisper_model != null || update.whisper_backend != null)
        throw unavailable('Native transcription settings');
      await saveConfigUpdate((await contextForUse()).store, update);
      return operations.getConfig();
    },
    async getCapabilities() {
      const ctx = await contextForUse();
      return {
        environment: 'browser',
        analysis: true,
        live: !!ctx.live,
        cancel: true,
        analysisMaxSeconds: ANALYSIS_MAX_SECONDS,
        liveMaxSeconds: LIVE_MAX_SECONDS,
        optional: (await operations.getConfig()).capabilities,
      };
    },
    async getPreferences() {
      const { snapshot, value } = await readPreferences();
      revision = snapshot.revision;
      return value;
    },
    async patchPreferences(patch) {
      validatePreferencesPatch(patch);
      if (revision === undefined) await operations.getPreferences();
      const result = await (await contextForUse()).store.patchPreferences(patch, revision!);
      revision = result.revision;
      return { ...structuredClone(defaults.preferences), ...result.value };
    },
    async getTargets() {
      return currentTargets(await (await contextForUse()).core());
    },
    async getExercises() {
      const ctx = await contextForUse();
      const library = (await exercises.read(
        'library',
        async () => {
          const pitches = (await ctx.store.listSessionSummaries())
            .flatMap(({ analysis }) => (analysis ? [analysis.pitch] : []))
            .slice(0, 100)
            .map(({ median, min, max }) => ({ median, min, max }));
          const config = await operations.getConfig();
          const { target_overrides } = (await readPreferences()).value;
          const request = {
            key: config.goal_profile,
            overrides: target_overrides,
            pitches,
            saved_pitch_anchor_hz: target_overrides?.pitch?.anchor,
          };
          const core = await ctx.core();
          return validate(
            'ExerciseLibrary',
            JSON.parse(core.exerciseLibraryJson(JSON.stringify(request)))
          );
        },
        Infinity
      )) as Contracts['ExerciseLibrary'];
      return structuredClone(library);
    },
    async listSessions() {
      const ctx = await contextForUse();
      const { store } = ctx;
      const sessions = await store.listSessionSummaries();
      const core = await ctx.core().catch((error: unknown) => {
        console.warn('Could not load goal profiles for Recordings', error);
        return null;
      });
      const targets = core
        ? await currentTargets(core)
        : {
            targets: { pitch: null, resonance: null, expressiveness: null },
            target_directions: {},
            near_margins: { ...catalogData.near_margins },
          };
      const jobs = await store.listJobs('error');
      return {
        items: sessions.map(({ summary, analysis }) => ({
          ...summary,
          ...captureSummary(analysis),
        })),
        next_cursor: null,
        errored: jobs.map((job) => ({
          id: job.id,
          label: job.label ?? null,
          filename: job.filename ?? null,
          timestamp: job.timestamp ?? job.created_at ?? '',
          error: job.error?.message ?? 'Analysis failed.',
          code: job.error?.code ?? null,
          has_audio: true,
        })),
        ...targets,
      };
    },
    async getSession(id) {
      const ctx = await contextForUse();
      const { session, editedTranscript, recordId } = await ctx.store.getSessionRecord(id);
      return {
        ...session,
        record_id: recordId ?? null,
        edited_transcript: editedTranscript ?? null,
        result:
          session.result &&
          presentReport(
            session.result,
            await operations.getConfig(),
            (await readPreferences()).value,
            await ctx.core(),
            session.result.reading_vowels
              ? {
                  id,
                  timestamp: session.timestamp,
                  history: (await ctx.store.listSessionSummaries()).flatMap(
                    ({ summary, reading }) =>
                      reading ? [{ id: summary.id, timestamp: summary.timestamp, reading }] : []
                  ),
                }
              : undefined
          ),
      };
    },
    async deleteSession(id) {
      const ctx = await contextForUse();
      active.get(id)?.abort(APP_CANCELED);
      ctx.runtime.cancel(id);
      await ctx.store.deleteSession(id);
    },
    async sessionAudio(id, signal) {
      signal?.throwIfAborted();
      const blob = await (await contextForUse()).store.sessionAudio(id);
      signal?.throwIfAborted();
      return audioArtifact(blob);
    },
    async jobAudio(id) {
      return audioArtifact(await (await contextForUse()).store.jobAudio(id));
    },
    startAnalysis(file, settings, original) {
      return enqueue(file, settings, 'queued', null, undefined, { original });
    },
    finalizeRecording(file, settings, mode, label, recordId) {
      return enqueue(file, settings, mode === 'hold' ? 'held' : 'queued', label ?? null, recordId);
    },
    // A rerun's job input names its transcript source, as the installed job's does (JOB_CONTEXT_KEYS).
    async rerunSession(id, settings, transcriptSource = 'whisper') {
      const ctx = await contextForUse();
      const { session: original, editedTranscript } = await ctx.store.getSessionRecord(id);
      if (transcriptSource === 'edited' && !editedTranscript) throw noEditedTranscript();
      return enqueue(
        new File([await ctx.store.sessionAudio(id)], original.filename ?? 'recording.wav'),
        {
          ...settings,
          ...(original.result?.analysis_settings?.passage_text && {
            passage_id: settings.passage_id ?? original.result.analysis_settings.passage_id,
            passage_text: settings.passage_text ?? original.result.analysis_settings.passage_text,
          }),
          setup_fingerprint: original.result?.analysis.audio_info.setup_fingerprint ?? null,
        },
        'queued',
        original.label,
        undefined,
        {
          sha256: original.result?.provenance?.input_sha256 ?? null,
          rerunOf: id,
          recordedAt: original.timestamp,
        },
        transcriptSource
      );
    },
    async putSessionTranscript(id, words) {
      const ctx = await contextForUse();
      return saveTranscriptEdit(ctx.store, ctx.editTranscript, id, words);
    },
    async submitHeldJob(id) {
      const { store } = await contextForUse();
      // A completed analysis restored from a backup keeps only its session; it answers as the server's done job does.
      const job = await store.getJob(id).catch(async (error: unknown) => {
        if (await store.hasAnalysis(id))
          throw new ApplicationError('JOB_STATE', 'This recording was already submitted.', 409, {
            status: 'done',
          });
        throw error;
      });
      if (job.status === 'error') await store.retryJob(id);
      else await store.submitHeldJob(id);
      void run(id);
      return { job_id: id };
    },
    async getJob(id) {
      return (await contextForUse()).store.getJob(id);
    },
    async listActiveJobs() {
      const jobs = await (await contextForUse()).store.listJobs();
      return {
        items: jobs
          .filter((job) => ['queued', 'analyzing', 'transcribing'].includes(job.status))
          .map((job) => ({
            id: job.id,
            name: job.label || job.filename || job.id,
            session_id: job.id,
            phase: progress.get(job.id)?.phase ?? job.status,
            fraction: progress.get(job.id)?.fraction ?? 0,
          })),
      };
    },
    async hasAnalysis(id) {
      return (await contextForUse()).store.hasAnalysis(id);
    },
    watchJob(id, callback) {
      let callbacks = listeners.get(id);
      if (!callbacks) {
        callbacks = new Set();
        listeners.set(id, callbacks);
      }
      callbacks.add(callback);
      void publish(id);
      return {
        close() {
          callbacks.delete(callback);
          if (!callbacks.size) listeners.delete(id);
        },
      };
    },
    async cancelJob(id) {
      const ctx = await contextForUse();
      await ctx.store.cancelJob(id);
      active.get(id)?.abort(APP_CANCELED);
      ctx.runtime.cancel(id);
    },
    startLive(config, callback, finalize, settings): LiveCapture {
      if (!current)
        throw new ApplicationError(
          'APPLICATION_LOADING',
          'The browser application is still loading.'
        );
      if (!current.live) throw unavailable('Live analysis');
      return current.live.startLive(config, callback, finalize, settings);
    },
    ...browserPracticeRecords(async () => (await contextForUse()).store),
    async listReferences() {
      const ctx = await contextForUse();
      return ctx.references ? ctx.references.listReferences() : { references: [] };
    },
    async createReference(name, file) {
      const ctx = await contextForUse();
      if (!ctx.references) throw unavailable('Speaker enrollment');
      return ctx.references.createReference(name, file);
    },
    async deleteReference(name) {
      const ctx = await contextForUse();
      if (!ctx.references) throw unavailable('Speaker enrollment');
      await ctx.references.deleteReference(name);
    },
    async similarityTrajectory(reference) {
      const ctx = await contextForUse();
      if (!ctx.references) throw unavailable('Speaker similarity');
      return ctx.references.similarityTrajectory(reference);
    },
    authStatus: () => Promise.resolve({ required: false }),
    checkAuth: () => Promise.resolve({ ok: true }),
    getDocsLinks: () =>
      new Promise((resolve) => resolve(validate('DocsLinks', catalogData.docs_links))),
    getEvidenceStatus: () =>
      new Promise((resolve) => resolve(validate('EvidenceCatalog', catalogData.evidence))),
    getBenchmarkHistory: () => Promise.reject(unavailable('Native benchmark history')),
    getBenchmarkRun: () => Promise.reject(unavailable('Native benchmark history')),
    getBenchmarkResults: () => Promise.reject(unavailable('Native benchmark results')),
    getBenchmarkPerformance: () => Promise.reject(unavailable('Native benchmark performance')),
    getBenchmarkTolerances: () => Promise.reject(unavailable('Native benchmark tolerances')),
    compareBenchmarks: () => Promise.reject(unavailable('Native benchmark comparison')),
    dispose() {
      closed = true;
      unsubscribe?.();
      for (const controller of active.values()) controller.abort(APP_CANCELED);
      current?.runtime.dispose();
      current?.dispose?.();
      listeners.clear();
    },
  };
  return operations;
}
