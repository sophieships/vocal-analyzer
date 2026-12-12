import { VOCAL_CORE_MODULE } from '../../vocal-core/module-pin';
import { decodeSession } from '../storage/session-reports';
import { analysisJournal, type AnalysisJournal } from '../storage/analysis-journal';
import { carryReading } from '../application/analysis-report-payload';
import { sha256Hex } from '../application/sha256';
import { ApplicationError, validate } from '../application/contracts';
import type { Contracts, ErrorInfo } from '../application/contracts';
import { analysisTask } from '../application/job-provenance';
import type { JobEvent } from '../application/operations';
import { APP_CANCELED } from '../shared/cancellation';
import type { BrowserStore } from '../storage/store';
import type { AnalysisProvenance, SessionRow, StoredSessionSummary } from '../storage/types';
import type { BrowserAnalysisRuntime, AnalysisTask } from '../worker/scheduler';
import { editConsumer, editToAnalyze } from '../application/browser-transcript';

export interface BrowserAnalysisContext {
  store: BrowserStore;
  runtime: Pick<BrowserAnalysisRuntime, 'analyze'>;
  identity: AnalysisProvenance['runtime'];
  beforeAnalysis?: (
    task: AnalysisTask,
    signal: AbortSignal,
    journal?: AnalysisJournal
  ) => Promise<AnalysisTask>;
  /** Saves the session's speaker vector; resolves to the failure the completed job records, or null. */
  saveSpeakerVector?: (
    session: Omit<Contracts['Session'], 'result'>,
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
      {
        const { settings, config, preferences, provenance } = task;
        const { input_sha256, stored_sha256 } = provenance;
        // Older recordings with no input hash always run the stage afresh.
        const journal = input_sha256
          ? analysisJournal(store, id, generation, owner, {
              runtimeVersion: `${ctx.identity.version}:${VOCAL_CORE_MODULE.sha256}`,
              inputSha256: input_sha256,
              settingsDigest: await sha256Hex(
                new TextEncoder().encode(
                  JSON.stringify({ settings, config, preferences, stored_sha256 })
                )
              ),
            })
          : undefined;
        // Only an earlier claim can have written a checkpoint for this job.
        const checkpoint =
          generation > 1 ? await journal?.load('stage1').catch(() => undefined) : undefined;
        if (checkpoint?.payload instanceof Blob) task.checkpoint = checkpoint.payload;
        if (ctx.beforeAnalysis)
          task = await ctx.beforeAnalysis(
            task,
            controller.signal,
            task.checkpoint ? undefined : journal
          );
        if (journal && !task.checkpoint) task.persist = (blob) => journal.save('stage1', blob);
      }
      const sourceId = claim.provenance.rerun_of;
      if (sourceId) {
        const summary = await store.read<StoredSessionSummary>('session_summaries', sourceId);
        if (summary) task.previousReading = summary.reading;
        else {
          const source = await store.read<SessionRow>('sessions', sourceId);
          if (source)
            task.previousReading = (await decodeSession(source)).session.result?.reading_vowels;
        }
      }
      controller.signal.throwIfAborted();
      const output = await runtime.analyze(
        task,
        (update) => {
          progress.set(id, update);
          emit(id, { type: 'progress', progress: update });
        },
        controller.signal
      );
      const result = 'blob' in output ? output : carryReading(output, task.previousReading);
      const index = validate('AnalysisReport', 'blob' in result ? result.index : result);
      const session = {
        id,
        filename: claim.job.filename ?? null,
        label: claim.job.label ?? null,
        timestamp: claim.job.timestamp ?? claim.job.created_at ?? new Date().toISOString(),
        has_audio: true,
      };
      const speakerVectorError = (await ctx.saveSpeakerVector?.(session, task)) ?? null;
      const consumer = edited ? editConsumer(id, index, takenAt) : undefined;
      if (
        !(await store.completeJob(
          id,
          generation,
          owner,
          { ...session, result },
          task.modelProvenance,
          speakerVectorError,
          consumer
        ))
      )
        await publish(id);
    } catch (error) {
      if (ctx && claim) {
        try {
          // Explicit cancellation already fenced this claim and removed its checkpoint.
          const reason = controller.signal.aborted
            ? { code: 'INTERRUPTED', message: 'Analysis interrupted.' }
            : failure(error);
          if (!(await ctx.store.failJob(id, claim.generation, owner, reason))) await publish(id);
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
