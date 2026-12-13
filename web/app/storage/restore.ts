/*
 * Restoring a backup in the browser version (SETTINGS.md, "Confirm sheet, then undo"), by the rule of
 * the installed app's backup_restore.py. The records this device lacks are added: sessions, unfinished
 * analyses, practice records, speaker references and the speaker vectors of the sessions added. A
 * record already here, or deleted here, is skipped (import-merge.ts). The preference sections and the
 * scalar settings (goal, classification display, analysis defaults) the backup carries replace this
 * device's.
 *
 * The restore writes its journal, version 1 of `last-restore` in the preferences store, in the
 * restore's transaction, so the journal exists exactly when the restore does; an export reads only `current` there, so the
 * journal never enters a backup. Undo removes what the journal says the restore added and puts back
 * each replaced preference section and setting that still holds the value the restore left; one
 * changed since is kept and named. Undo leaves no tombstone, so the backup can be restored again.
 * Undo is refused, and the journal removed, once RESTORE_UNDO_WINDOW_S have passed since `applied_at`;
 * a journal without `applied_at` was written before the window existed and counts as expired.
 */
import { ApplicationError } from '../application/contracts';
import type { Contracts } from '../application/contracts';
import { request, transaction, type StoreTransaction } from './database';
import { EMBEDDINGS_KEY, REFERENCES_KEY } from './import-merge';
import { validatePreferences } from './preferences';
import { prepareSession } from './session-reports';
import { currentSessionRow } from './session-provenance';
import { SESSION_DELETE_STORES, deleteSessionRows } from './session-delete';
import { RECORD_KEY_PREFIX, summaryOf, tombstoneKey } from './types';
import type { BrowserStore, PreferencesSnapshot, StoredJob } from './types';
import { readArchive } from './archive-format';
import { copySetting, readSetting, same } from './restore-settings';
import {
  plan,
  restoredPreferences,
  summary,
  type RestorePlan,
  type RestoreSummary,
} from './restore-plan';

type Preferences = PreferencesSnapshot['value'];
type AppConfig = Contracts['AppConfig'];
/** What an undo removed, and the replaced preference sections and settings it kept because they changed after the restore. */
export interface RestoreUndo {
  removed: { recordings: number; practice_records: number; speaker_references: number };
  kept: string[];
}

