import { validate } from '../application/contracts';
import { request, transaction } from './database';
import { decodeSession } from './session-reports';
import { isCurrentSummary, readableSummaryOf, unreadableSummaryOf } from './types';
import type { SessionRow, StoredSessionSummary } from './types';

async function rebuild(
  id: string,
  row: SessionRow | null | undefined
): Promise<StoredSessionSummary> {
  if (row?.session?.result instanceof Blob) {
    try {
      row = await decodeSession(row);
    } catch {
      return unreadableSummaryOf(id, row);
    }
  }
  return readableSummaryOf(row) ?? unreadableSummaryOf(id, row);
}

/** Newest first. Only open reports whose summary is missing or uses obsolete headline keys. */
export async function listSummaries(database: IDBDatabase): Promise<StoredSessionSummary[]> {
  const { rows, stale } = await transaction(
    database,
    ['sessions', 'session_summaries'],
    'readonly',
    async (tx) => {
      const sessions = tx.objectStore('sessions');
      const summaries = tx.objectStore('session_summaries');
      const [ids, keys, stored] = await Promise.all([
        request(sessions.getAllKeys()),
        request(summaries.getAllKeys()),
        request(summaries.getAll()),
      ]);
      const byId = new Map(keys.map(String).map((key, index) => [key, stored[index]]));
      const rows: StoredSessionSummary[] = [];
      const stale = new Map<string, SessionRow | null | undefined>();
      for (const id of ids.map(String)) {
        const row = byId.get(id);
        if (row && isCurrentSummary(row)) rows.push(row);
        else stale.set(id, await request(sessions.get(id)));
      }
      return { rows, stale };
    }
  );
  const repairs = new Map<string, StoredSessionSummary>();
  for (const [id, row] of stale) {
    const summary = await rebuild(id, row);
    rows.push(summary);
    repairs.set(id, summary);
  }
  validate('SessionList', { items: rows.map((row) => row.summary), next_cursor: null });
  for (const row of rows) if (row.analysis) validate('AnalysisReport', { analysis: row.analysis });
  // A failed repair (e.g. storage quota) must not prevent listing. The next list retries it.
  if (repairs.size) await repairSummaries(database, repairs).catch(() => undefined);
  return rows.sort(
    (a, b) =>
      b.summary.timestamp.localeCompare(a.summary.timestamp) ||
      a.summary.id.localeCompare(b.summary.id)
  );
}

/** Reports are immutable. Skip sessions deleted or saved again while their Blobs were read. */
async function repairSummaries(
  database: IDBDatabase,
  repairs: Map<string, StoredSessionSummary>
): Promise<void> {
  await transaction(database, ['sessions', 'session_summaries'], 'readwrite', async (tx) => {
    const sessions = tx.objectStore('sessions');
    const summaries = tx.objectStore('session_summaries');
    for (const [id, summary] of repairs) {
      const current = await request(summaries.get(id));
      if (current && isCurrentSummary(current)) continue;
      if (await request(sessions.count(id))) await request(summaries.put(summary, id));
    }
  });
}
