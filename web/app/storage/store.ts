import { ApplicationError, validate } from '../application/contracts';
import type { Contracts, ErrorInfo } from '../application/contracts';
import { openOpfsBlobs, storageError } from './blobs';
import type { BlobRepository } from './blobs';
import { jobRows, openDatabase, request, transaction } from './database';
import type { StoreName } from './database';
import { validatePreferences, validatePreferencesPatch } from './preferences';
import { normalizePracticeRecord, isCurrentSummary, readableSummaryOf, summaryOf, tombstoneKey, unreadableSummaryOf, validateProvenance } from './types';
import type { AnalysisProvenance, ModelArtifact, PreferencesSnapshot, StoreChange, StoredJob, StoredSession, StoredSessionSummary } from './types';
import { exportArchive, importArchive, validateJson } from './interchange';
import { holdLock } from '../web-locks';

export interface StoreOptions {
  name?: string;
  indexedDB?: IDBFactory;
  blobs?: BlobRepository;
  channel?: BroadcastChannel | null;
  /** Null keeps lease-only claim liveness; the default is `navigator.locks` when the browser has it. */
  locks?: LockManager | null;
  now?: () => number;
}
interface Staging { state: 'writing' | 'garbage'; expiresAt: number }
const defaults = (): PreferencesSnapshot => ({ revision: 0, value: { schema_version: 2 } });
const missing = (kind: string, id: string): never => {
  throw new ApplicationError('NOT_FOUND', `${kind} ${id} was not found.`, 404);
};

export async function openBrowserStore(options: StoreOptions = {}): Promise<BrowserStore> {
  const factory = options.indexedDB ?? globalThis.indexedDB;
  if (!factory) throw new ApplicationError('STORAGE_UNAVAILABLE', 'This browser needs IndexedDB support.');
  const name = options.name ?? 'vocal-analyzer';
  const blobs = options.blobs ?? await openOpfsBlobs(name);
  const db = await openDatabase(factory, name);
  const channel = options.channel === undefined ? new BroadcastChannel(`${name}:changes`) : options.channel;
  const locks = options.locks === undefined ? globalThis.navigator?.locks ?? null : options.locks;
  const store = new BrowserStore(db, blobs, channel, options.now ?? Date.now, locks);
  await store.recover();
  return store;
}

