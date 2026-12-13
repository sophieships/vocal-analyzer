import type { Contracts } from '../application/contracts';
import { jobRows, request, type StoreTransaction } from './database';
import { replaceRecordingReferences } from './preference-rows';
import type { Staging, StoredJob, SessionRow } from './types';

/** The object stores a transaction that deletes a session must hold. */
export const SESSION_DELETE_STORES = [
  'sessions',
  'session_summaries',
  'jobs',
  'analysis_journal',
  'tombstones',
  'staging',
  'settings',
  'preferences',
] as const;

/**
 * Deletes session `id` inside `tx`: tombstones the id at `deletedAt`, removes the session, its summary,
 * its speaker embedding and its jobs, and marks their audio as garbage for the next collection. Returns
 * the row. Undoing a restore passes a null `deletedAt`: it leaves no tombstone, so the backup can be
 * restored again.
 */
export async function deleteSessionRows(
  tx: StoreTransaction,
  id: string,
  deletedAt: number | null,
  replacement: string | null = null
): Promise<SessionRow | undefined> {
  const sessions = tx.objectStore('sessions');
  const row = await request(sessions.get(id));
  if (deletedAt !== null) {
    await request(tx.objectStore('tombstones').put({ deletedAt }, id));
    await replaceRecordingReferences(tx, id, replacement);
  }
  await request(sessions.delete(id));
  await request(tx.objectStore('session_summaries').delete(id));
  const settings = tx.objectStore('settings');
  const embeddings = (await request(settings.get('speaker-embeddings'))) as
    | Array<{ session_id: string }>
    | undefined;
  if (embeddings)
    await request(
      settings.put(
        embeddings.filter((row) => row.session_id !== id),
        'speaker-embeddings'
      )
    );
  const jobs = tx.objectStore('jobs');
  const related = (await jobRows(jobs)).filter((job) => job.sessionId === id);
  for (const job of related) {
    await request(tx.objectStore('analysis_journal').delete(job.job.id));
    await request(jobs.delete(job.job.id));
  }
  const ids = new Set(
    [row?.audioId, ...related.map((job) => job.audioId)].filter((value): value is string => !!value)
  );
  for (const blobId of ids)
    await request(
      tx.objectStore('staging').put({ state: 'garbage', expiresAt: 0 } satisfies Staging, blobId)
    );
  return row ?? undefined;
}

/** What completing a rerun did to its recording's sessions: the ids it deleted, and the newest session it replaced. */
interface RerunCompletion {
  discarded: boolean;
  heir?: SessionRow;
  deleted: string[];
}

/**
 * Leaves the recording that rerun `row` re-analyzed with one session, the newest rerun request's
 * (ADR 0004), inside the transaction `tx` that completes `row`. With S the session the rerun was
 * made from: a done rerun of S requested later discards `row`; else `row` replaces S when it is
 * saved, else every done rerun of S (all requested earlier); with none of them left, the person
 * deleted the recording and `row` is discarded. A rerun is requested at its job's `created_at`.
 * Discarding deletes `row`'s session the way the person's delete does. `heir` is the newest session
 * replaced, whose practice-record link and edited transcript the rerun takes over (`carriedFields`).
 */
export async function replaceRerunSource(
  tx: StoreTransaction,
  row: StoredJob,
  deletedAt: number
): Promise<RerunCompletion> {
  const sourceId = row.provenance.rerun_of;
  if (!sourceId) return { discarded: false, deleted: [] };
  const requested = (job: StoredJob) => job.job.created_at ?? '';
  const siblings = (await jobRows(tx.objectStore('jobs')))
    .filter(
      (other) =>
        other.job.id !== row.job.id &&
        other.job.status === 'done' &&
        other.provenance.rerun_of === sourceId
    )
    .sort((a, b) => requested(a).localeCompare(requested(b)));
  const newer = siblings.some((other) => requested(other) > requested(row));
  const replaced = newer
    ? []
    : (await request(tx.objectStore('sessions').get(sourceId)))
      ? [sourceId]
      : siblings.map((other) => other.sessionId);
  if (!replaced.length) {
    await deleteSessionRows(tx, row.sessionId, deletedAt);
    return { discarded: true, deleted: [row.sessionId] };
  }
  let heir: SessionRow | undefined;
  for (const id of replaced) heir = await deleteSessionRows(tx, id, deletedAt, row.sessionId);
  return { discarded: false, heir, deleted: replaced };
}

/** The re-analysis that ran with the person's words: its method version, job and when it took them. */
export type EditConsumer = NonNullable<Contracts['EditedTranscript']['consumed_by']>;

/**
 * The fields a completed analysis's session takes from its job and from the session it re-ran:
 * the job's practice record (else the source's) and the source's edited transcript, marked as
 * used by `consumer` when the analysis ran with the edited words (as the installed
 * `carry_edited_transcript` marks it).
 */
export function carriedFields(
  recordId: unknown,
  replaced: SessionRow | undefined,
  consumer?: EditConsumer
): Pick<SessionRow, 'recordId' | 'editedTranscript'> {
  const record = recordId ?? replaced?.recordId;
  const edited = replaced?.editedTranscript;
  return {
    ...(typeof record === 'string' ? { recordId: record } : {}),
    ...(edited
      ? { editedTranscript: consumer ? { ...edited, consumed_by: consumer } : edited }
      : {}),
  };
}
