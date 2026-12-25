// The backup file (.vab): its limits, its manifest's shape and its reader. README.md
// ("Backup format") describes the layout; interchange.ts exports and imports with it.
import { ApplicationError, validate } from '../application/contracts';
import { catalogDefaults } from '../application/catalog-defaults';
import { isRecord } from '../application/is-record';
import { validatePreferences } from './preferences';
import { sha256 } from './blobs';
import { EMBEDDINGS_KEY, hasEmbeddingSession } from './import-merge';
import { currentSessionRow } from './session-provenance';
import type { LegacySessionRow } from './session-provenance';
import { RECORD_KEY_PREFIX, normalizePracticeRecord, validateProvenance } from './types';
import type { PreferencesSnapshot, StoredJob } from './types';

export const MAGIC = 'VABAK001';
export const ARCHIVE_LIMITS = {
  bytes: 2 * 1024 ** 3,
  manifestBytes: 16 * 1024 ** 2,
  artifacts: 10_000,
  artifactBytes: 128 * 1024 ** 2,
};
export interface Artifact {
  id: string;
  byteLength: number;
  mediaType: string;
  sha256: string;
}
/** A recording without a saved session: its analysis failed, was cancelled or interrupted, is queued, or is held. */
export type ArchivedJob = Pick<
  StoredJob,
  'job' | 'audioId' | 'audioType' | 'provenance' | 'sessionId'
> & {
  /** UTC rerun request time. Older installed archives kept only the take date. */
  requested_at?: string;
};
export const RESULT_MEDIA_TYPE = 'application/json';
/** A version-4 session row: the report is the artifact `resultId` names, not `session.result`; a session saved without an analysis names none. */
export type ArchivedSession = Omit<LegacySessionRow, 'session'> & {
  session: Omit<LegacySessionRow['session'], 'result'>;
  resultId: string | null;
};
export interface Manifest {
  format: 'vocal-analyzer-backup';
  /**
   * Version 2 added `jobs`; a version-1 backup has none. Version 3 moved session provenance into the
   * report's block (ADR 0004): a version-3 session row carries `provenance` only when the build that
   * wrote it could not convert it, and every version's rows are read through the same conversion.
   * Version 4 carries each session's report as an artifact, so the manifest's size no longer grows
   * with the reports; the reader puts the report back into its row before anything else reads it.
   */
  version: 1 | 2 | 3 | 4;
  sessions: LegacySessionRow[];
  jobs?: ArchivedJob[];
  preferences: PreferencesSnapshot['value'];
  settings: Array<{ key: string; value: unknown }>;
  artifacts: Artifact[];
}
export function invalid(message: string): never {
  throw new ApplicationError('ARCHIVE_INVALID', message);
}
// A plain object's prototype is a realm's Object.prototype, whose own prototype is null.
// Checking the chain rather than this realm's Object.prototype keeps a clone made by
// another realm's structuredClone (jsdom runs the application with Node's) valid JSON.
function isPlainObject(value: object): boolean {
  const proto: unknown = Object.getPrototypeOf(value);
  return proto === null || Object.getPrototypeOf(proto) === null;
}
export function validateJson(value: unknown, depth = 0): void {
  if (depth > 80) invalid('Archive metadata is nested too deeply.');
  if (value === null || typeof value === 'boolean' || typeof value === 'string') return;
  if (typeof value === 'number' && Number.isFinite(value)) return;
  if (Array.isArray(value)) {
    for (const item of value) validateJson(item, depth + 1);
    return;
  }
  if (value && typeof value === 'object' && isPlainObject(value)) {
    for (const [key, item] of Object.entries(value)) {
      if (['__proto__', 'constructor', 'prototype'].includes(key))
        invalid('Archive metadata contains an unsafe property name.');
      validateJson(item, depth + 1);
    }
    return;
  }
  invalid('Archive metadata must contain finite JSON values.');
}

const VERSIONS: unknown[] = [1, 2, 3, 4] satisfies Array<Manifest['version']>;
/** Whether this is a backup this build reads. `readArchive` checks each collection and row before it uses them. */
function isManifest(value: unknown): value is Manifest {
  return (
    isRecord(value) && value.format === 'vocal-analyzer-backup' && VERSIONS.includes(value.version)
  );
}

