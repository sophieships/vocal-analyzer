import { validate } from '../application/contracts';
import type { ErrorInfo } from '../application/contracts';
import { request, transaction } from './database';
import type { BrowserStore, StoredJob } from './types';

/** Records or clears the failure to save a completed job's speaker vector. */
export async function setSpeakerVectorError(store: BrowserStore, id: string, error: ErrorInfo | null): Promise<void> {
  if (error) validate('OperationError', error);
  const updated = await transaction(store.database, ['jobs'], 'readwrite', async tx => {
    const jobs = tx.objectStore('jobs');
    const row: StoredJob | undefined = await request(jobs.get(id));
    if (row?.job.status !== 'done') return false;
    row.job = { ...row.job, speaker_vector_error: error };
    await request(jobs.put(row, id));
    return true;
  });
  if (updated) store.changed({ kind: 'jobs', id });
}
