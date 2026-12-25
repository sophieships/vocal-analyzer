import { ApplicationError, validate } from '../application/contracts';
import { rowEntries, transaction } from './database';
import { exportArchive } from './interchange';
import { currentSessionRow } from './session-provenance';
import { decodeSession } from './session-reports';
import { validateProvenance } from './types';
import type { BrowserStore } from './types';

/**
 * Exports as `exportArchive` does. An export that fails on a saved row it cannot read still fails, so
 * no recording is left out unnoticed, and the error names that recording.
 */
export async function exportNamingFailure(store: BrowserStore, ids?: string[]): Promise<Blob> {
  try {
    return await exportArchive(store, ids);
  } catch (error) {
    if (
      error instanceof TypeError ||
      (error instanceof ApplicationError &&
        ['CONTRACT_INVALID', 'PROVENANCE_INVALID'].includes(error.code))
    )
      throw (await unreadableRow(store, ids)) ?? error;
    throw error;
  }
}

async function unreadableRow(
  store: BrowserStore,
  ids?: string[]
): Promise<ApplicationError | null> {
  const { sessions, jobs } = await transaction(
    store.database,
    ['sessions', 'jobs'],
    'readonly',
    async (tx) => ({
      sessions: await rowEntries(tx.objectStore('sessions')),
      jobs: await rowEntries(tx.objectStore('jobs')),
    })
  );
  const checks = [
    ...sessions.map(([key, row]) => ({
      id: key,
      named: row.session,
      check: async () => currentSessionRow(await decodeSession(row), 'reject'),
    })),
    ...jobs.map(([key, row]) => ({
      id: row.sessionId ?? key,
      named: row.job,
      check: () => {
        validate('Job', row.job);
        validateProvenance(row.provenance);
      },
    })),
  ];
  // A row outside the selection can also stop the export. Name one only when every selected row reads.
  const selected = (id: string) => !ids || ids.includes(id);
  checks.sort((a, b) => Number(selected(b.id)) - Number(selected(a.id)));
  for (const { id, named, check } of checks) {
    try {
      await check();
    } catch (error) {
      const name = named?.label || named?.filename || id;
      return new ApplicationError(
        error instanceof ApplicationError ? error.code : 'CONTRACT_INVALID',
        `Nothing was exported, because the saved details of “${name}” cannot be read.`,
        undefined,
        { id, reason: String(error) }
      );
    }
  }
  return null;
}