/** `unreadable` counts the practice records left out of `manifest` because they fail their schema. */
export async function readArchive(
  blob: Blob
): Promise<{ manifest: Manifest; artifacts: Map<string, Blob>; unreadable: number }> {
  if (blob.size > ARCHIVE_LIMITS.bytes || blob.size < 12)
    invalid('Backup size is invalid or exceeds the 2 GiB limit.');
  const header = await blob.slice(0, 12).arrayBuffer();
  if (new TextDecoder().decode(header.slice(0, 8)) !== MAGIC)
    invalid('Unsupported backup. Choose a Vocal Analyzer browser backup (.vab).');
  const length = new DataView(header).getUint32(8, false);
  if (length < 1 || length > ARCHIVE_LIMITS.manifestBytes || 12 + length > blob.size)
    invalid('Backup manifest length is invalid.');
  let envelope: unknown;
  try {
    envelope = JSON.parse(await blob.slice(12, 12 + length).text());
  } catch {
    invalid('Backup manifest is not valid JSON.');
  }
  if (
    !isRecord(envelope) ||
    typeof envelope.body !== 'string' ||
    typeof envelope.sha256 !== 'string' ||
    (await sha256(new Blob([envelope.body]))) !== envelope.sha256
  )
    invalid('Backup manifest checksum failed. Use an intact backup.');
  let manifest: unknown;
  try {
    manifest = JSON.parse(envelope.body);
  } catch {
    invalid('Backup contents are not valid JSON.');
  }
  validateJson(manifest);
  if (!isManifest(manifest)) invalid('Backup version is unsupported.');
  manifest.jobs ??= [];
  if (
    !Array.isArray(manifest.sessions) ||
    !Array.isArray(manifest.jobs) ||
    manifest.sessions.length + manifest.jobs.length > ARCHIVE_LIMITS.artifacts ||
    !Array.isArray(manifest.artifacts) ||
    manifest.artifacts.length > ARCHIVE_LIMITS.artifacts ||
    !Array.isArray(manifest.settings) ||
    manifest.settings.length > ARCHIVE_LIMITS.artifacts
  )
    invalid('Backup collection limits exceeded.');
  manifest.preferences = validatePreferences(manifest.preferences);
  const artifactBlobs = new Map<string, Blob>();
  let offset = 12 + length;
  for (const artifact of manifest.artifacts) {
    if (
      !artifact ||
      typeof artifact.id !== 'string' ||
      !/^[a-zA-Z0-9_-]{1,160}$/.test(artifact.id) ||
      artifactBlobs.has(artifact.id) ||
      !Number.isSafeInteger(artifact.byteLength) ||
      artifact.byteLength < 0 ||
      artifact.byteLength > ARCHIVE_LIMITS.artifactBytes ||
      typeof artifact.mediaType !== 'string' ||
      artifact.mediaType.length > 200 ||
      typeof artifact.sha256 !== 'string' ||
      !/^[a-f0-9]{64}$/.test(artifact.sha256) ||
      offset + artifact.byteLength > blob.size
    )
      invalid('Backup has invalid, duplicate, or truncated artifacts.');
    const artifactBlob = blob.slice(offset, offset + artifact.byteLength, artifact.mediaType);
    if ((await sha256(artifactBlob)) !== artifact.sha256)
      invalid(`Recording checksum failed: ${artifact.id}. Use an intact backup.`);
    artifactBlobs.set(artifact.id, artifactBlob);
    offset += artifact.byteLength;
  }
  if (offset !== blob.size) invalid('Backup contains trailing data.');
  const results = new Set<string>();
  if (manifest.version >= 4) {
    for (const [index, row] of (manifest.sessions as unknown[]).entries()) {
      const { resultId, ...fields } = (row ?? {}) as Partial<ArchivedSession>;
      if (resultId === undefined || !fields.session || typeof fields.session !== 'object')
        invalid('A session in the backup has no report.');
      if ('result' in fields.session) invalid('A session in the backup has two reports.');
      if (resultId === null) {
        manifest.sessions[index] = {
          ...fields,
          session: { ...fields.session, result: null },
        } as LegacySessionRow;
        continue;
      }
      const artifact = typeof resultId === 'string' ? artifactBlobs.get(resultId) : undefined;
      if (!artifact || artifact.type !== RESULT_MEDIA_TYPE)
        invalid('A session in the backup has no report.');
      let result: unknown;
      try {
        result = JSON.parse(await artifact.text());
      } catch {
        invalid("A session's report in the backup is not valid JSON.");
      }
      validateJson(result);
      manifest.sessions[index] = {
        ...fields,
        session: { ...fields.session, result },
      } as LegacySessionRow;
      results.add(resultId);
    }
  }
  const sessionIds = new Set<string>();
  const used = new Set<string>();
  for (const row of manifest.sessions) {
    if (!row || typeof row !== 'object') invalid('Backup session metadata is invalid.');
    validate('Session', row.session);
    if (row.editedTranscript !== undefined) validate('EditedTranscript', row.editedTranscript);
    currentSessionRow(row, 'reject');
    if (sessionIds.has(row.session.id) || row.session.id.length > 160 || !row.session.id)
      invalid('Backup has duplicate or invalid session identities.');
    sessionIds.add(row.session.id);
    if (
      (row.audioId === null
        ? row.audioType !== null
        : typeof row.audioType !== 'string' || row.audioType.length > 200) ||
      row.session.has_audio !== (typeof row.audioId === 'string') ||
      (row.audioId !== null && !artifactBlobs.has(row.audioId))
    )
      invalid('Backup recording references are incomplete.');
    if (row.audioId) used.add(row.audioId);
  }
  const jobIds = new Set<string>();
  for (const row of manifest.jobs) {
    if (!row || typeof row !== 'object') invalid('Backup recording metadata is invalid.');
    validate('Job', row.job);
    validateProvenance(row.provenance);
    if (row.provenance.rerun_of) {
      // Only the browser used created_at for the request in older backups.
      if (row.requested_at === undefined && row.provenance.runtime.id !== 'installed')
        row.requested_at = row.job.created_at;
      if (row.requested_at !== undefined) {
        const date = row.requested_at;
        if (
          typeof date !== 'string' ||
          !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:[.]\d{1,6})?(?:Z|[+]00:00)$/.test(date) ||
          date.startsWith('0000') ||
          !Number.isFinite(Date.parse(date)) ||
          new Date(date).toISOString().slice(0, 19) !== date.slice(0, 19)
        )
          invalid('Invalid rerun request date.');
      }
    }
    // A retry analyzes with the job's saved config and preferences (application/browser.ts).
    validate('AppConfig', row.provenance.config);
    validate('Preferences', row.provenance.profile.preferences);
    // The application keys a job's session by the job's own identity; deletion and retry rely on it.
    if (
      row.job.status === 'done' ||
      jobIds.has(row.job.id) ||
      row.job.id.length > 160 ||
      !row.job.id ||
      row.sessionId !== row.job.id ||
      sessionIds.has(row.sessionId)
    ) {
      invalid('Backup has duplicate or invalid recording identities.');
    }
    jobIds.add(row.job.id);
    sessionIds.add(row.sessionId);
    if (
      typeof row.audioType !== 'string' ||
      row.audioType.length > 200 ||
      typeof row.audioId !== 'string' ||
      !artifactBlobs.has(row.audioId)
    )
      invalid('Backup recording references are incomplete.');
    used.add(row.audioId);
  }
  if ([...results].some((id) => used.has(id)) || used.size + results.size !== artifactBlobs.size)
    invalid('Backup includes unreferenced recording artifacts.');
  // Import stages only recordings; the reports now sit in their session rows.
  for (const id of results) artifactBlobs.delete(id);
  const settingsKeys = new Set<string>();
  const unreadable = new Set<Manifest['settings'][number]>();
  for (const item of manifest.settings) {
    if (
      !item ||
      typeof item.key !== 'string' ||
      !item.key ||
      item.key.length > 200 ||
      settingsKeys.has(item.key)
    )
      invalid('Backup settings keys are invalid or duplicated.');
    settingsKeys.add(item.key);
    validateJson(item.value);
    // The stored row holds what Settings saved; the app reads it over the catalog config, so it is checked that way.
    if (item.key === 'app-config')
      validate(
        'AppConfig',
        item.value && typeof item.value === 'object' && !Array.isArray(item.value)
          ? { ...catalogDefaults.config, ...item.value }
          : item.value
      );
    if (
      item.key === EMBEDDINGS_KEY &&
      (!Array.isArray(item.value) || item.value.some((row) => !hasEmbeddingSession(row)))
    )
      invalid('Backup speaker vectors must each name a session.');
    if (item.key.startsWith(RECORD_KEY_PREFIX.PracticeRecord)) {
      let record;
      try {
        record = normalizePracticeRecord(item.value);
      } catch {
        // One damaged record must not keep every recording in the backup from being restored.
        console.warn(`The backup's ${item.key} could not be read and is not restored.`);
        unreadable.add(item);
        continue;
      }
      if (item.key !== RECORD_KEY_PREFIX.PracticeRecord + record.id)
        invalid('Practice record identity does not match its storage key.');
    }
  }
  manifest.settings = manifest.settings.filter((item) => !unreadable.has(item));
  return { manifest, artifacts: artifactBlobs, unreadable: unreadable.size };
}
