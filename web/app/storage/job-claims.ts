/*
 * Claim liveness for analysis jobs in the browser store. A claimant holds the job's Web Lock from
 * claim until release; without Web Locks, liveness is the lease alone. A claimed job whose lease
 * lapsed and whose lock no tab holds is interrupted, at startup and by any tab that saw it claimed.
 */
import { APP_CANCELED } from '../shared/cancellation';
import { jobRows, request, transaction } from './database';
import { holdLock } from '../shared/web-locks';
import type { BrowserStore, StoredJob } from './types';

/** A job a claimant is analyzing or transcribing. */
export const claimed = (row: StoredJob) => ['analyzing', 'transcribing'].includes(row.job.status);

export const jobLock = (database: IDBDatabase, id: string) => `${database.name}:job:${id}`;

export async function recoverClaims(store: BrowserStore, locks: LockManager | null): Promise<void> {
  const held = new Set(locks ? ((await locks.query()).held ?? []).map(lock => lock.name ?? '') : []);
  const interrupted = await transaction(store.database, ['jobs'], 'readwrite', async tx => {
    const jobs = tx.objectStore('jobs');
    const ids: string[] = [];
    for (const row of await jobRows(jobs)) {
      if (claimed(row) && row.leaseUntil <= store.now() && !held.has(jobLock(store.database, row.job.id))) {
        row.generation += 1; row.owner = null; row.leaseUntil = 0;
        row.job = { ...row.job, status: 'error', error: { code: 'INTERRUPTED', message: 'Analysis was interrupted. The recording is saved and can be analyzed again.' } };
        await request(jobs.put(row, row.job.id));
        ids.push(row.job.id);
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
  constructor(private readonly store: BrowserStore, private readonly locks: LockManager | null) {}
  watch(id: string): void {
    if (this.watched.has(id)) return;
    this.watched.add(id);
    void this.awaitClaimEnd(id)
      .catch(error => { if (!this.closing.signal.aborted) console.warn(`Could not watch the analysis of job ${id} in another tab.`, error); })
      .finally(() => this.watched.delete(id));
  }
  close(): void { this.closing.abort(APP_CANCELED); }
  private async awaitClaimEnd(id: string): Promise<void> {
    const signal = this.closing.signal;
    for (;;) {
      if (this.locks) await (await holdLock(this.locks, jobLock(this.store.database, id), { signal }))();
      const row = await this.store.read<StoredJob>('jobs', id);
      if (!row || !claimed(row)) return;
      const lapse = row.leaseUntil - this.store.now();
      if (lapse > 0) await new Promise<void>((resolve, reject) => {
        const abort = () => { clearTimeout(timer); const reason: unknown = signal.reason; reject(reason); };
        const timer = setTimeout(() => { signal.removeEventListener('abort', abort); resolve(); }, lapse);
        signal.addEventListener('abort', abort, { once: true });
      });
      await recoverClaims(this.store, this.locks);
    }
  }
}
