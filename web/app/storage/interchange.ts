import { ApplicationError, validate } from '../application/contracts';
import { validatePreferences } from './preferences';
import { jobRows, request, transaction } from './database';
import type { BrowserStore } from './store';
import { normalizePracticeRecord, summaryOf, tombstoneKey, validateProvenance } from './types';
import type { PreferencesSnapshot, StoredJob, StoredSession } from './types';

const MAGIC = 'VABAK001';
export const ARCHIVE_LIMITS = { bytes: 2 * 1024 ** 3, manifestBytes: 16 * 1024 ** 2, artifacts: 10_000, artifactBytes: 128 * 1024 ** 2 };
interface Artifact { id: string; byteLength: number; mediaType: string; sha256: string }
/** A recording without a saved session: its analysis failed, was cancelled or interrupted, is queued, or is held. */
type ArchivedJob = Pick<StoredJob, 'job' | 'audioId' | 'audioType' | 'provenance' | 'sessionId'>;
interface Manifest {
  format: 'vocal-analyzer-backup';
  /** Version 2 added `jobs`; a version-1 backup has none. */
  version: 1 | 2;
  sessions: StoredSession[];
  jobs?: ArchivedJob[];
  preferences: PreferencesSnapshot['value'];
  settings: Array<{ key: string; value: unknown }>;
  artifacts: Artifact[];
}
const EMBEDDINGS_KEY = 'speaker-embeddings';
const REFERENCES_KEY = 'speaker-references';
const NOT_ANALYZED = { code: 'NOT_ANALYZED', message: 'Restored from a backup before its analysis finished. The recording is saved and can be analyzed.' };
function invalid(message: string): never { throw new ApplicationError('ARCHIVE_INVALID', message); }
export async function sha256(blob: Blob): Promise<string> {
  return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', await blob.arrayBuffer())), byte => byte.toString(16).padStart(2, '0')).join('');
}
export function validateJson(value: unknown, depth = 0): void {
  if (depth > 80) invalid('Archive metadata is nested too deeply.');
  if (value === null || typeof value === 'boolean' || typeof value === 'string') return;
  if (typeof value === 'number' && Number.isFinite(value)) return;
  if (Array.isArray(value)) { for (const item of value) validateJson(item, depth + 1); return; }
  if (value && typeof value === 'object' && Object.getPrototypeOf(value) === Object.prototype) {
    for (const [key, item] of Object.entries(value)) {
      if (['__proto__', 'constructor', 'prototype'].includes(key)) invalid('Archive metadata contains an unsafe property name.');
      validateJson(item, depth + 1);
    }
    return;
  }
  invalid('Archive metadata must contain finite JSON values.');
}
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
  for (const row of snapshot.sessions) validate('Session', row.session);
  for (const row of snapshot.jobs) validate('Job', row.job);
  for (const row of [...snapshot.sessions, ...snapshot.jobs]) {
    validateProvenance(row.provenance);
    if (!row.audioId || artifacts.some(artifact => artifact.id === row.audioId)) continue;
    const blob = await store.blobs.get(row.audioId);
    if (blob.size > ARCHIVE_LIMITS.artifactBytes) invalid('A recording exceeds the archive artifact limit.');
    artifacts.push({ id: row.audioId, byteLength: blob.size, mediaType: row.audioType ?? '', sha256: await sha256(blob) });
    parts.push(blob);
  }
  const { jobs, ...rest } = snapshot;
  const manifest: Manifest = { format: 'vocal-analyzer-backup', version: 2, ...rest, ...(jobs.length ? { jobs } : {}), artifacts };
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

