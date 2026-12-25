import { summaryAnalysis } from '../application/analysis-report-payload';
import { ApplicationError, validate, validateSettings } from '../application/contracts';
import type { AnalysisSettings, Contracts } from '../application/contracts';
import { session_headline_keys } from '../application/catalog.json';
import type { SessionSummary } from '../application/generated';
import { sessionHeadlines } from '../application/headlines';
import { jobFailure } from '../application/job-failure';
import type { BlobRepository } from './blobs';

export interface AnalysisProvenance {
  settings: AnalysisSettings;
  config: Record<string, unknown>;
  profile: Record<string, unknown>;
  runtime: { id: string; version: string };
  models: Array<{ id: string; version: string; sha256: string }>;
  /** SHA-256 of the bytes the person gave the app, before any conversion or trim; null when unknown. Absent on rows written before ADR 0004. */
  input_sha256?: string | null;
  /** SHA-256 of the analyzed bytes when they differ from the input (a decoded or trimmed file), else null. */
  stored_sha256?: string | null;
  /** The session this analysis reruns, or null. */
  rerun_of?: string | null;
}
export type SessionRow = Omit<StoredSession, 'session'> & {
  session: Omit<Contracts['Session'], 'result'> & { result: Contracts['Session']['result'] | Blob };
  /** Practice sorts ties by analysis time without opening the report. */
  analyzedAt?: string;
};
export interface StoredSession {
  session: Contracts['Session'];
  audioId: string | null;
  audioType: string | null;
  /** The speaker models the analysis used; empty when it used none. */
  models: AnalysisProvenance['models'];
  /**
   * The provenance object stored beside the report before ADR 0004, present only when this build
   * could not turn it into the report's block. Backups carry it so a later build can convert it.
   */
  provenance?: unknown;
  /** The practice record this analysis was made for; the `record_id` index of the sessions store. */
  recordId?: string;
  /** The person's corrections to the transcript, timed against Whisper's words; a re-run keeps it. */
  editedTranscript?: Contracts['EditedTranscript'];
}
/**
 * A saved session's list fields and its report's capture and pitch aggregates, kept in `session_summaries` beside
 * the full row and written in the same transaction, so listing sessions never reads full reports.
 * `headlineKeys` records the catalog's `session_headline_keys` the headlines were computed for; listing
 * rebuilds a summary whose keys differ. `analysis` is null for a session saved without an analysis
 * (`has_analysis` false) and for one whose saved row could not be summarized: either is listed by
 * its identity and has no analysis for the exercise library.
 */
