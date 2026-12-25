import { ApplicationError } from '../application/contracts';
import type { Contracts } from '../application/contracts';
import { catalogDefaults } from '../application/catalog-defaults';
import { rowEntries, request, type StoreTransaction } from './database';
import { EMBEDDINGS_KEY, REFERENCES_KEY, addedEmbeddings, addedReferences } from './import-merge';
import { validatePreferences } from './preferences';
import type { LegacySessionRow } from './session-provenance';
import { RECORD_KEY_PREFIX, tombstoneKey } from './types';
import type { BrowserStore, PreferencesSnapshot, SessionRow } from './types';
import { sha256 } from './blobs';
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
  /** Names this restore to `undoRestore`; null on a dry run, which changes nothing. */
  restore_id: string | null;
  backup_version: number;
  added: Counts;
  skipped: Counts;
  replaced: string[];
}
/** Backup links must identify the same take. Undo checks the surviving local sessions. */
export async function restoredPreferences(
  tx: StoreTransaction,
  value: Preferences,
  available?: ReadonlyMap<string, string | undefined>,
  current?: Preferences
): Promise<Preferences> {
  if (!value.reference_recordings) return value;
  const references = { ...value.reference_recordings };
  for (const [goal, id] of Object.entries(references)) {
    const found = available ? available.has(id) : await request(tx.objectStore('sessions').get(id));
    if (found) continue;
    const previous = current?.reference_recordings?.[goal];
    if (previous && (await request(tx.objectStore('sessions').get(previous))))
      references[goal] = previous;
    else delete references[goal];
  }
  return { ...value, reference_recordings: references };
}

/** Read OPFS outside the transaction. Publication checks the same immutable blob is still attached. */
export async function verifyAudio(
  store: BrowserStore,
  manifest: Manifest,
  duplicates: 'error' | 'skip'
) {
  const digests = new Map(
    manifest.artifacts.filter((item) => item.byteLength).map((item) => [item.id, item.sha256])
  );
  const verified = new Map<string, string>();
  if (duplicates === 'error') return { verified, digests };
  const needed = new Set([
    ...Object.values(manifest.preferences.reference_recordings ?? {}),
    ...manifest.jobs!.map((row) => row.provenance.rerun_of),
  ]);
  for (const { session, audioId } of manifest.sessions) {
    if (!audioId || !needed.has(session.id)) continue;
    const local = await store.read<SessionRow>('sessions', session.id);
    if (!local?.audioId || local.session?.timestamp !== session.timestamp) continue;
    try {
      const blob = await store.blobs.get(local.audioId);
      if ((await sha256(blob)) === digests.get(audioId)) verified.set(session.id, local.audioId);
    } catch (error) {
      if (!(error instanceof DOMException && error.name === 'NotFoundError')) throw error;
    }
  }
  return { verified, digests };
}

function restoredJob(
  row: ArchivedJob,
  sourceDigest: string | undefined,
  retryDigest: string | undefined
): ArchivedJob {
  const source = row.provenance.rerun_of;
  if (source == null && row.job.input?.transcript_source == null) return row;
  const input = { ...row.job.input };
  // A retry can inherit a Practice link only from its verified source.
  if (source != null) delete input.record_id;
  const verified = sourceDigest && sourceDigest === retryDigest;
  if (!verified) delete input.transcript_source;
  const { requested_at, ...stored } = row;
  const job = { ...row.job, input };
  if (verified) {
    job.timestamp ??= job.created_at;
    if (requested_at === undefined) delete job.created_at;
    else job.created_at = requested_at;
  }
  return {
    ...stored,
    job,
    provenance: { ...row.provenance, rerun_of: verified ? source : null },
  };
}

/** The restore of `manifest` onto the stores `tx` holds, worked out before any change. */
export async function plan(
  tx: StoreTransaction,
  manifest: Manifest,
  duplicates: 'error' | 'skip',
  { verified, digests }: Awaited<ReturnType<typeof verifyAudio>>,
  unreadable: number
) {
  const sessions = tx.objectStore('sessions'),
    settings = tx.objectStore('settings');
  const jobs = await rowEntries(tx.objectStore('jobs'));
  const reserved = new Set(jobs.map(([key, row]) => row.sessionId ?? key));
  const jobIds = new Set(jobs.map(([key]) => key));
  // Only an imported take or a verified duplicate can be pinned or replaced by a retry.
  const available = new Map<string, string | undefined>();
  const skipped: Counts = {
    sessions: 0,
    unfinished_analyses: 0,
    practice_records: unreadable,
    speaker_references: 0,
  };
  /** Whether this device can take a recording with this identity; throws unless duplicates are skipped. */
  const acceptable = async (
    kind: 'sessions' | 'unfinished_analyses',
    sessionId: string,
    timestamp?: string,
    audioId?: string | null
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
    const local = await request(sessions.get(sessionId));
    if (
      local ||
      reserved.has(sessionId) ||
      (kind === 'unfinished_analyses' && jobIds.has(sessionId))
    ) {
      if (duplicates === 'skip') {
        if (
          local?.audioId &&
          audioId &&
          local.session?.timestamp === timestamp &&
          local.audioId === verified.get(sessionId)
        )
          available.set(sessionId, digests.get(audioId));
        if (local && !local.session)
          console.warn(
            `The saved recording ${sessionId} is damaged, so the backup's copy was not restored over it.`
          );
        skipped[kind]++;
        return false;
      }
      throw new ApplicationError(
        'ARCHIVE_DUPLICATE',
        'Backup contains recordings already saved here. Choose skip duplicates to continue.'
      );
    }
    if (kind === 'sessions') available.set(sessionId, audioId ? digests.get(audioId) : undefined);
    return true;
  };
  const accepted: LegacySessionRow[] = [];
  for (const row of manifest.sessions)
    if (await acceptable('sessions', row.session.id, row.session.timestamp, row.audioId))
      accepted.push(row);
  const acceptedJobs: ArchivedJob[] = [];
  for (const row of manifest.jobs!)
    if (await acceptable('unfinished_analyses', row.sessionId))
      acceptedJobs.push(
        restoredJob(row, available.get(row.provenance.rerun_of ?? ''), digests.get(row.audioId))
      );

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
  const incoming = await restoredPreferences(tx, manifest.preferences, available, saved);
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

export function summary(
  planned: RestorePlan,
  restoreId: string | null,
  manifest: Manifest
): RestoreSummary {
  const sessions = planned.accepted.length;
  return {
    dry_run: restoreId === null,
    restore_id: restoreId,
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
