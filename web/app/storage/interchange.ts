import { ApplicationError, validate } from '../application/contracts';
import { validatePreferences } from './preferences';
import { jobRows, request, transaction } from './database';
import { sha256 } from './blobs';
import { EMBEDDINGS_KEY, REFERENCES_KEY, mergePreferences, mergeSetting } from './import-merge';
import { currentSessionRow } from './session-provenance';
import type { LegacySessionRow } from './session-provenance';
import { RECORD_KEY_PREFIX, summaryOf, tombstoneKey, validateProvenance } from './types';
import type { BrowserStore, PreferencesSnapshot, StoredJob, StoredSession } from './types';
import { ARCHIVE_LIMITS, MAGIC, RESULT_MEDIA_TYPE, invalid, readArchive, validateJson } from './archive-format';
import type { ArchivedJob, ArchivedSession, Artifact, Manifest } from './archive-format';

const NOT_ANALYZED = { code: 'NOT_ANALYZED', message: 'Restored from a backup before its analysis finished. The recording is saved and can be analyzed.' };
export async function exportArchive(store: BrowserStore, ids?: string[]): Promise<Blob> {
  const snapshot = await transaction(store.database, ['sessions', 'jobs', 'preferences', 'settings'], 'readonly', async tx => {
    const sessions: StoredSession[] = await request(tx.objectStore('sessions').getAll());
    const selected = ids ? sessions.filter(row => ids.includes(row.session.id)) : sessions;
    if (ids && new Set(ids).size !== selected.length) throw new ApplicationError('NOT_FOUND', 'One or more selected recordings were deleted.');
    const settingsStore = tx.objectStore('settings');
    const settings: Manifest['settings'] = [];
    if (ids) {
      // A selective export carries only data about the selected recordings: their rows, audio and
      // speaker vectors. Preferences, app config, speaker references and practice history belong to
      // the whole profile and are exported only by a full backup.
      const embeddings: unknown = await request(settingsStore.get(EMBEDDINGS_KEY));
      const rows = Array.isArray(embeddings) ? embeddings.filter(row => ids.includes(row?.session_id)) : [];
      if (rows.length) settings.push({ key: EMBEDDINGS_KEY, value: rows });
      return { sessions: selected, jobs: [], preferences: { schema_version: 2 as const }, settings };
    }
    // A finished job's recording belongs to its session row; every other job is a recording that
    // exists only in the jobs store.
    const jobs: ArchivedJob[] = (await jobRows(tx.objectStore('jobs')))
      .filter(row => row.job.status !== 'done')
      // A stored job can hold properties set to undefined (an error without details), which JSON omits.
      .map(({ job, audioId, audioType, provenance, sessionId }) => ({ job: JSON.parse(JSON.stringify(job)), audioId, audioType, provenance, sessionId }));
    const preferences: PreferencesSnapshot | undefined = await request(tx.objectStore('preferences').get('current'));
    const keys = await request(settingsStore.getAllKeys());
    for (const key of keys) settings.push({ key: String(key), value: await request(settingsStore.get(key)) });
    return { sessions: selected, jobs, preferences: preferences?.value ?? { schema_version: 2 as const }, settings };
  });
  if (snapshot.sessions.length + snapshot.jobs.length > ARCHIVE_LIMITS.artifacts) invalid('Export contains too many recordings. Export a smaller selection.');
  const parts: Blob[] = [];
  const artifacts: Artifact[] = [];
  // Rows go through the importer's conversion, so a backup holds only rows the importer accepts.
  snapshot.sessions = snapshot.sessions.map(row => { validate('Session', row.session); return currentSessionRow(row, 'reject'); });
  for (const row of snapshot.jobs) { validate('Job', row.job); validateProvenance(row.provenance); }
  for (const row of [...snapshot.sessions, ...snapshot.jobs]) {
    if (!row.audioId || artifacts.some(artifact => artifact.id === row.audioId)) continue;
    const blob = await store.blobs.get(row.audioId);
    if (blob.size > ARCHIVE_LIMITS.artifactBytes) invalid('A recording exceeds the archive artifact limit.');
    artifacts.push({ id: row.audioId, byteLength: blob.size, mediaType: row.audioType ?? '', sha256: await sha256(blob) });
    parts.push(blob);
  }
  // Audio ids are UUIDs, so a report's id never equals one.
  const sessions: ArchivedSession[] = [];
  for (const [index, { session: { result, ...session }, ...row }] of snapshot.sessions.entries()) {
    if (result === null) {
      sessions.push({ ...row, session, resultId: null });
      continue;
    }
    validateJson(result);
    const blob = new Blob([JSON.stringify(result)], { type: RESULT_MEDIA_TYPE });
    if (blob.size > ARCHIVE_LIMITS.artifactBytes) invalid('A report exceeds the archive artifact limit.');
    const id = `result-${index + 1}`;
    artifacts.push({ id, byteLength: blob.size, mediaType: RESULT_MEDIA_TYPE, sha256: await sha256(blob) });
    parts.push(blob);
    sessions.push({ ...row, session, resultId: id });
  }
  const { jobs, sessions: _, ...rest } = snapshot;
  const manifest: Omit<Manifest, 'version' | 'sessions'> & { version: 4; sessions: ArchivedSession[] } = {
    format: 'vocal-analyzer-backup', version: 4, sessions, ...rest, ...(jobs.length ? { jobs } : {}), artifacts,
  };
  validateJson(manifest);
  const body = JSON.stringify(manifest);
  const envelope = new Blob([JSON.stringify({ body, sha256: await sha256(new Blob([body])) })]);
  if (envelope.size > ARCHIVE_LIMITS.manifestBytes) invalid('Export metadata is too large. Export a smaller selection.');
  const length = new Uint8Array(4);
  new DataView(length.buffer).setUint32(0, envelope.size, false);
  const archive = new Blob([MAGIC, length, envelope, ...parts], { type: 'application/vnd.vocal-analyzer.backup' });
  if (archive.size > ARCHIVE_LIMITS.bytes) invalid('Export is too large. Export a smaller selection.');
  return archive;
}


