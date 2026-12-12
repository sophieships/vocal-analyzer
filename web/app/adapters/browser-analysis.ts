import { ApplicationError, validate } from '../application/contracts';
import type { Contracts, ErrorInfo } from '../application/contracts';
import { analysisTask } from '../application/job-provenance';
import type { JobEvent } from '../application/operations';
import { APP_CANCELED } from '../shared/cancellation';
import type { BrowserStore } from '../storage/store';
import type { AnalysisProvenance, StoredSession } from '../storage/types';
import type { BrowserAnalysisRuntime, AnalysisTask } from '../worker/scheduler';
import { editConsumer, editToAnalyze } from '../application/browser-transcript';

export interface BrowserAnalysisContext {
  store: BrowserStore;
  runtime: Pick<BrowserAnalysisRuntime, 'analyze'>;
  identity: AnalysisProvenance['runtime'];
  beforeAnalysis?: (task: AnalysisTask, signal: AbortSignal) => Promise<AnalysisTask>;
  /** Saves the session's speaker vector; resolves to the failure the completed job records, or null. */
  saveSpeakerVector?: (
    session: Contracts['Session'],
    task: AnalysisTask
  ) => Promise<ErrorInfo | null>;
}

export const failure = (error: unknown): ErrorInfo =>
  error instanceof ApplicationError
    ? { code: error.code, message: error.message, details: error.details }
    : { code: 'ANALYSIS_FAILED', message: error instanceof Error ? error.message : String(error) };

export function createBrowserAnalysis(
  owner: string,
  contextForUse: () => Promise<BrowserAnalysisContext>,
  closed: () => boolean,
  publish: (id: string) => Promise<void>,
  emit: (id: string, event: JobEvent) => void
) {
  const active = new Map<string, AbortController>();
  const progress = new Map<string, Contracts['JobProgress']>();

  async function run(id: string): Promise<void> {
    if (active.has(id) || closed()) return;
    const controller = new AbortController();
    active.set(id, controller);
    let heartbeat: ReturnType<typeof setInterval> | undefined;
    let claim: Awaited<ReturnType<BrowserStore['claimJob']>> = null;
    let ctx: BrowserAnalysisContext | undefined;
    try {
      ctx = await contextForUse();
      claim = await ctx.store.claimJob(id, owner);
      if (!claim) return;
      const generation = claim.generation;
      const { store, runtime } = ctx;
      heartbeat = setInterval(() => {
        void store.renewClaim(id, generation, owner).then(
          (owned) => {
            if (!owned) controller.abort(APP_CANCELED);
          },
          () => controller.abort(APP_CANCELED)
        );
      }, 20_000);
      let task = analysisTask(id, claim, ctx.identity);
      const edited = await editToAnalyze(store, claim.job, claim.provenance.rerun_of);
      const takenAt = new Date(store.now()).toISOString();
      if (edited) task.editedTranscript = edited;
      if (ctx.beforeAnalysis) task = await ctx.beforeAnalysis(task, controller.signal);
      const result = validate(
        'AnalysisReport',
        await runtime.analyze(
          task,
          (update) => {
            progress.set(id, update);
            emit(id, { type: 'progress', progress: update });
          },
          controller.signal
        )
      );
      const sourceId = claim.provenance.rerun_of;
      if (sourceId && result.alignment?.backend_name !== 'ctc_wav2vec2') {
        const source = await store.read<StoredSession>('sessions', sourceId);
        const previous = source?.session.result?.reading_vowels;
        if (previous?.method_versions?.ctc_wav2vec2 && Object.keys(previous.vowels).length)
          result.reading_vowels = previous;
      }
      const session: Contracts['Session'] = {
        id,
        filename: claim.job.filename ?? null,
        label: claim.job.label ?? null,
        timestamp: claim.job.timestamp ?? claim.job.created_at ?? new Date().toISOString(),
        has_audio: true,
        result,
      };
      const speakerVectorError = (await ctx.saveSpeakerVector?.(session, task)) ?? null;
      const consumer = edited ? editConsumer(id, result, takenAt) : undefined;
      if (
        !(await store.completeJob(
          id,
          generation,
          owner,
          session,
          task.modelProvenance,
          speakerVectorError,
          consumer
        ))
      )
        await publish(id);
    } catch (error) {
      if (ctx && claim) {
        try {
          if (!(await ctx.store.failJob(id, claim.generation, owner, failure(error))))
            await publish(id);
        } catch (saveError) {
          emit(id, { type: 'error', error: failure(saveError) });
        }
      } else emit(id, { type: 'error', error: failure(error) });
    } finally {
      clearInterval(heartbeat);
      await claim?.release();
      active.delete(id);
      progress.delete(id);
    }
  }
  return { run, active, progress };
}
