import { decodeSession } from './session-reports';
import { isBlob, reportBlob } from '../application/analysis-report-payload';
import { ApplicationError, validate } from '../application/contracts';
import { jobRows, request, transaction, type StoreTransaction } from './database';
import { sha256 } from './blobs';
import { EMBEDDINGS_KEY, hasEmbeddingSession } from './import-merge';
import { currentSessionRow } from './session-provenance';
import { validateProvenance } from './types';
import type { BrowserStore, PreferencesSnapshot, SessionRow, StoredJob } from './types';
import { ARCHIVE_LIMITS, MAGIC, RESULT_MEDIA_TYPE, invalid, validateJson } from './archive-format';
import type { ArchivedJob, ArchivedSession, Artifact, Manifest } from './archive-format';

/** A finished job can outlive its session. Older jobs may still hold the only report. */
async function recoverSession(
  tx: StoreTransaction,
  { job, sessionId, audioId, audioType, provenance }: StoredJob
): Promise<SessionRow> {
  const summary = (await request(tx.objectStore('session_summaries').get(sessionId)))?.summary;
  const recordId = summary?.record_id ?? job.input?.record_id;
  return {
    session: {
      id: sessionId,
      filename: summary?.filename ?? job.filename ?? null,
      label: summary?.label ?? job.label ?? null,
      timestamp: summary?.timestamp || job.timestamp || job.created_at || '',
      has_audio: true,
      result: job.result ?? null,
    },
    audioId,
    audioType,
    models: provenance.models,
    ...(typeof recordId === 'string' ? { recordId } : {}),
    ...(job.result ? { provenance } : {}),
  };
}

function missingAudio(row: SessionRow | ArchivedJob): never {
  const recording = 'session' in row ? row.session : row.job;
  const name = recording.label || recording.filename || recording.id;
  throw new ApplicationError('RECORDING_UNREADABLE', `The audio for “${name}” is missing.`);
}