export class BrowserStore {
  private listeners = new Set<(change: StoreChange) => void>();
  /** OPFS files found by the last garbage collection with no database row or staging record. */
  unindexedFiles: string[] = [];
  constructor(
    readonly database: IDBDatabase,
    readonly blobs: BlobRepository,
    private readonly channel: BroadcastChannel | null,
    private readonly now: () => number,
    private readonly locks: LockManager | null = null,
  ) {
    if (channel) channel.onmessage = (event: MessageEvent<StoreChange>) => {
      if (event.data && ['sessions', 'jobs', 'preferences', 'settings', 'models'].includes(event.data.kind)) {
        for (const listener of this.listeners) listener(event.data);
      }
    };
  }
  close(): void { this.channel?.close(); this.database.close(); this.listeners.clear(); }
  subscribe(listener: (change: StoreChange) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }
  changed(change: StoreChange): void {
    this.channel?.postMessage(change);
    for (const listener of this.listeners) listener(change);
  }
  async read<T>(name: StoreName, key: string): Promise<T | undefined> {
    return transaction(this.database, [name], 'readonly', async tx => request(tx.objectStore(name).get(key)));
  }
  async all<T>(name: StoreName): Promise<T[]> {
    return transaction(this.database, [name], 'readonly', async tx => request(tx.objectStore(name).getAll()));
  }
  async stageBlob(blob: Blob): Promise<string> {
    const id = crypto.randomUUID();
    await transaction(this.database, ['staging'], 'readwrite', async tx => {
      await request(tx.objectStore('staging').add({ state: 'writing', expiresAt: this.now() + 3_600_000 } satisfies Staging, id));
    });
    try { await this.blobs.put(id, blob); }
    catch (error) { await this.discardStaged([id]); storageError(error); }
    return id;
  }
  async publishStaged(tx: IDBTransaction, ids: string[]): Promise<void> {
    const staging = tx.objectStore('staging');
    for (const id of ids) {
      const record: Staging | undefined = await request(staging.get(id));
      if (!record || record.state !== 'writing') throw new ApplicationError('WRITE_INTERRUPTED', 'The recording write expired. Please retry.');
      await request(staging.delete(id));
    }
  }
  async discardStaged(ids: string[]): Promise<void> {
    await transaction(this.database, ['staging'], 'readwrite', async tx => {
      for (const id of ids) await request(tx.objectStore('staging').put({ state: 'garbage', expiresAt: 0 } satisfies Staging, id));
    });
    await this.removeGarbage(ids);
  }
  async createJob(job: Contracts['Job'], audio: Blob, provenance: AnalysisProvenance, sessionId = job.id): Promise<void> {
    job = structuredClone(validate('Job', job));
    const snapshot = validateProvenance(provenance);
    validateJson(snapshot);
    if (!['queued', 'held'].includes(job.status)) throw new ApplicationError('JOB_STATE', 'New jobs must be queued or held.');
    const audioId = await this.stageBlob(audio);
    try {
      await transaction(this.database, ['jobs', 'sessions', 'tombstones', 'staging'], 'readwrite', async tx => {
        if (await request(tx.objectStore('tombstones').get(sessionId))) throw new ApplicationError('SESSION_DELETED', 'This session was deleted.');
        const existing = await jobRows(tx.objectStore('jobs'));
        if (existing.some(row => row.sessionId === sessionId) || await request(tx.objectStore('sessions').get(sessionId))) {
          throw new ApplicationError('SESSION_EXISTS', 'This recording identity is already in use.');
        }
        await this.publishStaged(tx, [audioId]);
        await request(tx.objectStore('jobs').add({ job, audioId, audioType: audio.type, provenance: snapshot, sessionId, generation: 0, owner: null, leaseUntil: 0 } satisfies StoredJob, job.id));
      });
    } catch (error) { await this.discardStaged([audioId]); throw error; }
    this.changed({ kind: 'jobs', id: job.id });
  }
  async getJob(id: string): Promise<Contracts['Job']> {
    const row = await this.read<StoredJob>('jobs', id);
    return validate('Job', row?.job ?? missing('Job', id));
  }
  async listJobs(): Promise<Contracts['Job'][]> {
    return transaction(this.database, ['jobs'], 'readonly', async tx => (await jobRows(tx.objectStore('jobs'))).map(row => validate('Job', row.job)));
  }
  async retryJob(id: string): Promise<void> {
    await transaction(this.database, ['jobs', 'tombstones'], 'readwrite', async tx => {
      const jobs = tx.objectStore('jobs');
      const row: StoredJob = await request(jobs.get(id)) ?? missing('Job', id);
      if (!['held', 'error'].includes(row.job.status)) throw new ApplicationError('JOB_STATE', 'This recording was already submitted.', 409, { status: row.job.status });
      if (await request(tx.objectStore('tombstones').get(row.sessionId))) throw new ApplicationError('SESSION_DELETED', 'This session was deleted.');
      row.generation += 1; row.owner = null; row.leaseUntil = 0;
      const { error: _error, ...job } = row.job;
      row.job = { ...job, status: 'queued' };
      await request(jobs.put(row, id));
    });
    this.changed({ kind: 'jobs', id });
  }
  async getJobRecord(id: string): Promise<StoredJob> {
    const row = await this.read<StoredJob>('jobs', id) ?? missing('Job', id);
    validate('Job', row.job); validateProvenance(row.provenance);
    return row;
  }
  async submitHeldJob(id: string): Promise<void> {
    await transaction(this.database, ['jobs'], 'readwrite', async tx => {
      const jobs = tx.objectStore('jobs');
      const row: StoredJob = await request(jobs.get(id)) ?? missing('Job', id);
      if (row.job.status !== 'held') throw new ApplicationError('JOB_STATE', 'This recording was already submitted.', 409, { status: row.job.status });
      row.job.status = 'queued';
      await request(jobs.put(row, id));
    });
    this.changed({ kind: 'jobs', id });
  }
  /**
   * A claimant holds the job's Web Lock from claim until it calls `release`, so a claim whose lease
   * lapsed while its tab was throttled or frozen is still alive; only a lapsed lease with no held
   * lock is taken over. Without Web Locks, liveness is the lease alone.
   */
  async claimJob(id: string, owner: string, leaseMs = 60_000): Promise<{ job: Contracts['Job']; generation: number; audio: Blob; provenance: AnalysisProvenance; release: () => Promise<void> } | null> {
    if (!owner || !Number.isFinite(leaseMs) || leaseMs <= 0) throw new ApplicationError('CLAIM_INVALID', 'A job claim needs an owner and positive lease duration.');
    const release = this.locks ? await holdLock(this.locks, this.jobLock(id), { mode: 'exclusive', ifAvailable: true }) : async () => {};
    if (!release) return null;
    let row: StoredJob | null;
    try {
      row = await transaction(this.database, ['jobs', 'tombstones'], 'readwrite', async tx => {
        const jobs = tx.objectStore('jobs');
        const current: StoredJob | undefined = await request(jobs.get(id));
        if (!current || !['queued', 'analyzing', 'transcribing'].includes(current.job.status)
          || (current.owner && current.leaseUntil > this.now())
          || await request(tx.objectStore('tombstones').get(current.sessionId))) return null;
        current.generation += 1;
        current.owner = owner;
        current.leaseUntil = this.now() + leaseMs;
        current.job.status = 'analyzing';
        await request(jobs.put(current, id));
        return current;
      });
    } catch (error) { await release(); throw error; }
    if (!row) { await release(); return null; }
    this.changed({ kind: 'jobs', id });
    try {
      return { job: validate('Job', row.job), generation: row.generation, audio: new Blob([await this.blobs.get(row.audioId)], { type: row.audioType }), provenance: validateProvenance(row.provenance), release };
    } catch (cause) {
      const error = cause instanceof ApplicationError ? cause
        : new ApplicationError('RECORDING_UNREADABLE', 'The saved recording could not be read.', undefined, { reason: String(cause) });
      try { await this.failJob(id, row.generation, owner, { code: error.code, message: error.message, details: error.details ?? null }); }
      catch (failError) { console.error(`Could not mark job ${id} failed after its recording read failed.`, failError); }
      finally { await release(); }
      throw error;
    }
  }
  private jobLock(id: string): string { return `${this.database.name}:job:${id}`; }
  private async heldJobLocks(): Promise<Set<string>> {
    if (!this.locks) return new Set();
    return new Set(((await this.locks.query()).held ?? []).map(lock => lock.name ?? ''));
  }
  /** Every takeover (claim, cancel, retry, recovery) increments the generation, so the lease only decides when another claimant may take over. */
  private owns(row: StoredJob | undefined, generation: number, owner: string): row is StoredJob {
    return !!row && row.generation === generation && row.owner === owner
      && ['analyzing', 'transcribing'].includes(row.job.status);
  }
  async renewClaim(id: string, generation: number, owner: string, leaseMs = 60_000): Promise<boolean> {
    if (!Number.isFinite(leaseMs) || leaseMs <= 0) throw new ApplicationError('CLAIM_INVALID', 'A job claim needs a positive lease duration.');
    return transaction(this.database, ['jobs'], 'readwrite', async tx => {
      const jobs = tx.objectStore('jobs');
      const row: StoredJob | undefined = await request(jobs.get(id));
      if (!this.owns(row, generation, owner)) return false;
      row.leaseUntil = this.now() + leaseMs;
      await request(jobs.put(row, id));
      return true;
    });
  }
  async completeJob(id: string, generation: number, owner: string, session: Contracts['Session'], models?: AnalysisProvenance['models']): Promise<boolean> {
    session = structuredClone(validate('Session', session));
    const saved = await transaction(this.database, ['jobs', 'sessions', 'session_summaries', 'tombstones'], 'readwrite', async tx => {
      const jobs = tx.objectStore('jobs');
      const row: StoredJob | undefined = await request(jobs.get(id));
      if (!this.owns(row, generation, owner) || await request(tx.objectStore('tombstones').get(row.sessionId))) return false;
      if (session.id !== row.sessionId || !session.has_audio) throw new ApplicationError('SESSION_INVALID', 'Completed session must reference its recording and reserved session identity.');
      if (await request(tx.objectStore('sessions').get(session.id))) throw new ApplicationError('SESSION_EXISTS', 'This recording identity is already in use.');
      if (models) row.provenance = validateProvenance({ ...row.provenance, models });
      await request(tx.objectStore('sessions').add({ session, audioId: row.audioId, audioType: row.audioType, provenance: row.provenance } satisfies StoredSession, session.id));
      await request(tx.objectStore('session_summaries').put(summaryOf(session), session.id));
      row.job = { ...row.job, status: 'done', result: session.result };
      row.owner = null; row.leaseUntil = 0;
      await request(jobs.put(row, id));
      return true;
    });
    if (saved) { this.changed({ kind: 'sessions', id: session.id }); this.changed({ kind: 'jobs', id }); }
    return saved;
  }
  async failJob(id: string, generation: number, owner: string, error: ErrorInfo): Promise<boolean> {
    validate('OperationError', error);
    const failed = await transaction(this.database, ['jobs'], 'readwrite', async tx => {
      const jobs = tx.objectStore('jobs');
      const row: StoredJob | undefined = await request(jobs.get(id));
      if (!this.owns(row, generation, owner)) return false;
      row.job = { ...row.job, status: 'error', error };
      row.owner = null; row.leaseUntil = 0;
      await request(jobs.put(row, id));
      return true;
    });
    if (failed) this.changed({ kind: 'jobs', id });
    return failed;
  }
  async cancelJob(id: string): Promise<void> {
    await transaction(this.database, ['jobs'], 'readwrite', async tx => {
      const jobs = tx.objectStore('jobs');
      const row: StoredJob | undefined = await request(jobs.get(id));
      if (!row || row.job.status === 'done') return;
      row.generation += 1; row.owner = null; row.leaseUntil = 0;
      row.job = { ...row.job, status: 'error', error: { code: 'CANCELLED', message: 'Analysis was cancelled.' } };
      await request(jobs.put(row, id));
    });
    this.changed({ kind: 'jobs', id });
  }
  /**
   * Newest first. Reads session keys and `session_summaries`, and a full row only for a session whose
   * summary is missing or was computed for other headline keys. Such a session is listed with a rebuilt
   * summary, which is then stored in a separate transaction; if that write fails (for example the
   * storage quota is full) the list is still returned and the next list tries the repair again.
   */
  async listSessionSummaries(): Promise<StoredSessionSummary[]> {
    const { rows, stale } = await transaction(this.database, ['sessions', 'session_summaries'], 'readonly', async tx => {
      const sessions = tx.objectStore('sessions');
      const summaries = tx.objectStore('session_summaries');
      const [ids, keys, stored] = await Promise.all([
        request(sessions.getAllKeys()), request(summaries.getAllKeys()), request(summaries.getAll()),
      ]);
      const byId = new Map(keys.map((key, index) => [String(key), stored[index] as StoredSessionSummary]));
      const rows: StoredSessionSummary[] = [];
      const stale: string[] = [];
      for (const id of ids.map(String)) {
        let row = byId.get(id);
        if (!row || !isCurrentSummary(row)) {
          row = this.summaryFor(id, await request(sessions.get(id)));
          stale.push(id);
        }
        rows.push(row);
      }
      return { rows, stale };
    });
    validate('SessionList', { items: rows.map(row => row.summary), next_cursor: null });
    for (const row of rows) if (row.analysis) validate('AnalysisReport', { analysis: row.analysis });
    if (stale.length) await this.repairSummaries(stale).catch(() => undefined);
    return rows.sort((a, b) => b.summary.timestamp.localeCompare(a.summary.timestamp) || a.summary.id.localeCompare(b.summary.id));
  }
  private summaryFor(id: string, session: unknown): StoredSessionSummary {
    return readableSummaryOf(session) ?? unreadableSummaryOf(id, session);
  }
  /** Rebuilds each summary from the session row as it is now, so a session saved since the list read keeps its own summary. */
  private async repairSummaries(ids: string[]): Promise<void> {
    await transaction(this.database, ['sessions', 'session_summaries'], 'readwrite', async tx => {
      const sessions = tx.objectStore('sessions');
      const summaries = tx.objectStore('session_summaries');
      for (const id of ids) {
        const current: StoredSessionSummary | undefined = await request(summaries.get(id));
        if (current && isCurrentSummary(current)) continue;
        const session: unknown = await request(sessions.get(id));
        if (session !== undefined) await request(summaries.put(this.summaryFor(id, session), id));
      }
    });
  }
  async listSessionIds(): Promise<string[]> {
    return transaction(this.database, ['sessions'], 'readonly', async tx => (await request(tx.objectStore('sessions').getAllKeys())).map(String));
  }
  async getSessionRecord(id: string): Promise<StoredSession> {
    const row = await this.read<StoredSession>('sessions', id) ?? missing('Session', id);
    validate('Session', row.session); validateProvenance(row.provenance);
    return row;
  }
  async getSession(id: string): Promise<Contracts['Session']> { return (await this.getSessionRecord(id)).session; }
  async sessionAudio(id: string): Promise<Blob> {
    const row = await this.getSessionRecord(id);
    if (!row.audioId) missing('Audio', id);
    return new Blob([await this.blobs.get(row.audioId!)], { type: row.audioType ?? '' });
  }
  async jobAudio(id: string): Promise<Blob> {
    const row = await this.getJobRecord(id);
    return new Blob([await this.blobs.get(row.audioId)], { type: row.audioType });
  }
  async deleteSession(id: string): Promise<void> {
    await transaction(this.database, ['sessions', 'session_summaries', 'jobs', 'tombstones', 'staging', 'settings'], 'readwrite', async tx => {
      const sessions = tx.objectStore('sessions');
      const row: StoredSession | undefined = await request(sessions.get(id));
      await request(tx.objectStore('tombstones').put({ deletedAt: this.now() }, id));
      await request(sessions.delete(id));
      await request(tx.objectStore('session_summaries').delete(id));
      const settings = tx.objectStore('settings');
      const embeddings: Array<{ session_id: string }> | undefined = await request(settings.get('speaker-embeddings'));
      if (embeddings) await request(settings.put(embeddings.filter(row => row.session_id !== id), 'speaker-embeddings'));
      const jobs = tx.objectStore('jobs');
      const related = (await jobRows(jobs)).filter(job => job.sessionId === id);
      for (const job of related) await request(jobs.delete(job.job.id));
      const ids = new Set([row?.audioId, ...related.map(job => job.audioId)].filter((value): value is string => !!value));
      for (const blobId of ids) await request(tx.objectStore('staging').put({ state: 'garbage', expiresAt: 0 } satisfies Staging, blobId));
    });
    this.changed({ kind: 'sessions', id }); this.changed({ kind: 'jobs' });
    await this.collectGarbage();
  }
  async getPreferences(): Promise<PreferencesSnapshot> {
    const snapshot = await this.read<PreferencesSnapshot>('preferences', 'current') ?? defaults();
    validatePreferences(snapshot.value);
    return snapshot;
  }
  async patchPreferences(patch: Contracts['PreferencesPatch'], expectedRevision: number): Promise<PreferencesSnapshot> {
    validatePreferencesPatch(patch);
    validateJson(patch);
    const result = await transaction(this.database, ['preferences'], 'readwrite', async tx => {
      const prefs = tx.objectStore('preferences');
      const snapshot: PreferencesSnapshot = await request(prefs.get('current')) ?? defaults();
      if (snapshot.revision !== expectedRevision) throw new ApplicationError('PREFERENCES_CONFLICT', 'Preferences changed in another tab. Reload them before saving.', 409, { revision: snapshot.revision });
      const value = structuredClone(snapshot.value);
      if (patch.display != null) value.display = { ...value.display, ...patch.display };
      if (patch.layout) value.layout = { ...value.layout, ...patch.layout };
      for (const section of ['surface_display', 'target_overrides'] as const) {
        const updates = patch[section];
        if (!updates) continue;
        const target = { ...value[section] } as Record<string, Record<string, unknown>>;
        for (const [key, update] of Object.entries(updates)) {
          if (update === null) delete target[key];
          else target[key] = section === 'surface_display' ? { ...target[key], ...update } : { ...update };
        }
        Object.assign(value, { [section]: target });
      }
      validatePreferences(value);
      const next = { revision: snapshot.revision + 1, value };
      await request(prefs.put(next, 'current'));
      return next;
    });
    this.changed({ kind: 'preferences' });
    return result;
  }
  async createPracticeRecord(record: Contracts['PracticeRecord']): Promise<Contracts['PracticeRecord']> {
    validateJson(record);
    record = structuredClone(normalizePracticeRecord(validate('PracticeRecord', record)));
    const saved = await transaction(this.database, ['settings'], 'readwrite', async tx => {
      const settings = tx.objectStore('settings');
      const key = `practice-record:${record.id}`;
      const existing = await request(settings.get(key));
      if (existing) return normalizePracticeRecord(existing);
      await request(settings.add(record, key));
      return record;
    });
    this.changed({ kind: 'settings', id: `practice-record:${record.id}` });
    return saved;
  }
  async listPracticeRecords(): Promise<Contracts['PracticeRecord'][]> {
    return transaction(this.database, ['settings'], 'readonly', async tx => {
      const settings = tx.objectStore('settings');
      const keys = await request(settings.getAllKeys());
      const records: Contracts['PracticeRecord'][] = [];
      for (const key of keys) {
        if (typeof key === 'string' && key.startsWith('practice-record:')) {
          records.push(normalizePracticeRecord(await request(settings.get(key))));
        }
      }
      return records.sort((a, b) => b.timestamp.localeCompare(a.timestamp) || a.id.localeCompare(b.id));
    });
  }
  async deletePracticeRecord(id: string): Promise<void> {
    await transaction(this.database, ['settings', 'tombstones'], 'readwrite', async tx => {
      await request(tx.objectStore('tombstones').put({ deletedAt: this.now() }, tombstoneKey.practiceRecord(id)));
      await request(tx.objectStore('settings').delete(`practice-record:${id}`));
    });
    this.changed({ kind: 'settings', id: `practice-record:${id}` });
  }
  async getSetting<T>(key: string): Promise<T | undefined> { return this.read<T>('settings', key); }
  async putSetting(key: string, value: unknown): Promise<void> {
    validateJson(value);
    if (!key || key.length > 200) throw new ApplicationError('SETTING_INVALID', 'Setting key must contain 1–200 characters.');
    await transaction(this.database, ['settings'], 'readwrite', async tx => { await request(tx.objectStore('settings').put(value, key)); });
    this.changed({ kind: 'settings', id: key });
  }
  async updateSetting<T>(key: string, update: (value: T | undefined) => T): Promise<void> {
    if (!key || key.length > 200) throw new ApplicationError('SETTING_INVALID', 'Setting key must contain 1–200 characters.');
    await transaction(this.database, ['settings', 'tombstones'], 'readwrite', async tx => {
      const settings = tx.objectStore('settings');
      const previous: unknown = await request(settings.get(key));
      let value: unknown = update(structuredClone(previous) as T | undefined);
      validateJson(value);
      if (key === 'speaker-embeddings') {
        if (!Array.isArray(value)) throw new ApplicationError('SETTING_INVALID', 'Speaker embeddings must be an array.');
        const retained = [];
        for (const row of value) {
          if (!row || typeof row !== 'object' || typeof row.session_id !== 'string') {
            throw new ApplicationError('SETTING_INVALID', 'Speaker embedding requires a session identity.');
          }
          if (!await request(tx.objectStore('tombstones').get(row.session_id))) retained.push(row);
        }
        value = retained;
      }
      if (key === 'speaker-references') {
        if ((previous !== undefined && !Array.isArray(previous)) || !Array.isArray(value)) throw new ApplicationError('SETTING_INVALID', 'Speaker references must be an array.');
        const kept = new Set(value.map(row => JSON.stringify(tombstoneKey.speakerReference(row))));
        for (const row of previous ?? []) {
          const deleted = tombstoneKey.speakerReference(row);
          if (!kept.has(JSON.stringify(deleted))) await request(tx.objectStore('tombstones').put({ deletedAt: this.now() }, deleted));
        }
      }
      await request(settings.put(value, key));
    });
    this.changed({ kind: 'settings', id: key });
  }
  async putModel(model: Omit<ModelArtifact, 'blobId' | 'byteLength' | 'mediaType'>, blob: Blob): Promise<ModelArtifact> {
    const { sha256 } = await import('./interchange');
    if (await sha256(blob) !== model.sha256) throw new ApplicationError('MODEL_CHECKSUM', 'Downloaded model checksum does not match its manifest.');
    const blobId = await this.stageBlob(blob);
    const entry = { ...model, blobId, byteLength: blob.size, mediaType: blob.type };
    try {
      await transaction(this.database, ['models', 'staging'], 'readwrite', async tx => {
        const models = tx.objectStore('models');
        const previous: ModelArtifact | undefined = await request(models.get(model.id));
        await this.publishStaged(tx, [blobId]);
        await request(models.put(entry, model.id));
        if (previous) await request(tx.objectStore('staging').put({ state: 'garbage', expiresAt: 0 } satisfies Staging, previous.blobId));
      });
    } catch (error) { await this.discardStaged([blobId]); throw error; }
    this.changed({ kind: 'models', id: model.id });
    return entry;
  }
  async getModel(id: string): Promise<{ metadata: ModelArtifact; blob: Blob }> {
    const metadata = await this.read<ModelArtifact>('models', id) ?? missing('Model', id);
    return { metadata, blob: new Blob([await this.blobs.get(metadata.blobId)], { type: metadata.mediaType }) };
  }
  async deleteModel(id: string): Promise<void> {
    await transaction(this.database, ['models', 'staging'], 'readwrite', async tx => {
      const models = tx.objectStore('models');
      const row: ModelArtifact | undefined = await request(models.get(id));
      if (!row) return;
      await request(models.delete(id));
      await request(tx.objectStore('staging').put({ state: 'garbage', expiresAt: 0 } satisfies Staging, row.blobId));
    });
    this.changed({ kind: 'models', id });
    await this.collectGarbage();
  }
  private async removeGarbage(ids: string[]): Promise<void> {
    for (const id of ids) {
      await this.blobs.remove(id);
      await transaction(this.database, ['staging'], 'readwrite', async tx => {
        const staging = tx.objectStore('staging');
        const row: Staging | undefined = await request(staging.get(id));
        if (row?.state === 'garbage') await request(staging.delete(id));
      });
    }
  }
  /**
   * Removes only files that this database recorded an intent to delete: a garbage staging record
   * (deletion, discarded or replaced writes) or an expired writing record (an abandoned write).
   * A file with neither a row nor a staging record is kept, because it is what remains of every
   * recording when IndexedDB is lost while OPFS survives. `unindexedFiles` lists those files.
   */
  async collectGarbage(): Promise<void> {
    const files = await this.blobs.keys();
    const { ids, unindexed } = await transaction(this.database, ['staging', 'sessions', 'jobs', 'models'], 'readwrite', async tx => {
      const sessions: Array<StoredSession | null> = await request(tx.objectStore('sessions').getAll());
      const jobs = await jobRows(tx.objectStore('jobs'));
      const models: ModelArtifact[] = await request(tx.objectStore('models').getAll());
      const referenced = new Set([...sessions.map(row => row?.audioId), ...jobs.map(row => row.audioId), ...models.map(row => row.blobId)]);
      const staging = tx.objectStore('staging');
      const keys = new Set((await request(staging.getAllKeys())).map(String));
      const result: string[] = [];
      for (const key of keys) {
        const entry: Staging = await request(staging.get(key));
        if (!referenced.has(key) && (entry.state === 'garbage' || entry.expiresAt < this.now())) {
          await request(staging.put({ state: 'garbage', expiresAt: 0 } satisfies Staging, key));
          result.push(key);
        }
      }
      return { ids: result, unindexed: files.filter(file => !referenced.has(file) && !keys.has(file)) };
    });
    this.unindexedFiles = unindexed;
    await this.removeGarbage(ids);
  }
  /**
   * Deletes files the user chose from `unindexedFiles`. The inventory is taken again first, so a
   * file that gained a database row or staging record since the list was shown is kept.
   */
  async removeUnindexedFiles(ids: string[]): Promise<void> {
    await this.collectGarbage();
    const unindexed = new Set(this.unindexedFiles);
    for (const id of ids) if (unindexed.has(id)) await this.blobs.remove(id);
    await this.collectGarbage();
  }
  async recover(): Promise<void> {
    const held = await this.heldJobLocks();
    await transaction(this.database, ['jobs'], 'readwrite', async tx => {
      const jobs = tx.objectStore('jobs');
      const rows = await jobRows(jobs);
      for (const row of rows) {
        if (['analyzing', 'transcribing'].includes(row.job.status) && row.leaseUntil <= this.now() && !held.has(this.jobLock(row.job.id))) {
          row.generation += 1; row.owner = null; row.leaseUntil = 0;
          row.job = { ...row.job, status: 'error', error: { code: 'INTERRUPTED', message: 'Analysis was interrupted. The recording is saved and can be analyzed again.' } };
          await request(jobs.put(row, row.job.id));
        }
      }
    });
    await this.collectGarbage();
  }
  exportArchive(sessionIds?: string[]): Promise<Blob> { return exportArchive(this, sessionIds); }
  importArchive(blob: Blob, options: { duplicates?: 'error' | 'skip' } = {}): Promise<{ imported: number; skipped: number }> {
    return importArchive(this, blob, options);
  }
}
