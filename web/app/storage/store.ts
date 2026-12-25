import { collectCheckpoints, keepsCheckpoint } from './analysis-journal';
import { decodeSession, prepareSession, type Completion } from './session-reports';
import { ApplicationError, validate } from '../application/contracts';
import type { Contracts, ErrorInfo } from '../application/contracts';
import { openOpfsBlobs } from './blobs';
import type { BlobRepository } from './blobs';
import {
  collectGarbage,
  discardStaged,
  publishStaged,
  removeUnindexedFiles,
  stageBlob,
} from './blob-staging';
import { jobRows, openDatabase, request, transaction, type StoreTransaction } from './database';
import { getPreferences, patchPreferences, replaceRecordingReferences } from './preference-rows';
import { missing, summaryOf, validateProvenance } from './types';
import { listSummaries } from './session-summaries';
import { putSetting, updateSetting } from './settings';
import type {
  AnalysisProvenance,
  BrowserStore as StoreMembers,
  ModelArtifact,
  PreferencesSnapshot,
  StoreChange,
  StoreName,
  StoredJob,
  SessionRow,
  StoredSession,
  StoredSessionSummary,
} from './types';
import { validateJson } from './archive-format';
import { exportArchive } from './interchange';
import {
  createPracticeRecord,
  deletePracticeRecord,
  listPracticeRecords,
} from './practice-records';
import { deleteModel, getModel, putModel } from './models';
import { claimed, claimJob, ClaimWatch, owns, recoverClaims, renewClaim } from './job-claims';
import {
  carriedFields,
  deleteSessionRows,
  replaceRerunSource,
  SESSION_DELETE_STORES,
  type EditConsumer,
} from './session-delete';
import { putEditedTranscript } from './edited-transcripts';

const unreadable = () =>
  new ApplicationError('RECORDING_UNREADABLE', 'The saved recording could not be read.');

function recordingAudioId(row: StoredJob | SessionRow, id: string) {
  if (
    !row.audioId ||
    ('job' in row ? row.job?.id !== id : row.session?.id !== id || !row.session.has_audio)
  )
    throw unreadable();
  return row.audioId;
}

export interface StoreOptions {
  name?: string;
  indexedDB?: IDBFactory;
  blobs?: BlobRepository;
  channel?: BroadcastChannel | null;
  /** Null keeps lease-only claim liveness; the default is `navigator.locks` when the browser has it. */
  locks?: LockManager | null;
  now?: () => number;
}

export async function openBrowserStore(options: StoreOptions = {}): Promise<BrowserStore> {
  const factory = options.indexedDB ?? globalThis.indexedDB;
  if (!factory)
    throw new ApplicationError('STORAGE_UNAVAILABLE', 'This browser needs IndexedDB support.');
  const name = options.name ?? 'vocal-analyzer';
  const blobs = options.blobs ?? (await openOpfsBlobs(name));
  const db = await openDatabase(factory, name);
  const channel =
    options.channel === undefined ? new BroadcastChannel(`${name}:changes`) : options.channel;
  const locks = options.locks === undefined ? (globalThis.navigator?.locks ?? null) : options.locks;
  const store = new BrowserStore(db, blobs, channel, options.now ?? Date.now, locks);
  await store.recover();
  return store;
}