export interface StoredSessionSummary {
  summary: SessionSummary;
  reading?: Contracts['AnalysisReport']['reading_vowels'];
  analysis: Contracts['AnalysisReport']['analysis'] | null;
  headlineKeys: string[];
}
export function summaryOf(
  session: Contracts['Session'],
  recordId: string | null = null
): StoredSessionSummary {
  const { result } = session;
  const identity = {
    id: session.id,
    filename: session.filename,
    label: session.label,
    timestamp: session.timestamp,
    has_audio: session.has_audio,
    record_id: recordId,
  };
  if (result === null)
    return {
      summary: { ...identity, has_analysis: false },
      analysis: null,
      headlineKeys: [...session_headline_keys],
    };
  return {
    summary: {
      ...identity,
      has_analysis: true,
      duration_seconds: result.analysis.audio_info.duration_seconds,
      headlines: sessionHeadlines(result),
      method_versions: result.method_versions,
    },
    analysis: summaryAnalysis(result.analysis),
    reading: result.reading_vowels,
    headlineKeys: [...session_headline_keys],
  };
}
function validateSummary(stored: StoredSessionSummary): void {
  validate('SessionList', { items: [stored.summary], next_cursor: null });
  if (stored.analysis) validate('AnalysisReport', { analysis: stored.analysis });
}
/** The summary of a stored session row, or null when the row is too malformed to summarize. */
export function readableSummaryOf(row: unknown): StoredSessionSummary | null {
  try {
    const { session, recordId } = row as StoredSession;
    const stored = summaryOf(session, recordId);
    validateSummary(stored);
    return stored;
  } catch {
    return null;
  }
}
const text = (value: unknown) => (typeof value === 'string' ? value : null);
/** The list entry for a session row that `readableSummaryOf` rejects: its key plus whichever list fields are intact. */
export function unreadableSummaryOf(id: string, row: unknown): StoredSessionSummary {
  const session = ((row as { session?: unknown } | undefined)?.session ?? {}) as Record<
    string,
    unknown
  >;
  return {
    summary: {
      id,
      filename: text(session.filename),
      label: text(session.label),
      timestamp: text(session.timestamp) ?? '',
      record_id: text((row as Partial<StoredSession> | undefined)?.recordId),
    },
    analysis: null,
    headlineKeys: [...session_headline_keys],
  };
}
/** Whether a stored summary can be listed as it is; any other is rebuilt from its session. */
export function isCurrentSummary(stored: StoredSessionSummary): boolean {
  try {
    validateSummary(stored);
  } catch {
    return false;
  }
  return (
    'record_id' in stored.summary &&
    Array.isArray(stored.headlineKeys) &&
    stored.headlineKeys.length === session_headline_keys.length &&
    stored.headlineKeys.every((key, index) => key === session_headline_keys[index])
  );
}
export interface CheckpointIdentity {
  runtimeVersion: string;
  inputSha256: string;
  settingsDigest: string;
}
type Json = string | number | boolean | null | Json[] | { [key: string]: Json };
export interface Checkpoint extends CheckpointIdentity {
  stage: string;
  payload: Blob | Uint8Array | Json;
  updatedAt: number;
}
export interface StoredJob {
  /** Immutable local blob verified at restore. Never taken from an archive. */
  rerunAudioId?: string;
  job: Contracts['Job'];
  audioId: string;
  audioType: string;
  provenance: AnalysisProvenance;
  generation: number;
  owner: string | null;
  leaseUntil: number;
  sessionId: string;
}
/**
 * A stored job as lists show it. A row that fails its contract, as one saved by another version of
 * the app can, is listed as a failure under its store key, with the name and time it still has. The
 * stored row is not changed.
 */
export function listedJob(id: string, row: StoredJob): Contracts['Job'] {
  try {
    return validate('Job', row.job);
  } catch {
    const job = ((row as Partial<StoredJob>).job ?? {}) as Record<string, unknown>;
    const code = 'DETAILS_UNREADABLE';
    return {
      id,
      status: 'error',
      filename: text(job.filename),
      label: text(job.label),
      timestamp: text(job.timestamp) ?? text(job.created_at) ?? '',
      error: { code, message: jobFailure({ code }).text },
    };
  }
}
export interface PreferencesSnapshot {
  revision: number;
  value: Contracts['Preferences'];
}
export interface ModelArtifact {
  id: string;
  version: string;
  sha256: string;
  blobId: string;
  byteLength: number;
  mediaType: string;
}
/**
 * Keys in the `tombstones` store. A session tombstone is keyed by the bare session id; other deleted
 * items use array keys, which never equal a string key. A speaker reference is identified by its name
 * and enrollment time, so a later enrollment under the same name is a different item.
 */
export const tombstoneKey = {
  speakerReference: (row: { name: string; created_at?: unknown }): IDBValidKey => [
    'speaker-reference',
    row.name,
    typeof row.created_at === 'string' ? row.created_at : '',
  ],
};
export const RECORD_KEY_PREFIX = { PracticeRecord: 'practice-record:' } as const;
export interface Staging {
  state: 'writing' | 'garbage';
  expiresAt: number;
}
export const missing = (kind: string, id: string): never => {
  throw new ApplicationError('NOT_FOUND', `${kind} ${id} was not found.`, 404);
};
export interface StoreChange {
  kind: 'sessions' | 'jobs' | 'preferences' | 'settings' | 'models';
  id?: string;
}

