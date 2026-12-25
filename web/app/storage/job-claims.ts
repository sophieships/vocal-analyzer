/*
 * Claim liveness for analysis jobs in the browser store. A claimant holds the job's Web Lock from
 * claim until release; without Web Locks, liveness is the lease alone. A claimed job whose lease
 * lapsed and whose lock no tab holds is interrupted, at startup and by any tab that saw it claimed.
 */
import { ApplicationError, validate } from '../application/contracts';
import type { Contracts, ErrorInfo } from '../application/contracts';
import { APP_CANCELED } from '../shared/cancellation';
import { validateProvenance } from './types';
import { rowEntries, request, transaction } from './database';
import { checkRerunSource } from './session-delete';
import { holdLock } from '../shared/web-locks';
import type { AnalysisProvenance, BrowserStore, StoredJob } from './types';

/** A job a claimant is analyzing or transcribing. A damaged row without a job is not claimed. */
export const claimed = (row: StoredJob) => ['analyzing', 'transcribing'].includes(row.job?.status);

const jobLock = (database: IDBDatabase, id: string) => `${database.name}:job:${id}`;

/**
 * A claimant holds the job's Web Lock from claim until it calls `release`, so a claim whose lease
 * lapsed while its tab was throttled or frozen is still alive; only a lapsed lease with no held
 * lock is taken over. Without Web Locks, liveness is the lease alone.
 */
export async function claimJob(
  store: BrowserStore & {
    failJob(id: string, generation: number, owner: string, error: ErrorInfo): Promise<boolean>;
  },
  locks: LockManager | null,
  id: string,
  owner: string,
  leaseMs = 60_000
): Promise<{
  job: Contracts['Job'];
  sourceId?: string;
  generation: number;
  audio: Blob;
  provenance: AnalysisProvenance;
  release: () => Promise<void>;
} | null> {
  if (!owner || !Number.isFinite(leaseMs) || leaseMs <= 0)
    throw new ApplicationError(
      'CLAIM_INVALID',
      'A job claim needs an owner and positive lease duration.'
    );
  const release = locks
    ? await holdLock(locks, jobLock(store.database, id), { mode: 'exclusive', ifAvailable: true })
    : async () => {};
  if (!release) return null;
  let row: StoredJob | null;
  let sourceId: string | undefined;
  try {
    row = await transaction(
      store.database,
      ['jobs', 'tombstones', 'sessions'],
      'readwrite',
      async (tx) => {
        const jobs = tx.objectStore('jobs');
        const current = await request(jobs.get(id));
        if (
          !current ||
          !['queued', 'analyzing', 'transcribing'].includes(current.job?.status) ||
          (current.owner && current.leaseUntil > store.now()) ||
          (await request(tx.objectStore('tombstones').get(current.sessionId)))
        )
          return null;
        sourceId = (await checkRerunSource(tx, current)).ownerId;
        current.generation += 1;
        current.owner = owner;
        current.leaseUntil = store.now() + leaseMs;
        current.job.status = 'analyzing';
        await request(jobs.put(current, id));
        return current;
      }
    );
  } catch (error) {
    await release();
    throw error;
  }
  if (!row) {
    await release();
    return null;
  }
  store.changed({ kind: 'jobs', id });
  try {
    return {
      job: validate('Job', row.job),
      sourceId,
      generation: row.generation,
      audio: new Blob([await store.blobs.get(row.audioId)], { type: row.audioType }),
      provenance: validateProvenance(row.provenance),
      release,
    };
  } catch (cause) {
    const error =
      cause instanceof ApplicationError
        ? cause
        : new ApplicationError(
            'RECORDING_UNREADABLE',
            'The saved recording could not be read.',
            undefined,
            { reason: String(cause) }
          );
    try {
      await store.failJob(id, row.generation, owner, {
        code: error.code,
        message: error.message,
        details: error.details ?? null,
      });
    } catch (failError) {
      console.error(`Could not mark job ${id} failed after its recording read failed.`, failError);
    } finally {
      await release();
    }
    throw error;
  }
}
/** Every takeover (claim, cancel, retry, recovery) increments the generation, so the lease only decides when another claimant may take over. */
export function owns(
  row: StoredJob | null | undefined,
  generation: number,
  owner: string
): row is StoredJob {
  return !!row && row.generation === generation && row.owner === owner && claimed(row);
}
export async function renewClaim(
  store: BrowserStore,
  id: string,
  generation: number,
  owner: string,
  leaseMs = 60_000
): Promise<boolean> {
  if (!Number.isFinite(leaseMs) || leaseMs <= 0)
    throw new ApplicationError('CLAIM_INVALID', 'A job claim needs a positive lease duration.');
  return transaction(store.database, ['jobs'], 'readwrite', async (tx) => {
    const jobs = tx.objectStore('jobs');
    const row = await request(jobs.get(id));
    if (!owns(row, generation, owner)) return false;
    row.leaseUntil = store.now() + leaseMs;
    await request(jobs.put(row, id));
    return true;
  });
}

