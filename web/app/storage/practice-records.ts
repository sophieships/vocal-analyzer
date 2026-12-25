/*
 * Practice records in the browser store: one settings row per record, keyed by id, so two tabs
 * saving different takes never rewrite each other's rows.
 */
import { isBlob } from '../application/analysis-report-payload';
import { ApplicationError, validate } from '../application/contracts';
import { canonicalDefinition } from '../application/targets';
import type { Contracts } from '../application/contracts';
import { request, transaction, type StoreTransaction } from './database';
import { validateJson } from './archive-format';
import type { BrowserStore } from './types';
import { RECORD_KEY_PREFIX, normalizePracticeRecord } from './types';

/**
 * The client-supplied take, without the id, the stamp, the analysis link and the rating, which the
 * person can change before retrying a Save that failed half-way.
 */
function take({
  id: _id,
  timestamp: _timestamp,
  session_id: _session,
  self_rating: _rating,
  ...payload
}: Contracts['PracticeRecord']): string {
  return canonicalDefinition(payload);
}

/** An honest retry carries the stored take. */
function sameTake(
  stored: Contracts['PracticeRecord'],
  record: Contracts['PracticeRecord']
): boolean {
  return take(stored) === take(record);
}

/**
 * A record stores no analysis id: its analysis is the newest one made for it, found through the
 * `record_id` indexes of the jobs and sessions stores. Returns the analysis id per record id.
 */
async function analysesByRecord(
  tx: StoreTransaction,
  onlyId?: string
): Promise<Map<string, string>> {
  // Newest recording first, then newest analysis (`ran`), since a rerun keeps its take's timestamp.
  const newest = new Map<string, { id: string; at: string; ran: string }>();
  const note = (recordId: unknown, id: string, at: string, ran: string) => {
    const known = newest.get(String(recordId));
    if (
      !known ||
      at > known.at ||
      (at === known.at && (ran > known.ran || (ran === known.ran && id > known.id)))
    )
      newest.set(String(recordId), { id, at, ran });
  };
  const [jobs, sessions] = await Promise.all([
    request(tx.objectStore('jobs').index('record_id').getAll(onlyId)),
    request(tx.objectStore('sessions').index('record_id').getAll(onlyId)),
  ]);
  for (const row of jobs)
    if (row)
      note(
        row.job.input?.record_id,
        row.job.id,
        row.job.created_at ?? '',
        row.job.created_at ?? ''
      );
  for (const row of sessions)
    if (row)
      note(
        row.recordId,
        row.session.id,
        row.session.timestamp,
        (isBlob(row.session.result) ? row.analyzedAt : row.session.result?.analysis.timestamp) ?? ''
      );
  return new Map([...newest].map(([recordId, { id }]) => [recordId, id]));
}

function conflict(id: string): ApplicationError {
  return new ApplicationError(
    'PRACTICE_RECORD_CONFLICT',
    `Practice record ${id} already holds a different take.`,
    409
  );
}

export async function createPracticeRecord(
  store: BrowserStore,
  record: Contracts['PracticeRecord']
): Promise<Contracts['PracticeRecord']> {
  validateJson(record);
  record = structuredClone(normalizePracticeRecord(validate('PracticeRecord', record)));
  // A take context names the practice record it belongs to.
  if (record.context && record.context.record_id !== record.id) {
    throw new ApplicationError(
      'CONTRACT_INVALID',
      `Practice record ${record.id} carries the take context of ${record.context.record_id}.`,
      422
    );
  }
  const key = RECORD_KEY_PREFIX.PracticeRecord + record.id;
  const saved = await transaction(
    store.database,
    ['settings', 'jobs', 'sessions', 'practice_tombstones'],
    'readwrite',
    async (tx) => {
      const settings = tx.objectStore('settings');
      const [deleted, existing, analyses] = await Promise.all([
        request(tx.objectStore('practice_tombstones').get(record.id)),
        request(settings.get(key)),
        analysesByRecord(tx, record.id),
      ]);
      if (deleted)
        throw new ApplicationError(
          'practice_record_deleted',
          'This practice record was deleted.',
          409
        );
      const session_id = analyses.get(record.id) ?? null;
      if (existing) {
        // A retry of a lost save carries the same take; a different take under the same id would vanish.
        const stored = normalizePracticeRecord(existing);
        if (!sameTake(stored, record)) throw conflict(record.id);
        const self_rating = record.self_rating ?? null;
        if ((stored.self_rating ?? null) === self_rating) return { ...stored, session_id };
        const rated = { ...stored, self_rating };
        await request(settings.put(rated, key));
        return { ...rated, session_id };
      }
      await request(settings.add({ ...record, session_id: null }, key));
      return { ...record, session_id };
    }
  );
  store.changed({ kind: 'settings', id: key });
  return saved;
}

export async function listPracticeRecords(
  store: BrowserStore
): Promise<Contracts['PracticeRecord'][]> {
  return transaction(store.database, ['settings', 'jobs', 'sessions'], 'readonly', async (tx) => {
    const settings = tx.objectStore('settings');
    const keys = await request(settings.getAllKeys());
    const analyses = await analysesByRecord(tx);
    const records: Contracts['PracticeRecord'][] = [];
    for (const key of keys) {
      if (typeof key === 'string' && key.startsWith('practice-record:')) {
        const record = normalizePracticeRecord(await request(settings.get(key)));
        records.push({ ...record, session_id: analyses.get(record.id) ?? null });
      }
    }
    return records.sort(
      (a, b) => b.timestamp.localeCompare(a.timestamp) || a.id.localeCompare(b.id)
    );
  });
}

export async function deletedPracticeRecordIds(store: BrowserStore): Promise<string[]> {
  return transaction(store.database, ['practice_tombstones'], 'readonly', async (tx) =>
    (await request(tx.objectStore('practice_tombstones').getAllKeys())).map(String)
  );
}

export async function deletePracticeRecord(store: BrowserStore, id: string): Promise<void> {
  await transaction(
    store.database,
    ['settings', 'practice_tombstones'],
    'readwrite',
    async (tx) => {
      if (!(await request(tx.objectStore('settings').get(RECORD_KEY_PREFIX.PracticeRecord + id))))
        throw new ApplicationError('practice_record_not_found', 'Practice record not found', 404);
      await request(tx.objectStore('practice_tombstones').put({ deletedAt: store.now() }, id));
      await request(tx.objectStore('settings').delete(RECORD_KEY_PREFIX.PracticeRecord + id));
    }
  );
  store.changed({ kind: 'settings', id: `practice-record:${id}` });
}
