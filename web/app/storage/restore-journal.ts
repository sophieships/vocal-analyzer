import { ApplicationError, type Contracts } from '../application/contracts';
import { request, type StoreTransaction } from './database';
import type { PreferencesSnapshot } from './types';

type Preferences = PreferencesSnapshot['value'];
type AppConfig = Contracts['AppConfig'];

export const JOURNAL_KEY = 'last-restore';
/** How long after a restore its undo is allowed: the 8 s undo bar plus margin for a slow request. */
const RESTORE_UNDO_WINDOW_S = 60;
/** Version 1 of the journal. A reader refuses any other version (ADR 0003). */
export interface RestoreJournal {
  version: 1;
  /** Which restore this is; absent on journals written before undo named one. */
  restore_id?: string;
  created_at: string;
  /** When the restore's transaction ran; absent on journals written before the undo window. */
  applied_at?: string;
  sessions: string[];
  /** Unfinished analyses, by job id. */
  jobs: string[];
  practice_records: string[];
  references: Array<{ name: string; created_at: string }>;
  /** `preferences.<section>` and `settings.<name>`, as the summary names them. */
  replaced: string[];
  /** The saved preferences row's value before and after the restore. */
  preferences: { before: Preferences; after: Preferences };
  /** `stored` is whether this device had saved its config; `before` is the config in effect either way. */
  config: { stored: boolean; before: AppConfig; after: AppConfig };
}

export const EXPIRED = 'expired';

/** The journal to undo, or EXPIRED when its undo window has passed at `now`. */
export function readJournal(value: unknown, now: number): RestoreJournal | typeof EXPIRED {
  if (value === undefined)
    throw new ApplicationError('RESTORE_UNDO_UNAVAILABLE', 'There is no restore to undo.', 404);
  if ((value as { version?: unknown }).version !== 1) {
    throw new ApplicationError(
      'RESTORE_UNDO_UNAVAILABLE',
      'This restore was made by a newer version of the app, so it cannot be undone here.',
      409
    );
  }
  const journal = value as RestoreJournal;
  const appliedAt = journal.applied_at === undefined ? NaN : Date.parse(journal.applied_at);
  return Number.isNaN(appliedAt) || now - appliedAt > RESTORE_UNDO_WINDOW_S * 1000
    ? EXPIRED
    : journal;
}

/** Undo must leave the successor of a local recording in the library. */
export async function protectReplacement(
  tx: StoreTransaction,
  winner: string,
  retired: string[],
  now: number
): Promise<void> {
  const prefs = tx.objectStore('preferences');
  const value = await request(prefs.get(JOURNAL_KEY));
  if (value === undefined) return;
  const journal = readJournal(value, now);
  if (journal === EXPIRED) return;
  // The archive requires an unfinished job's ID to be its reserved session ID.
  const imported = new Set([...journal.sessions, ...journal.jobs]);
  if (retired.some((id) => !imported.has(id))) {
    journal.jobs = journal.jobs.filter((id) => id !== winner);
  }
  for (const snapshot of [journal.preferences.before, journal.preferences.after]) {
    const references = snapshot.reference_recordings ?? {};
    for (const [goal, id] of Object.entries(references)) {
      if (retired.includes(id)) references[goal] = winner;
    }
  }
  await request(prefs.put(journal, JOURNAL_KEY));
}