export async function recoverClaims(store: BrowserStore, locks: LockManager | null): Promise<void> {
  const held = new Set(
    locks ? ((await locks.query()).held ?? []).map((lock) => lock.name ?? '') : []
  );
  const interrupted = await transaction(store.database, ['jobs'], 'readwrite', async (tx) => {
    const jobs = tx.objectStore('jobs');
    const ids: string[] = [];
    for (const [id, row] of await rowEntries(jobs)) {
      // A row that lost its lease counts as lapsed.
      if (
        claimed(row) &&
        !(row.leaseUntil > store.now()) &&
        !held.has(jobLock(store.database, id))
      ) {
        row.generation += 1;
        row.owner = null;
        row.leaseUntil = 0;
        row.job = {
          ...row.job,
          status: 'error',
          error: {
            code: 'INTERRUPTED',
            message: 'Analysis was interrupted. The recording is saved and can be analyzed again.',
          },
        };
        await request(jobs.put(row, id));
        ids.push(id);
      }
    }
    return ids;
  });
  for (const id of interrupted) store.changed({ kind: 'jobs', id });
  await store.collectGarbage();
}

/**
 * Interrupts a job seen claimed once its claimant is gone, so the tab shows it as failed without
 * reopening. The claimant's job lock is granted here when its tab closes; without Web Locks, the
 * lapsed lease alone ends the claim. `recoverClaims` then applies its usual rule.
 */
export class ClaimWatch {
  private readonly watched = new Set<string>();
  private readonly closing = new AbortController();
  constructor(
    private readonly store: BrowserStore,
    private readonly locks: LockManager | null
  ) {}
  watch(id: string): void {
    if (this.watched.has(id)) return;
    this.watched.add(id);
    void this.awaitClaimEnd(id)
      .catch((error) => {
        if (!this.closing.signal.aborted)
          console.warn(`Could not watch the analysis of job ${id} in another tab.`, error);
      })
      .finally(() => this.watched.delete(id));
  }
  close(): void {
    this.closing.abort(APP_CANCELED);
  }
  private async awaitClaimEnd(id: string): Promise<void> {
    const signal = this.closing.signal;
    for (;;) {
      if (this.locks)
        await (await holdLock(this.locks, jobLock(this.store.database, id), { signal }))();
      const row = await this.store.read<StoredJob>('jobs', id);
      if (!row || !claimed(row)) return;
      const lapse = row.leaseUntil - this.store.now();
      if (lapse > 0)
        await new Promise<void>((resolve, reject) => {
          const abort = () => {
            clearTimeout(timer);
            const reason: unknown = signal.reason;
            reject(reason);
          };
          const timer = setTimeout(() => {
            signal.removeEventListener('abort', abort);
            resolve();
          }, lapse);
          signal.addEventListener('abort', abort, { once: true });
        });
      await recoverClaims(this.store, this.locks);
    }
  }
}
