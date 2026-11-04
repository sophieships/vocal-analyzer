import type { Contracts } from '../application/contracts';
import { jobRows, request } from './database';
import type { Staging, StoredSession } from './types';

/** The object stores a transaction that deletes a session must hold. */
export const SESSION_DELETE_STORES = ['sessions', 'session_summaries', 'jobs', 'tombstones', 'staging', 'settings'] as const;

/**
 * Deletes session `id` inside `tx`: tombstones the id at `deletedAt`, removes the session, its summary,
 * its speaker embedding and its jobs, and marks their audio as garbage for the next collection. Returns
 * the row. Undoing a restore passes a null `deletedAt`: it leaves no tombstone, so the backup can be
 * restored again.
 */
export async function deleteSessionRows(tx: IDBTransaction, id: string, deletedAt: number | null): Promise<StoredSession | undefined> {
  const sessions = tx.objectStore('sessions');
  const row: StoredSession | undefined = await request(sessions.get(id));
  if (deletedAt !== null) await request(tx.objectStore('tombstones').put({ deletedAt }, id));
  await request(sessions.delete(id));
  await request(tx.objectStore('session_summaries').delete(id));
  const settings = tx.objectStore('settings');
  const embeddings: Array<{ session_id: string }> | undefined = await request(settings.get('speaker-embeddings'));
  if (embeddings) await request(settings.put(embeddings.filter(row => row.session_id !== id), 'speaker-embeddings'));
  const jobs = tx.objectStore('jobs');
  const related = (await jobRows(jobs)).filter(job => job.sessionId === id);
  for (const job of related) await request(jobs.delete(job.job.id));
  const ids = new Set([row?.audioId, ...related.map(job => job.audioId)].filter((value): value is string => !!value));
  for (const blobId of ids) await request(tx.objectStore('staging').put({ state: 'garbage', expiresAt: 0 } satisfies Staging, blobId));
  return row;
}

/**
 * A completed rerun replaces the session it re-analysed (ADR 0004): deletes source `sourceId` inside
 * `tx` and returns its row, whose practice-record link and edited transcript the rerun's session
 * takes over (`carriedFields`). A source the person already deleted is left alone and returns undefined.
 */
export async function replaceRerunSource(tx: IDBTransaction, sourceId: string | null | undefined, deletedAt: number): Promise<StoredSession | undefined> {
  if (!sourceId || !await request(tx.objectStore('sessions').get(sourceId))) return undefined;
  return deleteSessionRows(tx, sourceId, deletedAt);
}

/** The re-analysis that ran with the person's words: its method version, job and when it took them. */
export type EditConsumer = NonNullable<Contracts['EditedTranscript']['consumed_by']>;

/**
 * The fields a completed analysis's session takes from its job and from the session it re-ran:
 * the job's practice record (else the source's) and the source's edited transcript, marked as
 * used by `consumer` when the analysis ran with the edited words (as the installed
 * `carry_edited_transcript` marks it).
 */
export function carriedFields(recordId: unknown, replaced: StoredSession | undefined, consumer?: EditConsumer): Pick<StoredSession, 'recordId' | 'editedTranscript'> {
  const record = recordId ?? replaced?.recordId;
  const edited = replaced?.editedTranscript;
  return {
    ...(typeof record === 'string' ? { recordId: record } : {}),
    ...(edited ? { editedTranscript: consumer ? { ...edited, consumed_by: consumer } : edited } : {}),
  };
}
