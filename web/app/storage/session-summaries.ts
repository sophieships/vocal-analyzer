import { request, transaction } from './database';
import { isCurrentSummary, readableSummaryOf, unreadableSummaryOf } from './types';
import type { StoredSessionSummary } from './types';

export function summaryFor(id: string, session: unknown): StoredSessionSummary {
  return readableSummaryOf(session) ?? unreadableSummaryOf(id, session);
}

/** Rebuilds each summary from the session row as it is now, so a session saved since the list read keeps its own summary. */
export async function repairSummaries(database: IDBDatabase, ids: string[]): Promise<void> {
  await transaction(database, ['sessions', 'session_summaries'], 'readwrite', async (tx) => {
    const sessions = tx.objectStore('sessions');
    const summaries = tx.objectStore('session_summaries');
    for (const id of ids) {
      const current: StoredSessionSummary | undefined = await request(summaries.get(id));
      if (current && isCurrentSummary(current)) continue;
      const session: unknown = await request(sessions.get(id));
      if (session !== undefined) await request(summaries.put(summaryFor(id, session), id));
    }
  });
}
