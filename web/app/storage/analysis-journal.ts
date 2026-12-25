import { isBlob } from '../application/analysis-report-payload';
import { jobFailure } from '../application/job-failure';
import type { ErrorInfo } from '../application/contracts';
import { validateJson } from './archive-format';
import { request, transaction } from './database';
import { owns } from './job-claims';
import type { BrowserStore, Checkpoint, CheckpointIdentity } from './types';

// A cache, never the source recording. Keep only the latest stage per job.
const MAX_JOBS = 32;
const MAX_BYTES = 8 * 1024 ** 2;

export function keepsCheckpoint(error: ErrorInfo): boolean {
  return (
    error.code !== 'CANCELLED' && error.details?.retryable !== false && jobFailure(error).retryable
  );
}

function byteLength(value: Checkpoint['payload']): number {
  if (isBlob(value)) return value.size;
  if (value instanceof Uint8Array) return value.byteLength;
  validateJson(value);
  return new Blob([JSON.stringify(value)]).size;
}

export type AnalysisJournal = ReturnType<typeof analysisJournal>;

/** Only the current claim may replace or invalidate a checkpoint from an earlier attempt. */
export function analysisJournal(
  store: BrowserStore,
  jobId: string,
  generation: number,
  owner: string,
  identity: CheckpointIdentity
) {
  return {
    async load(stage: string): Promise<Checkpoint | undefined> {
      return transaction(store.database, ['jobs', 'analysis_journal'], 'readwrite', async (tx) => {
        if (!owns(await request(tx.objectStore('jobs').get(jobId)), generation, owner)) return;
        const journal = tx.objectStore('analysis_journal');
        const row = await request(journal.get(jobId));
        if (!row) return;
        if (
          row.runtimeVersion !== identity.runtimeVersion ||
          row.inputSha256 !== identity.inputSha256 ||
          row.settingsDigest !== identity.settingsDigest
        ) {
          await request(journal.delete(jobId));
          return;
        }
        if (row.stage === stage) return row;
        return undefined;
      });
    },
    async save(stage: string, payload: Checkpoint['payload']): Promise<boolean> {
      // At 100 frames/s, 13 binary64 track columns plus summaries fit in 24 MiB.
      if (byteLength(payload) > (stage === 'stage1' ? 3 : 1) * MAX_BYTES) return false;
      // IndexedDB clones a view's entire backing buffer, including bytes outside the view.
      if (payload instanceof Uint8Array && payload.buffer.byteLength !== payload.byteLength)
        payload = new Uint8Array(payload);
      return transaction(store.database, ['jobs', 'analysis_journal'], 'readwrite', async (tx) => {
        if (!owns(await request(tx.objectStore('jobs').get(jobId)), generation, owner))
          return false;
        const journal = tx.objectStore('analysis_journal');
        await request(
          journal.put(
            { ...identity, stage, payload, updatedAt: store.now() } satisfies Checkpoint,
            jobId
          )
        );
        const excess = (await request(journal.count())) - MAX_JOBS;
        if (excess > 0)
          for (const key of await request(journal.index('updatedAt').getAllKeys(null, excess)))
            await request(journal.delete(key));
        return true;
      });
    },
  };
}

export async function collectCheckpoints(store: BrowserStore): Promise<void> {
  await transaction(store.database, ['jobs', 'analysis_journal'], 'readwrite', async (tx) => {
    const journal = tx.objectStore('analysis_journal');
    for (const id of await request(journal.getAllKeys())) {
      const row = await request(tx.objectStore('jobs').get(id));
      if (
        !row ||
        row.job?.status === 'done' ||
        (row.job?.status === 'error' && (!row.job.error || !keepsCheckpoint(row.job.error)))
      )
        await request(journal.delete(id));
    }
  });
}