export function validateProvenance(value: unknown): AnalysisProvenance {
  if (!value || typeof value !== 'object' || Array.isArray(value)) invalid();
  const p = value as AnalysisProvenance;
  validateSettings(p.settings);
  if (
    !p.config ||
    typeof p.config !== 'object' ||
    Array.isArray(p.config) ||
    !p.profile ||
    typeof p.profile !== 'object' ||
    Array.isArray(p.profile) ||
    !p.runtime ||
    typeof p.runtime.id !== 'string' ||
    !p.runtime.id ||
    typeof p.runtime.version !== 'string' ||
    !p.runtime.version
  )
    invalid();
  if (!modelList(p.models)) invalid();
  for (const hash of [p.input_sha256, p.stored_sha256])
    if (hash != null && (typeof hash !== 'string' || !/^[a-f0-9]{64}$/.test(hash))) invalid();
  if (p.rerun_of != null && typeof p.rerun_of !== 'string') invalid();
  return structuredClone(p);
}
function modelList(models: unknown): models is AnalysisProvenance['models'] {
  return (
    Array.isArray(models) &&
    models.every(
      (model: unknown) =>
        model &&
        typeof model === 'object' &&
        'id' in model &&
        typeof model.id === 'string' &&
        'version' in model &&
        typeof model.version === 'string' &&
        'sha256' in model &&
        typeof model.sha256 === 'string' &&
        /^[a-f0-9]{64}$/.test(model.sha256)
    )
  );
}
/** A session row's speaker models; a malformed list reads as none. */
export function readableModels(models: unknown): AnalysisProvenance['models'] {
  return modelList(models) ? models : [];
}
function invalid(): never {
  throw new ApplicationError('PROVENANCE_INVALID', 'Saved analysis provenance is incomplete.');
}

const PRACTICE_DETAILS_DEFAULTS = {
  error_unit: null,
  median_offset: null,
  offset_iqr: null,
  scored_seconds: null,
  segment_scores: null,
  phrase_text: null,
  chain_vowel: null,
  chain_index: null,
  chain_step: null,
  context: null,
};

export function normalizePracticeRecord(value: unknown): Contracts['PracticeRecord'] {
  // Records stored before the retention limit was removed carry its count.
  const { retention_dropped_count: _dropped, ...stored } = value as Record<string, unknown>;
  let record: Contracts['PracticeRecord'] = {
    ...PRACTICE_DETAILS_DEFAULTS,
    ...validate('PracticeRecord', { ...stored, context: null, segment_scores: null }),
  };
  for (const field of ['context', 'segment_scores'] as const) {
    try {
      record = validate('PracticeRecord', {
        ...record,
        [field]: (value as Record<string, unknown>)[field] ?? null,
      });
    } catch (error) {
      if (!(error instanceof ApplicationError) || error.code !== 'CONTRACT_INVALID') throw error;
      console.warn(`Practice record ${record.id}: ${field} could not be read and shows as empty.`);
    }
  }
  return record;
}

export const STORE_NAMES = [
  'sessions',
  'session_summaries',
  'jobs',
  'analysis_journal',
  'tombstones',
  'practice_tombstones',
  'preferences',
  'settings',
  'models',
  'staging',
] as const;
export type StoreName = (typeof STORE_NAMES)[number];

/**
 * The members of the store class in store.ts that the archive, model and practice-record modules use.
 * They take this interface, so they do not import store.ts, which imports them.
 */
export interface BrowserStore {
  readonly database: IDBDatabase;
  readonly blobs: BlobRepository;
  readonly now: () => number;
  changed(change: StoreChange): void;
  read<T>(name: StoreName, key: string): Promise<T | undefined>;
  stageBlob(blob: Blob): Promise<string>;
  publishStaged(tx: IDBTransaction, ids: string[]): Promise<void>;
  discardStaged(ids: string[]): Promise<void>;
  getPreferences(): Promise<PreferencesSnapshot>;
  collectGarbage(): Promise<void>;
}