async function readArchive(blob: Blob): Promise<{ manifest: Manifest; artifacts: Map<string, Blob> }> {
  if (blob.size > ARCHIVE_LIMITS.bytes || blob.size < 12) invalid('Backup size is invalid or exceeds the 2 GiB limit.');
  const header = await blob.slice(0, 12).arrayBuffer();
  if (new TextDecoder().decode(header.slice(0, 8)) !== MAGIC) invalid('Unsupported backup. Choose a Vocal Analyzer browser backup (.vab).');
  const length = new DataView(header).getUint32(8, false);
  if (length < 1 || length > ARCHIVE_LIMITS.manifestBytes || 12 + length > blob.size) invalid('Backup manifest length is invalid.');
  let envelope: { body?: unknown; sha256?: unknown };
  try { envelope = JSON.parse(await blob.slice(12, 12 + length).text()); }
  catch { invalid('Backup manifest is not valid JSON.'); }
  if (!envelope || typeof envelope.body !== 'string' || typeof envelope.sha256 !== 'string'
    || await sha256(new Blob([envelope.body])) !== envelope.sha256) invalid('Backup manifest checksum failed. Use an intact backup.');
  let manifest: Manifest;
  try { manifest = JSON.parse(envelope.body); }
  catch { invalid('Backup contents are not valid JSON.'); }
  validateJson(manifest);
  if (!manifest || manifest.format !== 'vocal-analyzer-backup' || ![1, 2].includes(manifest.version)) invalid('Backup version is unsupported.');
  manifest.jobs ??= [];
  if (!Array.isArray(manifest.sessions) || !Array.isArray(manifest.jobs)
    || manifest.sessions.length + manifest.jobs.length > ARCHIVE_LIMITS.artifacts
    || !Array.isArray(manifest.artifacts) || manifest.artifacts.length > ARCHIVE_LIMITS.artifacts
    || !Array.isArray(manifest.settings) || manifest.settings.length > ARCHIVE_LIMITS.artifacts) invalid('Backup collection limits exceeded.');
  validatePreferences(manifest.preferences);
  const artifactBlobs = new Map<string, Blob>();
  let offset = 12 + length;
  for (const artifact of manifest.artifacts) {
    if (!artifact || typeof artifact.id !== 'string' || !/^[a-zA-Z0-9_-]{1,160}$/.test(artifact.id)
      || artifactBlobs.has(artifact.id) || !Number.isSafeInteger(artifact.byteLength)
      || artifact.byteLength < 0 || artifact.byteLength > ARCHIVE_LIMITS.artifactBytes
      || typeof artifact.mediaType !== 'string' || artifact.mediaType.length > 200
      || typeof artifact.sha256 !== 'string' || !/^[a-f0-9]{64}$/.test(artifact.sha256)
      || offset + artifact.byteLength > blob.size) invalid('Backup has invalid, duplicate, or truncated artifacts.');
    const artifactBlob = blob.slice(offset, offset + artifact.byteLength, artifact.mediaType);
    if (await sha256(artifactBlob) !== artifact.sha256) invalid(`Recording checksum failed: ${artifact.id}. Use an intact backup.`);
    artifactBlobs.set(artifact.id, artifactBlob);
    offset += artifact.byteLength;
  }
  if (offset !== blob.size) invalid('Backup contains trailing data.');
  const sessionIds = new Set<string>();
  const used = new Set<string>();
  for (const row of manifest.sessions) {
    if (!row || typeof row !== 'object') invalid('Backup session metadata is invalid.');
    validate('Session', row.session); validateProvenance(row.provenance);
    if (sessionIds.has(row.session.id) || row.session.id.length > 160 || !row.session.id) invalid('Backup has duplicate or invalid session identities.');
    sessionIds.add(row.session.id);
    if ((row.audioId === null ? row.audioType !== null : typeof row.audioType !== 'string' || row.audioType.length > 200)
      || row.session.has_audio !== (typeof row.audioId === 'string')
      || (row.audioId !== null && !artifactBlobs.has(row.audioId))) invalid('Backup recording references are incomplete.');
    if (row.audioId) used.add(row.audioId);
  }
  const jobIds = new Set<string>();
  for (const row of manifest.jobs) {
    if (!row || typeof row !== 'object') invalid('Backup recording metadata is invalid.');
    validate('Job', row.job); validateProvenance(row.provenance);
    // A retry analyzes with the job's saved config and preferences (application/browser.ts).
    validate('AppConfig', row.provenance.config); validate('Preferences', row.provenance.profile.preferences);
    // The application keys a job's session by the job's own identity; deletion and retry rely on it.
    if (row.job.status === 'done' || jobIds.has(row.job.id) || row.job.id.length > 160 || !row.job.id
      || row.sessionId !== row.job.id || sessionIds.has(row.sessionId)) {
      invalid('Backup has duplicate or invalid recording identities.');
    }
    jobIds.add(row.job.id); sessionIds.add(row.sessionId);
    if (typeof row.audioType !== 'string' || row.audioType.length > 200
      || typeof row.audioId !== 'string' || !artifactBlobs.has(row.audioId)) invalid('Backup recording references are incomplete.');
    used.add(row.audioId);
  }
  if (used.size !== artifactBlobs.size) invalid('Backup includes unreferenced recording artifacts.');
  const settingsKeys = new Set<string>();
  for (const item of manifest.settings) {
    if (!item || typeof item.key !== 'string' || !item.key || item.key.length > 200 || settingsKeys.has(item.key)) invalid('Backup settings keys are invalid or duplicated.');
    settingsKeys.add(item.key);
    validateJson(item.value);
    if (item.key === 'app-config') validate('AppConfig', item.value);
    if (item.key === EMBEDDINGS_KEY && (!Array.isArray(item.value)
      || item.value.some(row => !row || typeof row !== 'object' || typeof row.session_id !== 'string'))) invalid('Backup speaker vectors must each name a session.');
    if (item.key.startsWith('practice-record:')) {
      const record = normalizePracticeRecord(validate('PracticeRecord', item.value));
      item.value = record;
      if (item.key !== `practice-record:${record.id}`) invalid('Practice record identity does not match its storage key.');
    }
  }
  return { manifest, artifacts: artifactBlobs };
}