const JOURNAL_KEY = 'last-restore';
/** How long after a restore its undo is allowed: the 8 s undo bar plus margin for a slow request. */
const RESTORE_UNDO_WINDOW_S = 60;
/** Version 1 of the journal. A reader refuses any other version (ADR 0003). */
interface RestoreJournal {
  version: 1;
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

const NOT_ANALYZED = {
  code: 'NOT_ANALYZED',
  message:
    'Restored from a backup before its analysis finished. The recording is saved and can be analyzed.',
};
const RESTORE_STORES = [
  'sessions',
  'session_summaries',
  'jobs',
  'tombstones',
  'practice_tombstones',
  'staging',
  'preferences',
  'settings',
] as const;

/** Makes the change `planned` describes inside `tx`, with the journal that undoes it. */
async function apply(
  tx: StoreTransaction,
  store: BrowserStore,
  planned: RestorePlan,
  staged: Map<string, string>
): Promise<void> {
  const { accepted, acceptedJobs } = planned;
  const used = new Set(
    [...accepted, ...acceptedJobs].map((row) => row.audioId).filter((id): id is string => !!id)
  );
  await store.publishStaged(
    tx,
    [...used].map((id) => staged.get(id)!)
  );
  for (const row of accepted) {
    const current = currentSessionRow(row, 'reject');
    await request(
      tx.objectStore('sessions').add(
        {
          ...current,
          ...prepareSession(current.session).stored,
          audioId: row.audioId ? staged.get(row.audioId)! : null,
        },
        row.session.id
      )
    );
    await request(
      tx.objectStore('session_summaries').put(summaryOf(row.session, row.recordId), row.session.id)
    );
  }
  // No analysis runs for a restored job. One that was queued, running or held comes back as an
  // error, which Studio's library shows as a Couldn't finish row with Try again; take recovery looks for held
  // jobs only at startup, so a held one would stay hidden until a reload.
  for (const row of acceptedJobs) {
    const job =
      row.job.status === 'error'
        ? row.job
        : { ...row.job, status: 'error' as const, error: NOT_ANALYZED };
    await request(
      tx.objectStore('jobs').add(
        {
          ...row,
          job,
          audioId: staged.get(row.audioId)!,
          generation: 0,
          owner: null,
          leaseUntil: 0,
        } satisfies StoredJob,
        job.id
      )
    );
  }
  const settings = tx.objectStore('settings');
  for (const { key, value } of planned.practice) await request(settings.add(value, key));
  const { references, embeddings, preferences, config } = planned;
  if (references.added.length)
    await request(
      settings.put(
        [...((references.local as unknown[] | undefined) ?? []), ...references.added],
        REFERENCES_KEY
      )
    );
  if (embeddings.added.length)
    await request(
      settings.put(
        [...((embeddings.local as unknown[] | undefined) ?? []), ...embeddings.added],
        EMBEDDINGS_KEY
      )
    );
  const prefs = tx.objectStore('preferences');
  if (planned.replaced.some((name) => name.startsWith('preferences.'))) {
    await request(
      prefs.put(
        {
          revision: preferences.revision + 1,
          value: preferences.after,
        } satisfies PreferencesSnapshot,
        'current'
      )
    );
  }
  if (planned.replaced.some((name) => name.startsWith('settings.')))
    await request(settings.put(config.after, 'app-config'));
  for (const [original, id] of staged) {
    if (!used.has(original))
      await request(tx.objectStore('staging').put({ state: 'garbage', expiresAt: 0 }, id));
  }
  const journal: RestoreJournal = {
    version: 1,
    created_at: new Date(store.now()).toISOString(),
    applied_at: new Date(store.now()).toISOString(),
    sessions: accepted.map((row) => row.session.id),
    jobs: acceptedJobs.map((row) => row.job.id),
    practice_records: planned.practice.map(({ key }) =>
      key.slice(RECORD_KEY_PREFIX.PracticeRecord.length)
    ),
    references: references.added.map((row) => ({
      name: row.name,
      created_at: typeof row.created_at === 'string' ? row.created_at : '',
    })),
    replaced: planned.replaced,
    preferences: { before: preferences.before, after: preferences.after },
    config,
  };
  await request(prefs.put(journal, JOURNAL_KEY));
}

function changedEverything(store: BrowserStore) {
  store.changed({ kind: 'sessions' });
  store.changed({ kind: 'jobs' });
  store.changed({ kind: 'preferences' });
  store.changed({ kind: 'settings' });
}

/**
 * Restores the backup `blob`, or with `dryRun` only answers what a restore would add, skip and
 * replace. A recording already here or deleted here is skipped, or with `duplicates: 'error'`
 * refused, and then nothing changes.
 */
export async function restoreArchive(
  store: BrowserStore,
  blob: Blob,
  options: { dryRun?: boolean; duplicates?: 'error' | 'skip' } = {}
): Promise<RestoreSummary> {
  const { manifest, artifacts } = await readArchive(blob);
  const duplicates = options.duplicates ?? 'error';
  if (options.dryRun) {
    return transaction(store.database, [...RESTORE_STORES], 'readonly', async (tx) =>
      summary(await plan(tx, manifest, duplicates), true, manifest)
    );
  }
  const staged = new Map<string, string>();
  let published = false;
  try {
    for (const [id, artifact] of artifacts) staged.set(id, await store.stageBlob(artifact));
    const result = await transaction(
      store.database,
      [...RESTORE_STORES],
      'readwrite',
      async (tx) => {
        const planned = await plan(tx, manifest, duplicates);
        await apply(tx, store, planned, staged);
        return summary(planned, false, manifest);
      }
    );
    published = true;
    changedEverything(store);
    return result;
  } catch (error) {
    if (!published) await store.discardStaged([...staged.values()]);
    throw error;
  }
}

const EXPIRED = 'expired';

/** The journal to undo, or EXPIRED when its undo window has passed at `now`. */
function readJournal(value: unknown, now: number): RestoreJournal | typeof EXPIRED {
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

/** Undoes the last restore: removes what it added and puts back the preferences and settings it replaced, except one changed since. */
export async function undoRestore(store: BrowserStore): Promise<RestoreUndo> {
  const result = await transaction(
    store.database,
    [...SESSION_DELETE_STORES],
    'readwrite',
    async (tx) => {
      const prefs = tx.objectStore('preferences'),
        settings = tx.objectStore('settings');
      const journal = readJournal(await request(prefs.get(JOURNAL_KEY)), store.now());
      if (journal === EXPIRED) {
        await request(prefs.delete(JOURNAL_KEY));
        return EXPIRED;
      }
      const removed = { recordings: 0, practice_records: 0, speaker_references: 0 };
      // A recording deleted since the restore is already gone, and its tombstone stays.
      for (const id of journal.sessions) {
        if ((await request(tx.objectStore('sessions').get(id))) === undefined) continue;
        await deleteSessionRows(tx, id, null);
        removed.recordings++;
      }
      for (const id of journal.jobs) {
        const job = await request(tx.objectStore('jobs').get(id));
        if (!job) continue;
        await deleteSessionRows(tx, job.sessionId, null);
        removed.recordings++;
      }
      for (const id of journal.practice_records) {
        const key = RECORD_KEY_PREFIX.PracticeRecord + id;
        if ((await request(settings.get(key))) === undefined) continue;
        await request(settings.delete(key));
        removed.practice_records++;
      }
      const added = new Set(
        journal.references.map((row) => JSON.stringify(tombstoneKey.speakerReference(row)))
      );
      const references: unknown = await request(settings.get(REFERENCES_KEY));
      if (Array.isArray(references)) {
        const left = references.filter(
          (row: Parameters<typeof tombstoneKey.speakerReference>[0]) =>
            !added.has(JSON.stringify(tombstoneKey.speakerReference(row)))
        );
        removed.speaker_references = references.length - left.length;
        if (removed.speaker_references) await request(settings.put(left, REFERENCES_KEY));
      }

      const kept: string[] = [];
      const snapshot: PreferencesSnapshot | undefined = await request(prefs.get('current'));
      const preferences = snapshot?.value ?? { schema_version: 2 as const };
      let value: Record<string, unknown> = { ...preferences };
      const stored = (await request(settings.get('app-config'))) as AppConfig | undefined;
      let config = stored ?? journal.config.before;
      for (const name of journal.replaced) {
        const [kind, key] = name.split('.') as ['preferences' | 'settings', string];
        if (kind === 'preferences') {
          const section = key as keyof Preferences;
          if (!same(preferences[section], journal.preferences.after[section])) {
            kept.push(name);
            continue;
          }
          const { [section]: _, ...rest } = value;
          value =
            journal.preferences.before[section] === undefined
              ? rest
              : { ...rest, [section]: journal.preferences.before[section] };
        } else if (
          stored &&
          !same(readSetting(key, stored), readSetting(key, journal.config.after))
        ) {
          kept.push(name);
        } else {
          config = copySetting(key, journal.config.before, config);
        }
      }
      const restored = await restoredPreferences(tx, validatePreferences(value));
      if (!same(restored, preferences)) {
        await request(
          prefs.put(
            {
              revision: (snapshot?.revision ?? 0) + 1,
              value: restored,
            } satisfies PreferencesSnapshot,
            'current'
          )
        );
      }
      if (!journal.config.stored && same(config, journal.config.before))
        await request(settings.delete('app-config'));
      else if (!same(config, stored)) await request(settings.put(config, 'app-config'));
      await request(prefs.delete(JOURNAL_KEY));
      return { removed, kept };
    }
  );
  if (result === EXPIRED)
    throw new ApplicationError(
      'RESTORE_UNDO_UNAVAILABLE',
      'This restore is kept and can no longer be undone.',
      409
    );
  changedEverything(store);
  await store.collectGarbage();
  return result;
}