export async function exportArchive(store: BrowserStore, ids?: string[]): Promise<Blob> {
  const snapshot = await transaction(
    store.database,
    ['sessions', 'session_summaries', 'jobs', 'preferences', 'settings'],
    'readonly',
    async (tx) => {
      const sessions = (await request(tx.objectStore('sessions').getAll())).filter(
        (row) => row !== null
      );
      const saved = new Map(sessions.map((row) => [row.session.id, row]));
      const storedJobs = ids?.every((id) => saved.get(id)?.session.result != null)
        ? []
        : await jobRows(tx.objectStore('jobs'));
      const recovered = new Set<string>();
      for (const row of storedJobs) {
        const id = row.sessionId;
        if (row.job.status !== 'done' || (ids && !ids.includes(id))) continue;
        const existing = saved.get(id);
        if (
          recovered.has(id) ||
          (existing && existing.session.result == null && existing.audioId !== row.audioId)
        ) {
          const name = existing?.session.label || existing?.session.filename || id;
          throw new ApplicationError(
            'RECORDING_UNREADABLE',
            `Cannot match the analysis to recording “${name}”.`
          );
        }
        if (existing?.session.result != null) continue;
        recovered.add(id);
        if (!existing) sessions.push(await recoverSession(tx, row));
        else if (row.job.result != null) {
          // The v7 upgrade keeps the job's copy when the session still lacks its report.
          existing.session.result = row.job.result;
          if (existing.provenance === undefined)
            existing.provenance = existing.models?.length
              ? { ...row.provenance, models: existing.models }
              : row.provenance;
        }
      }
      const selected = ids ? sessions.filter((row) => ids.includes(row.session.id)) : sessions;
      if (ids && new Set(ids).size !== selected.length)
        throw new ApplicationError('NOT_FOUND', 'One or more selected recordings were deleted.');
      const settingsStore = tx.objectStore('settings');
      const settings: Manifest['settings'] = [];
      if (ids) {
        // A selective export carries only data about the selected recordings: their rows, audio and
        // speaker vectors. Preferences, app config, speaker references and practice history belong to
        // the whole profile and are exported only by a full backup.
        const embeddings: unknown = await request(settingsStore.get(EMBEDDINGS_KEY));
        const rows = Array.isArray(embeddings)
          ? embeddings.filter(
              (row: unknown) => hasEmbeddingSession(row) && ids.includes(row.session_id)
            )
          : [];
        if (rows.length) settings.push({ key: EMBEDDINGS_KEY, value: rows });
        return {
          sessions: selected,
          jobs: [],
          preferences: { schema_version: 2 as const },
          settings,
        };
      }
      const jobs: ArchivedJob[] = storedJobs
        .filter((row) => row.job.status !== 'done')
        // A stored job can hold properties set to undefined (an error without details), which JSON omits.
        .map(({ job, audioId, audioType, provenance, sessionId }) => ({
          job: JSON.parse(
            JSON.stringify({ ...job, created_at: job.created_at ?? job.timestamp })
          ) as ArchivedJob['job'],
          ...(provenance.rerun_of && job.created_at ? { requested_at: job.created_at } : {}),
          audioId,
          audioType,
          provenance,
          sessionId,
        }));
      const preferences: PreferencesSnapshot | undefined = await request(
        tx.objectStore('preferences').get('current')
      );
      const keys = (await request(settingsStore.getAllKeys())) as string[];
      for (const key of keys)
        settings.push({ key: String(key), value: await request(settingsStore.get(key)) });
      return {
        sessions: selected,
        jobs,
        preferences: preferences?.value ?? { schema_version: 2 as const },
        settings,
      };
    }
  );
  if (snapshot.sessions.length + snapshot.jobs.length > ARCHIVE_LIMITS.artifacts)
    invalid('Export contains too many recordings. Export a smaller selection.');
  const parts: Blob[] = [];
  const artifacts: Artifact[] = [];
  for (const row of snapshot.jobs) {
    validate('Job', row.job);
    validateProvenance(row.provenance);
  }
  for (const row of [...snapshot.sessions, ...snapshot.jobs]) {
    if (!row.audioId) {
      if ('job' in row || row.session.has_audio) missingAudio(row);
      continue;
    }
    if (artifacts.some((artifact) => artifact.id === row.audioId)) continue;
    const blob = await store.blobs.get(row.audioId).catch((error: unknown) => {
      if (error instanceof DOMException && error.name === 'NotFoundError') missingAudio(row);
      throw error;
    });
    if (blob.size > ARCHIVE_LIMITS.artifactBytes)
      invalid('A recording exceeds the archive artifact limit.');
    artifacts.push({
      id: row.audioId,
      byteLength: blob.size,
      mediaType: row.audioType ?? '',
      sha256: await sha256(blob),
    });
    parts.push(blob);
  }
  // Audio ids are UUIDs, so a report's id never equals one.
  const sessions: ArchivedSession[] = [];
  for (const [index, stored] of snapshot.sessions.entries()) {
    const decoded = await decodeSession(stored);
    const {
      session: { result, ...session },
      ...row
    } = currentSessionRow(decoded, 'reject');
    if (result === null) {
      sessions.push({ ...row, session, resultId: null });
      continue;
    }
    validateJson(result);
    // The legacy provenance conversion may have produced a different report.
    const blob =
      isBlob(stored.session.result) && decoded.session.result === result
        ? stored.session.result
        : reportBlob(result);
    if (blob.size > ARCHIVE_LIMITS.artifactBytes)
      invalid('A report exceeds the archive artifact limit.');
    const id = `result-${index + 1}`;
    artifacts.push({
      id,
      byteLength: blob.size,
      mediaType: RESULT_MEDIA_TYPE,
      sha256: await sha256(blob),
    });
    parts.push(blob);
    sessions.push({ ...row, session, resultId: id });
  }
  const { jobs, sessions: _, ...rest } = snapshot;
  const manifest: Omit<Manifest, 'version' | 'sessions'> & {
    version: 4;
    sessions: ArchivedSession[];
  } = {
    format: 'vocal-analyzer-backup',
    version: 4,
    sessions,
    ...rest,
    ...(jobs.length ? { jobs } : {}),
    artifacts,
  };
  validateJson(manifest);
  const body = JSON.stringify(manifest);
  const envelope = new Blob([JSON.stringify({ body, sha256: await sha256(new Blob([body])) })]);
  if (envelope.size > ARCHIVE_LIMITS.manifestBytes)
    invalid('Export metadata is too large. Export a smaller selection.');
  const length = new Uint8Array(4);
  new DataView(length.buffer).setUint32(0, envelope.size, false);
  const archive = new Blob([MAGIC, length, envelope, ...parts], {
    type: 'application/vnd.vocal-analyzer.backup',
  });
  if (archive.size > ARCHIVE_LIMITS.bytes)
    invalid('Export is too large. Export a smaller selection.');
  return archive;
}