/*
 * Import merge rules. The browser keeps no modification time per field, so data already saved here
 * may be newer than the backup, and an import never replaces it:
 * - Preferences: a field the destination already has keeps its value. The backup fills only absent
 *   display fields, layout surfaces, per-surface display fields and per-metric target overrides.
 * - Speaker vectors: only rows for sessions this import publishes. Vectors for skipped, deleted or
 *   absent sessions are dropped, so an import never brings back data of a deleted recording.
 * - Speaker references: a backup reference is added when no local reference has the same name.
 * - Any other setting (app config, practice records): written only when the key is absent here.
 * - A practice record or speaker reference deleted here has a tombstone and is never imported, from a
 *   backup of any age.
 */
type Preferences = PreferencesSnapshot['value'];
function mergePreferences(local: Preferences, imported: Preferences): Preferences {
  const value: Preferences = structuredClone(local);
  for (const section of ['display', 'layout', 'target_overrides'] as const) {
    if (imported[section]) Object.assign(value, { [section]: { ...imported[section], ...local[section] } });
  }
  if (imported.surface_display) {
    const surfaces = { ...imported.surface_display, ...local.surface_display };
    for (const surface of Object.keys(surfaces)) surfaces[surface] = { ...imported.surface_display[surface], ...local.surface_display?.[surface] };
    value.surface_display = surfaces;
  }
  return value;
}
function mergeSetting(key: string, local: unknown, imported: unknown, published: Set<string>): unknown {
  if (key === EMBEDDINGS_KEY) {
    if (local !== undefined && !Array.isArray(local)) return undefined;
    const rows = (local ?? []) as Array<{ session_id: string }>;
    const additions = (imported as Array<{ session_id: string }>)
      .filter(row => published.has(row.session_id) && !rows.some(existing => existing.session_id === row.session_id));
    return additions.length ? [...rows, ...additions] : undefined;
  }
  if (local === undefined) return imported;
  if (key === REFERENCES_KEY && Array.isArray(local) && Array.isArray(imported)) {
    const names = new Set(local.map(row => row?.name));
    const additions = imported.filter(row => typeof row?.name === 'string' && !names.has(row.name));
    return additions.length ? [...local, ...additions] : undefined;
  }
  return undefined;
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
    const result = await transaction(store.database, ['sessions', 'session_summaries', 'jobs', 'tombstones', 'staging', 'preferences', 'settings'], 'readwrite', async tx => {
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
      const accepted: StoredSession[] = [];
      for (const row of manifest.sessions) if (await acceptable(row.session.id)) accepted.push(row);
      const acceptedJobs: ArchivedJob[] = [];
      for (const row of manifest.jobs!) if (await acceptable(row.sessionId, row.job.id)) acceptedJobs.push(row);
      const preferences = tx.objectStore('preferences');
      const current: PreferencesSnapshot | undefined = await request(preferences.get('current'));
      if ((current?.revision ?? 0) !== before.revision) throw new ApplicationError('PREFERENCES_CONFLICT', 'Preferences changed during import. Retry the import.', 409);
      const used = new Set([...accepted, ...acceptedJobs].map(row => row.audioId).filter((id): id is string => !!id));
      await store.publishStaged(tx, [...used].map(id => staged.get(id)!));
      for (const row of accepted) {
        await request(sessions.add({ ...row, audioId: row.audioId ? staged.get(row.audioId)! : null }, row.session.id));
        await request(tx.objectStore('session_summaries').put(summaryOf(row.session), row.session.id));
      }
      // No analysis runs for a restored job. One that was queued, running or held comes back as an
      // error, which Studio lists under Needs attention with Retry; take recovery looks for held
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
        if (setting.key.startsWith('practice-record:')
          && await request(tombstones.get(tombstoneKey.practiceRecord((imported as { id: string }).id)))) continue;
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
