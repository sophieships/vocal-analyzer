import { ApplicationError } from '../application/contracts';
import type { Contracts } from '../application/contracts';
import { catalogDefaults } from '../application/catalog-defaults';
import { jobRows, request, type StoreTransaction } from './database';
import { EMBEDDINGS_KEY, REFERENCES_KEY, addedEmbeddings, addedReferences } from './import-merge';
import { validatePreferences } from './preferences';
import type { LegacySessionRow } from './session-provenance';
import { RECORD_KEY_PREFIX, tombstoneKey } from './types';
import type { PreferencesSnapshot } from './types';
import { restoredConfig, same } from './restore-settings';
import type { ArchivedJob, Manifest } from './archive-format';

type Preferences = PreferencesSnapshot['value'];
type AppConfig = Contracts['AppConfig'];
type Counts = Record<
  'sessions' | 'unfinished_analyses' | 'practice_records' | 'speaker_references',
  number
>;

/** What a restore adds, skips and replaces, as the installed `POST /backup/restore` answers. */
export interface RestoreSummary {
  dry_run: boolean;
  backup_version: number;
  added: Counts;
  skipped: Counts;
  replaced: string[];
}
/** Backup links must identify the same take. Undo checks the surviving local sessions. */
export async function restoredPreferences(
  tx: StoreTransaction,
  value: Preferences,
  incoming = new Set<string>(),
  archived?: LegacySessionRow[]
): Promise<Preferences> {
  if (!value.reference_recordings) return value;
  const references = { ...value.reference_recordings };
  for (const [goal, id] of Object.entries(references)) {
    if (incoming.has(id)) continue;
    const local = await request(tx.objectStore('sessions').get(id));
    const saved = archived?.find((row) => row.session.id === id);
    if (!local || (archived && (!saved || saved.session.timestamp !== local.session.timestamp)))
      delete references[goal];
  }
  return { ...value, reference_recordings: references };
}

/** The restore of `manifest` onto the stores `tx` holds, worked out before any change. */
export async function plan(tx: StoreTransaction, manifest: Manifest, duplicates: 'error' | 'skip') {
  const sessions = tx.objectStore('sessions'),
    settings = tx.objectStore('settings');
  const jobs = await jobRows(tx.objectStore('jobs'));
  const reserved = new Set(jobs.map((row) => row.sessionId));
  const jobIds = new Set(jobs.map((row) => row.job.id));
  const skipped: Counts = {
    sessions: 0,
    unfinished_analyses: 0,
    practice_records: 0,
    speaker_references: 0,
  };
  /** Whether this device can take a recording with this identity; throws unless duplicates are skipped. */
  const acceptable = async (
    kind: 'sessions' | 'unfinished_analyses',
    sessionId: string,
    jobId?: string
  ): Promise<boolean> => {
    if (await request(tx.objectStore('tombstones').get(sessionId))) {
      if (duplicates === 'skip') {
        skipped[kind]++;
        return false;
      }
      throw new ApplicationError(
        'SESSION_DELETED',
        'Backup includes a deleted recording. Import into a fresh profile to restore it.'
      );
    }
    if (
      reserved.has(sessionId) ||
      (jobId !== undefined && jobIds.has(jobId)) ||
      (await request(sessions.get(sessionId)))
    ) {
      if (duplicates === 'skip') {
        skipped[kind]++;
        return false;
      }
      throw new ApplicationError(
        'ARCHIVE_DUPLICATE',
        'Backup contains recordings already saved here. Choose skip duplicates to continue.'
      );
    }
    return true;
  };
  const accepted: LegacySessionRow[] = [];
  for (const row of manifest.sessions)
    if (await acceptable('sessions', row.session.id)) accepted.push(row);
  const acceptedJobs: ArchivedJob[] = [];
  for (const row of manifest.jobs!)
    if (await acceptable('unfinished_analyses', row.sessionId, row.job.id)) acceptedJobs.push(row);

  const backup = new Map(manifest.settings.map((item) => [item.key, item.value]));
  const practice: Array<{ key: string; value: unknown }> = [];
  for (const [key, value] of backup) {
    if (!key.startsWith(RECORD_KEY_PREFIX.PracticeRecord)) continue;
    const id = key.slice(RECORD_KEY_PREFIX.PracticeRecord.length);
    if (
      (await request(tx.objectStore('practice_tombstones').get(id))) ||
      (await request(settings.get(key))) !== undefined
    )
      skipped.practice_records++;
    else practice.push({ key, value });
  }
  const localReferences: unknown = await request(settings.get(REFERENCES_KEY));
  const offered = Array.isArray(backup.get(REFERENCES_KEY))
    ? (backup.get(REFERENCES_KEY) as Array<{ name?: unknown; created_at?: unknown }>)
    : [];
  const retained = [];
  for (const row of offered) {
    if (
      typeof row?.name !== 'string' ||
      !(await request(
        tx.objectStore('tombstones').get(tombstoneKey.speakerReference(row as { name: string }))
      ))
    )
      retained.push(row);
  }
  const references = addedReferences(localReferences, retained);
  skipped.speaker_references = offered.length - references.length;
  const localEmbeddings: unknown = await request(settings.get(EMBEDDINGS_KEY));
  const embeddings = addedEmbeddings(
    localEmbeddings,
    backup.get(EMBEDDINGS_KEY),
    new Set(accepted.map((row) => row.session.id))
  );

  const snapshot: PreferencesSnapshot | undefined = await request(
    tx.objectStore('preferences').get('current')
  );
  const saved = validatePreferences(snapshot?.value ?? { schema_version: 2 });
  // Only the sections the backup carries replace this device's. They are compared as the app reads
  // them, with the built-in values under the saved ones, and only a section that reads differently
  // is saved, so a built-in value stays built in.
  const read = (value: Preferences) => ({ ...catalogDefaults.preferences, ...value });
  const incoming = await restoredPreferences(
    tx,
    manifest.preferences,
    new Set(accepted.map((row) => row.session.id)),
    manifest.sessions
  );
  const sections = Object.keys(incoming).filter(
    (section) =>
      section !== 'schema_version' &&
      !same(read(incoming)[section as keyof Preferences], read(saved)[section as keyof Preferences])
  ) as Array<keyof Preferences>;
  const after = validatePreferences({
    ...saved,
    ...Object.fromEntries(sections.map((section) => [section, incoming[section]])),
  });
  const stored = (await request(settings.get('app-config'))) as Partial<AppConfig> | undefined;
  const current: AppConfig = { ...structuredClone(catalogDefaults.config), ...stored };
  const config = restoredConfig(current, backup.get('app-config'));
  const replaced = [
    ...sections.map((section) => `preferences.${section}`),
    ...config.changed.map((name) => `settings.${name}`),
  ];
  return {
    accepted,
    acceptedJobs,
    practice,
    skipped,
    replaced,
    references: { local: localReferences, added: references },
    embeddings: { local: localEmbeddings, added: embeddings },
    preferences: { revision: snapshot?.revision ?? 0, before: saved, after },
    config: { stored: stored !== undefined, before: current, after: config.config },
  };
}
export type RestorePlan = Awaited<ReturnType<typeof plan>>;

export function summary(planned: RestorePlan, dryRun: boolean, manifest: Manifest): RestoreSummary {
  const sessions = planned.accepted.length;
  return {
    dry_run: dryRun,
    backup_version: manifest.version,
    added: {
      sessions,
      unfinished_analyses: planned.acceptedJobs.length,
      practice_records: planned.practice.length,
      speaker_references: planned.references.added.length,
    },
    skipped: planned.skipped,
    replaced: planned.replaced,
  };
}