export class BrowserStore implements StoreMembers {
  private listeners = new Set<(change: StoreChange) => void>();
  /** OPFS files found by the last garbage collection with no database row or staging record. */
  unindexedFiles: string[] = [];
  private readonly claims: ClaimWatch;
  constructor(
    readonly database: IDBDatabase,
    readonly blobs: BlobRepository,
    private readonly channel: BroadcastChannel | null,
    readonly now: () => number,
    private readonly locks: LockManager | null = null
  ) {
    this.claims = new ClaimWatch(this, locks);
    if (channel)
      channel.onmessage = (event: MessageEvent<StoreChange>) => {
        if (
          event.data &&
          ['sessions', 'jobs', 'preferences', 'settings', 'models'].includes(event.data.kind)
        ) {
          for (const listener of this.listeners) listener(event.data);
        }
      };
  }
  close(): void {
    this.claims.close();
    this.channel?.close();
    this.database.close();
    this.listeners.clear();
  }
  subscribe(listener: (change: StoreChange) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }
  changed(change: StoreChange): void {
    this.channel?.postMessage(change);
    for (const listener of this.listeners) listener(change);
  }
  async read<T>(name: StoreName, key: string): Promise<T | undefined> {
    return transaction(
      this.database,
      [name],
      'readonly',
      async (tx) => request(tx.objectStore(name).get(key)) as Promise<T | undefined>
    );
  }
  async all<T>(name: StoreName): Promise<T[]> {
    return transaction(
      this.database,
      [name],
      'readonly',
      async (tx) => request(tx.objectStore(name).getAll()) as Promise<T[]>
    );
  }
  stageBlob(blob: Blob): Promise<string> {
    return stageBlob(this, blob);
  }
  publishStaged(tx: StoreTransaction, ids: string[]): Promise<void> {
    return publishStaged(tx, ids);
  }
  discardStaged(ids: string[]): Promise<void> {
    return discardStaged(this, ids);
  }
  async createJob(
    job: Contracts['Job'],
    audio: Blob,
    provenance: AnalysisProvenance,
    sessionId = job.id
  ): Promise<string> {
    job = structuredClone(validate('Job', job));
    const snapshot = validateProvenance(provenance);
    validateJson(snapshot);
    if (!['queued', 'held'].includes(job.status))
      throw new ApplicationError('JOB_STATE', 'New jobs must be queued or held.');
    const recordId = job.input?.record_id;
    const existingTake = async (tx: StoreTransaction) => {
      if (await request(tx.objectStore('tombstones').get(sessionId)))
        throw new ApplicationError('SESSION_DELETED', 'This session was deleted.');
      if (typeof recordId !== 'string' || !recordId) return;
      const id = await request(tx.objectStore('jobs').index('record_id').getKey(recordId));
      if (typeof id === 'string') return id;
      return undefined;
    };
    // A recovered take can already be stored even when there is no room for a second copy.
    // Check again in the publishing transaction in case another tab saved it meanwhile.
    if (recordId) {
      const previous = await transaction(
        this.database,
        ['jobs', 'tombstones'],
        'readonly',
        existingTake
      );
      if (previous !== undefined) return previous;
    }
    const audioId = await this.stageBlob(audio);
    let previous: string | undefined;
    try {
      previous = await transaction(
        this.database,
        ['jobs', 'sessions', 'tombstones', 'staging'],
        'readwrite',
        async (tx) => {
          const sameTake = await existingTake(tx);
          if (sameTake !== undefined) return sameTake;
          const existing = await jobRows(tx.objectStore('jobs'));
          if (
            existing.some((row) => row.sessionId === sessionId) ||
            (await request(tx.objectStore('sessions').get(sessionId)))
          ) {
            throw new ApplicationError(
              'SESSION_EXISTS',
              'This recording identity is already in use.'
            );
          }
          await this.publishStaged(tx, [audioId]);
          await request(
            tx.objectStore('jobs').add(
              {
                job,
                audioId,
                audioType: audio.type,
                provenance: snapshot,
                sessionId,
                generation: 0,
                owner: null,
                leaseUntil: 0,
              } satisfies StoredJob,
              job.id
            )
          );
          return undefined;
        }
      );
    } catch (error) {
      await this.discardStaged([audioId]);
      throw error;
    }
    if (previous !== undefined) {
      await this.discardStaged([audioId]);
      return previous;
    }
    this.changed({ kind: 'jobs', id: job.id });
    return job.id;
  }
  // A restored analysis may have only a session. Check its file outside the IndexedDB
  // transaction so a missing or unreadable recording never releases the take log.
  async hasAnalysis(id: string): Promise<boolean> {
    const row =
      (await this.read<StoredJob>('jobs', id)) ?? (await this.read<SessionRow>('sessions', id));
    if (!row) return false;
    try {
      const audio = await this.blobs.get(recordingAudioId(row, id));
      if (!audio?.size) throw unreadable();
      await audio.slice(0, 1).arrayBuffer();
    } catch (error) {
      if (error instanceof DOMException && error.name === 'NotFoundError') throw unreadable();
      throw error;
    }
    return true;
  }
  async getJob(id: string, includeResult = true): Promise<Contracts['Job']> {
    const row = await this.read<StoredJob>('jobs', id);
    if (row && claimed(row)) this.claims.watch(id);
    const job = validate('Job', row?.job ?? missing('Job', id));
    if (includeResult && row && job.status === 'done' && job.result === undefined)
      job.result = (await this.getSession(row.sessionId)).result;
    return job;
  }
  async listJobs(status?: Contracts['Job']['status']): Promise<Contracts['Job'][]> {
    const rows = await transaction(this.database, ['jobs'], 'readonly', async (tx) =>
      status
        ? (await request(tx.objectStore('jobs').index('status').getAll(status))).filter(
            (row) => row !== null
          )
        : jobRows(tx.objectStore('jobs'))
    );
    for (const row of rows) if (claimed(row)) this.claims.watch(row.job.id);
    return rows.map((row) => validate('Job', row.job));
  }
  async submitHeldJob(id: string): Promise<void> {
    await transaction(
      this.database,
      ['jobs', 'sessions', 'tombstones'],
      'readwrite',
      async (tx) => {
        const jobs = tx.objectStore('jobs');
        const row = await request(jobs.get(id));
        if (row && claimed(row)) this.claims.watch(id);
        // A finished analysis restored from a backup has only its session.
        if (!row) {
          const saved = await request(tx.objectStore('sessions').get(id));
          if (!saved) return missing('Job', id);
          recordingAudioId(saved, id);
        }
        if (!row || !['held', 'error'].includes(validate('Job', row.job).status))
          throw new ApplicationError('JOB_STATE', 'This recording was already submitted.', 409, {
            status: row?.job.status ?? 'done',
          });
        if (row.job.status === 'error') {
          if (await request(tx.objectStore('tombstones').get(row.sessionId)))
            throw new ApplicationError('SESSION_DELETED', 'This session was deleted.');
          row.generation += 1;
          row.owner = null;
          row.leaseUntil = 0;
        }
        const { error: _error, ...job } = row.job;
        row.job = { ...job, status: 'queued' };
        await request(jobs.put(row, id));
      }
    );
    this.changed({ kind: 'jobs', id });
  }
  async getJobRecord(id: string): Promise<StoredJob> {
    const row = (await this.read<StoredJob>('jobs', id)) ?? missing('Job', id);
    validate('Job', row.job);
    validateProvenance(row.provenance);
    return row;
  }
  claimJob(id: string, owner: string, leaseMs?: number): ReturnType<typeof claimJob> {
    return claimJob(this, this.locks, id, owner, leaseMs);
  }
  renewClaim(id: string, generation: number, owner: string, leaseMs?: number): Promise<boolean> {
    return renewClaim(this, id, generation, owner, leaseMs);
  }
  /** `consumer` names this job as the user of its source's edited words. */
  async completeJob(
    id: string,
    generation: number,
    owner: string,
    completion: Completion,
    models?: AnalysisProvenance['models'],
    speakerVectorError: ErrorInfo | null = null,
    consumer?: EditConsumer
  ): Promise<boolean> {
    const { index: session, stored } = prepareSession(completion);
    let deleted: string[] = [];
    let referencesChanged = false;
    const saved = await transaction(
      this.database,
      [...SESSION_DELETE_STORES],
      'readwrite',
      async (tx) => {
        const jobs = tx.objectStore('jobs');
        const row = await request(jobs.get(id));
        if (
          !owns(row, generation, owner) ||
          (await request(tx.objectStore('tombstones').get(row.sessionId)))
        )
          return false;
        if (session.id !== row.sessionId || !session.has_audio)
          throw new ApplicationError(
            'SESSION_INVALID',
            'Completed session must reference its recording and reserved session identity.'
          );
        if (await request(tx.objectStore('sessions').get(session.id)))
          throw new ApplicationError(
            'SESSION_EXISTS',
            'This recording identity is already in use.'
          );
        if (models) row.provenance = validateProvenance({ ...row.provenance, models });
        const rerun = await replaceRerunSource(tx, row, this.now());
        ({ deleted } = rerun);
        if (deleted.length)
          referencesChanged = await replaceRecordingReferences(
            tx,
            deleted,
            rerun.discarded ? null : row.sessionId
          );
        if (rerun.discarded) return true;
        await request(tx.objectStore('analysis_journal').delete(id));
        const fields = carriedFields(row.job.input?.record_id, rerun.heir, consumer);
        await request(
          tx.objectStore('sessions').add(
            {
              ...stored,
              audioId: row.audioId,
              audioType: row.audioType,
              models: row.provenance.models,
              ...fields,
            } satisfies SessionRow,
            session.id
          )
        );
        await request(
          tx.objectStore('session_summaries').put(summaryOf(session, fields.recordId), session.id)
        );
        row.job = {
          ...row.job,
          status: 'done',
          speaker_vector_error: speakerVectorError,
        };
        delete row.job.result;
        row.owner = null;
        row.leaseUntil = 0;
        await request(jobs.put(row, id));
        return true;
      }
    );
    if (referencesChanged) this.changed({ kind: 'preferences', id: 'reference_recordings' });
    if (saved) {
      this.changed({ kind: 'sessions', id: session.id });
      this.changed({ kind: 'jobs', id });
    }
    for (const id of deleted) this.changed({ kind: 'sessions', id });
    if (deleted[0]) await this.collectGarbage();
    return saved;
  }
  async failJob(id: string, generation: number, owner: string, error: ErrorInfo): Promise<boolean> {
    validate('OperationError', error);
    const failed = await transaction(
      this.database,
      ['jobs', 'analysis_journal'],
      'readwrite',
      async (tx) => {
        const jobs = tx.objectStore('jobs');
        const row = await request(jobs.get(id));
        if (!owns(row, generation, owner)) return false;
        if (!keepsCheckpoint(error)) await request(tx.objectStore('analysis_journal').delete(id));
        row.job = { ...row.job, status: 'error', error };
        row.owner = null;
        row.leaseUntil = 0;
        await request(jobs.put(row, id));
        return true;
      }
    );
    if (failed) this.changed({ kind: 'jobs', id });
    return failed;
  }
  async cancelJob(id: string): Promise<void> {
    await transaction(this.database, ['jobs', 'analysis_journal'], 'readwrite', async (tx) => {
      const jobs = tx.objectStore('jobs');
      const row = await request(jobs.get(id));
      if (!row || row.job.status === 'done') return;
      await request(tx.objectStore('analysis_journal').delete(id));
      row.generation += 1;
      row.owner = null;
      row.leaseUntil = 0;
      row.job = {
        ...row.job,
        status: 'error',
        error: { code: 'CANCELLED', message: 'Analysis was canceled.' },
      };
      await request(jobs.put(row, id));
    });
    this.changed({ kind: 'jobs', id });
  }
  listSessionSummaries(): Promise<StoredSessionSummary[]> {
    return listSummaries(this.database);
  }
  async listSessionIds(): Promise<string[]> {
    return transaction(this.database, ['sessions'], 'readonly', async (tx) =>
      (await request(tx.objectStore('sessions').getAllKeys())).map(String)
    );
  }
  async getSessionRecord(id: string): Promise<StoredSession> {
    return decodeSession((await this.read<SessionRow>('sessions', id)) ?? missing('Session', id));
  }
  async getSession(id: string): Promise<Contracts['Session']> {
    return (await this.getSessionRecord(id)).session;
  }
  putEditedTranscript(id: string, edited: Contracts['EditedTranscript']): Promise<void> {
    return putEditedTranscript(this, id, edited);
  }
  async sessionAudio(id: string): Promise<Blob> {
    const row = (await this.read<SessionRow>('sessions', id)) ?? missing('Session', id);
    if (!row.audioId) missing('Audio', id);
    return new Blob([await this.blobs.get(row.audioId!)], { type: row.audioType ?? '' });
  }
  async jobAudio(id: string): Promise<Blob> {
    const row = await this.getJobRecord(id);
    return new Blob([await this.blobs.get(row.audioId)], { type: row.audioType });
  }
  /** With `onlyHeld`, rejects when the take was saved since it was held, maybe in another tab. */
  async deleteSession(id: string, onlyHeld = false): Promise<void> {
    const changed = await transaction(
      this.database,
      [...SESSION_DELETE_STORES],
      'readwrite',
      async (tx) => {
        const row = onlyHeld && (await request(tx.objectStore('jobs').get(id)));
        if (row && row.job.status !== 'held')
          throw new ApplicationError('JOB_STATE', 'This recording was already saved.', 409);
        await deleteSessionRows(tx, id, this.now());
        return replaceRecordingReferences(tx, [id], null);
      }
    );
    if (changed) this.changed({ kind: 'preferences', id: 'reference_recordings' });
    this.changed({ kind: 'sessions', id });
    this.changed({ kind: 'jobs' });
    await this.collectGarbage();
  }
  getPreferences(): Promise<PreferencesSnapshot> {
    return getPreferences(this);
  }
  patchPreferences(
    patch: Contracts['PreferencesPatch'],
    expectedRevision: number
  ): Promise<PreferencesSnapshot> {
    return patchPreferences(this, patch, expectedRevision);
  }
  createPracticeRecord(record: Contracts['PracticeRecord']): Promise<Contracts['PracticeRecord']> {
    return createPracticeRecord(this, record);
  }
  listPracticeRecords(): Promise<Contracts['PracticeRecord'][]> {
    return listPracticeRecords(this);
  }
  deletePracticeRecord(id: string): Promise<void> {
    return deletePracticeRecord(this, id);
  }
  async getSetting<T>(key: string): Promise<T | undefined> {
    return this.read<T>('settings', key);
  }
  putSetting(key: string, value: unknown): Promise<void> {
    return putSetting(this, key, value);
  }
  updateSetting<T>(key: string, update: (value: T | undefined) => T): Promise<void> {
    return updateSetting(this, key, update);
  }
  putModel(
    model: Omit<ModelArtifact, 'blobId' | 'byteLength' | 'mediaType'>,
    blob: Blob
  ): Promise<ModelArtifact> {
    return putModel(this, model, blob);
  }
  getModel(id: string): Promise<{ metadata: ModelArtifact; blob: Blob }> {
    return getModel(this, id);
  }
  deleteModel(id: string): Promise<void> {
    return deleteModel(this, id);
  }
  collectGarbage(): Promise<void> {
    return collectGarbage(this);
  }
  removeUnindexedFiles(ids: string[]): Promise<void> {
    return removeUnindexedFiles(this, ids);
  }
  async recover(): Promise<void> {
    await recoverClaims(this, this.locks);
    await collectCheckpoints(this);
  }
  exportArchive(sessionIds?: string[]): Promise<Blob> {
    return exportArchive(this, sessionIds);
  }
}
