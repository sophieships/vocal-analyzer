import { isBlob } from '../application/analysis-report-payload';
import { ApplicationError, validate } from '../application/contracts';
import { request, transaction } from './database';
import { decodeSession } from './session-reports';
import { isCurrentSummary, readableSummaryOf, unreadableSummaryOf } from './types';
import type { SessionRow, StoredSessionSummary } from './types';

/** Newest first. Only open reports whose summary is missing or uses obsolete headline keys. */
export async function listSummaries(database: IDBDatabase): Promise<StoredSessionSummary[]> {
  const rows: StoredSessionSummary[] = [];
  const repairs = new Map<string, StoredSessionSummary>();
  const blobs = new Map<string, SessionRow>();
  await transaction(database, ['sessions', 'session_summaries'], 'readonly', async (tx) => {
    const sessions = tx.objectStore('sessions');
    const summaries = tx.objectStore('session_summaries');
    const [ids, keys, stored] = await Promise.all([
      request(sessions.getAllKeys()),
      request(summaries.getAllKeys()),
      request(summaries.getAll()),
    ]);
    const byId = new Map(keys.map(String).map((key, index) => [key, stored[index]]));
    for (const id of ids.map(String)) {
      const stored = byId.get(id);
      if (stored && isCurrentSummary(stored)) {
        rows.push(stored);
        continue;
      }
      // Reduce each legacy report before fetching the next. Only Blob I/O must wait.
      const row = await request(sessions.get(id));
      if (isBlob(row?.session?.result)) blobs.set(id, row);
      else repairs.set(id, readableSummaryOf(row) ?? unreadableSummaryOf(id, row));
    }
  });
  for (const [id, row] of blobs) {
    try {
      const decoded = await decodeSession(row);
      repairs.set(id, readableSummaryOf(decoded) ?? unreadableSummaryOf(id, row));
    } catch (error) {
      const fallback = unreadableSummaryOf(id, row);
      if (error instanceof ApplicationError && error.code === 'CONTRACT_INVALID')
        repairs.set(id, fallback);
      else rows.push(fallback); // Leave the summary stale so the next listing retries the read.
    }
  }
  for (const summary of repairs.values()) rows.push(summary);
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