export async function importArchive(
  store: BrowserStore, blob: Blob, options: { duplicates?: 'error' | 'skip' },
): Promise<{ imported: number; skipped: number }> {
  const { manifest, artifacts } = await readArchive(blob);
  const before = await store.getPreferences();
  const staged = new Map<string, string>();
  let published = false;
  try {
    for (const [id, artifact] of artifacts) staged.set(id, await store.stageBlob(artifact));
    const result = await transaction(store.database, ['sessions', 'session_summaries', 'jobs', 'tombstones', 'practice_tombstones', 'staging', 'preferences', 'settings'], 'readwrite', async tx => {
      const sessions = tx.objectStore('sessions');
      const jobs = await jobRows(tx.objectStore('jobs'));
      const reserved = new Set(jobs.map(row => row.sessionId));
      const jobIds = new Set(jobs.map(row => row.job.id));
      let skipped = 0;
      /** Whether this device can take a recording with this identity; throws unless duplicates are skipped. */
      const acceptable = async (sessionId: string, jobId?: string): Promise<boolean> => {
        if (await request(tx.objectStore('tombstones').get(sessionId))) {
          if (options.duplicates === 'skip') { skipped++; return false; }
          throw new ApplicationError('SESSION_DELETED', 'Backup includes a deleted recording. Import into a fresh profile to restore it.');
        }
        if (reserved.has(sessionId) || (jobId !== undefined && jobIds.has(jobId)) || await request(sessions.get(sessionId))) {
          if (options.duplicates === 'skip') { skipped++; return false; }
          throw new ApplicationError('ARCHIVE_DUPLICATE', 'Backup contains recordings already saved here. Choose skip duplicates to continue.');
        }
        return true;
      };
      const accepted: LegacySessionRow[] = [];
      for (const row of manifest.sessions) if (await acceptable(row.session.id)) accepted.push(row);
      const acceptedJobs: ArchivedJob[] = [];
      for (const row of manifest.jobs!) if (await acceptable(row.sessionId, row.job.id)) acceptedJobs.push(row);
      const preferences = tx.objectStore('preferences');
      const current: PreferencesSnapshot | undefined = await request(preferences.get('current'));
      if ((current?.revision ?? 0) !== before.revision) throw new ApplicationError('PREFERENCES_CONFLICT', 'Preferences changed during import. Retry the import.', 409);
      const used = new Set([...accepted, ...acceptedJobs].map(row => row.audioId).filter((id): id is string => !!id));
      await store.publishStaged(tx, [...used].map(id => staged.get(id)!));
      for (const row of accepted) {
        await request(sessions.add({ ...currentSessionRow(row, 'reject'), audioId: row.audioId ? staged.get(row.audioId)! : null }, row.session.id));
        await request(tx.objectStore('session_summaries').put(summaryOf(row.session), row.session.id));
      }
      // No analysis runs for a restored job. One that was queued, running or held comes back as an
      // error, which Studio's library shows as a Couldn't finish row with Try again; take recovery looks for held
      // jobs only at startup, so a held one would stay hidden until a reload.
      for (const row of acceptedJobs) {
        const job = row.job.status === 'error' ? row.job : { ...row.job, status: 'error' as const, error: NOT_ANALYZED };
        await request(tx.objectStore('jobs').add({ ...row, job, audioId: staged.get(row.audioId)!, generation: 0, owner: null, leaseUntil: 0 } satisfies StoredJob, job.id));
      }
      const merged = validatePreferences(mergePreferences(before.value, manifest.preferences));
      if (JSON.stringify(merged) !== JSON.stringify(before.value)) {
        await request(preferences.put({ revision: before.revision + 1, value: merged } satisfies PreferencesSnapshot, 'current'));
      }
      const settings = tx.objectStore('settings');
      const published = new Set(accepted.map(row => row.session.id));
      const tombstones = tx.objectStore('tombstones');
      for (const setting of manifest.settings) {
        let imported = setting.value;
        if (setting.key.startsWith(RECORD_KEY_PREFIX.PracticeRecord)
          && await request(tx.objectStore('practice_tombstones').get((imported as { id: string }).id))) continue;
        if (setting.key === REFERENCES_KEY && Array.isArray(imported)) {
          const retained = [];
          for (const row of imported) {
            if (typeof row?.name !== 'string' || !await request(tombstones.get(tombstoneKey.speakerReference(row)))) retained.push(row);
          }
          imported = retained;
        }
        const value = mergeSetting(setting.key, await request(settings.get(setting.key)), imported, published);
        if (value !== undefined) await request(settings.put(value, setting.key));
      }
      for (const [original, id] of staged) {
        if (!used.has(original)) await request(tx.objectStore('staging').put({ state: 'garbage', expiresAt: 0 }, id));
      }
      return { imported: accepted.length + acceptedJobs.length, skipped };
    });
    published = true;
    store.changed({ kind: 'sessions' }); store.changed({ kind: 'jobs' }); store.changed({ kind: 'preferences' }); store.changed({ kind: 'settings' });
    return { imported: result.imported, skipped: result.skipped };
  } catch (error) {
    if (!published) await store.discardStaged([...staged.values()]);
    throw error;
  }
}
