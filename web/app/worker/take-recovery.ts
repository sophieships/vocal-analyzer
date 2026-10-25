// Saves or discards a live take whose tab closed before it was saved, from the take log.
import { ApplicationError } from '../application/contracts';
import type { Contracts } from '../application/contracts';
import { practiceRecord, submitPracticeAnalysis } from '../application/take-records';
import type { ApplicationOperations } from '../application/operations';
import type { TakeLog, TakeWriter } from '../storage/takes';
import { BYTES_PER_SAMPLE, recordingFile } from '../application/wav';
import type { BrowserLiveOptions } from './live-capture';

/** A live take whose tab closed before the take was saved. */
export interface InterruptedTake {
  id: string;
  /** Null when the log was written by a version this one cannot read. */
  startedAt: string | null;
  durationSeconds: number | null;
  label: string | null;
  /** False for a log this version cannot read: it can be downloaded as raw bytes or discarded. */
  savable: boolean;
  /** True when the user deleted the take's practice record: it can be downloaded or discarded. */
  deleted: boolean;
}
export const TAKE_RECORD_DELETED = "This take's record was deleted — it can't be saved again.";
const recordDeleted = () => new ApplicationError('practice_record_deleted', TAKE_RECORD_DELETED, 409);
export interface TakeRecovery {
  list(): Promise<InterruptedTake[]>;
  /** The take in the saved recording format, or the log's raw bytes when it cannot be read. */
  file(id: string): Promise<File>;
  /** Saves the take through the live save path and queues its analysis, then deletes the log. */
  save(id: string): Promise<RecoveredSave>;
  saveOwned(writer: TakeWriter): Promise<RecoveredSave>;
  discardOwned(writer: TakeWriter, jobId?: string | null): Promise<void>;
  discard(id: string): Promise<void>;
}

interface RecoveredSave { job_id: string; practice?: Contracts['PracticeRecord'] }

export function createTakeRecovery(takes: Pick<TakeLog, 'list' | 'read' | 'remove' | 'withLock' | 'update'>,
  finalize: BrowserLiveOptions['finalize'], application?: Pick<ApplicationOperations, 'createPracticeRecord' | 'listPracticeRecords' | 'submitHeldJob' | 'deleteSession' | 'hasAnalysis'>): TakeRecovery {
  async function recording(id: string) {
    const { record, chunks } = await takes.read(id);
    if (!record) return { record, file: new File(chunks, `unsaved-take-${id}.pcm`, { type: 'application/octet-stream' }) };
    const sampleCount = chunks.reduce((total, chunk) => total + chunk.byteLength / BYTES_PER_SAMPLE, 0);
    return { record, sampleCount, file: recordingFile(chunks, sampleCount, record.sampleRate, 'realtime-session.wav') };
  }
  async function save(id: string, remove: () => Promise<void>): Promise<RecoveredSave> {
    const { record, sampleCount, file } = await recording(id);
    if (!record) throw new ApplicationError('TAKE_UNREADABLE', 'This recording was stored by another version of Vocal Analyzer. Download it or discard it.');
    if (record.deleted) throw recordDeleted();
    const { exercise, ...settings } = record.settings;
    let jobId = record.jobId;
    const linked = application && jobId && (await submitPracticeAnalysis(application, jobId)).linked;
    if (!linked) {
      if (sampleCount! < record.sampleRate) throw new ApplicationError('AUDIO_TOO_SHORT', 'Less than one second was recorded, so the take cannot be analyzed. Download it or discard it.');
      jobId = (await finalize(file, settings, 'analyze', record.label ?? undefined, record.context?.record_id)).job_id;
      await takes.update(id, { jobId });
    }
    let practice: Contracts['PracticeRecord'] | undefined;
    if (record.context) {
      if (!application) throw new ApplicationError('TAKE_UNREADABLE', 'Practice recovery requires practice storage.');
      if (!linked && !(await submitPracticeAnalysis(application, jobId!)).linked)
        throw new ApplicationError('NOT_FOUND', 'The analysis is unavailable. Save again to retry.', 404);
      try {
        practice = await application.createPracticeRecord(practiceRecord(record.context, sampleCount! / record.sampleRate, {
          exercise: exercise?.title ?? null, ...record.practice, session_id: jobId!,
        }));
      } catch (error) {
        if (!(error instanceof ApplicationError && error.code === 'practice_record_deleted')) throw error;
        // The user deleted this take's record: no record links the analysis this save made.
        await deleteAnalysis(jobId!);
        await takes.update(id, { deleted: true });
        throw recordDeleted();
      }
      if (!practice.session_id || !await application.hasAnalysis(practice.session_id))
        throw new ApplicationError('NOT_FOUND', 'The saved practice record has no available analysis. Save again to retry.', 404);
      jobId = practice.session_id;
    }
    await remove();
    return { job_id: jobId!, practice };
  }
  async function deleteAnalysis(jobId: string) {
    try { await application!.deleteSession(jobId); }
    catch (error) { if (!(error instanceof ApplicationError && error.status === 404)) throw error; }
  }
  async function discard(id: string, remove: () => Promise<void>, knownJobId?: string | null) {
    const { record } = await takes.read(id);
    const jobId = record?.jobId ?? knownJobId;
    if (jobId) {
      if (!application) throw new ApplicationError('TAKE_UNREADABLE', 'Discard requires analysis storage.');
      // A practice record that links this analysis keeps it: the take was saved.
      const linked = record?.context && (await application.listPracticeRecords()).items.some(saved => saved.session_id === jobId);
      if (!linked) await deleteAnalysis(jobId);
    }
    await remove();
  }
  return {
    async list() {
      return (await takes.list()).map(({ id, record }) => ({
        id, startedAt: record?.startedAt ?? null, label: record?.label ?? null, savable: !!record, deleted: !!record?.deleted,
        durationSeconds: record ? record.sampleCount / record.sampleRate : null,
      }));
    },
    async file(id) { return (await recording(id)).file; },
    save: id => takes.withLock(id, remove => save(id, remove)),
    saveOwned: async writer => { await writer.flush(); return save(writer.id, () => writer.remove()); },
    discard: id => takes.withLock(id, remove => discard(id, remove)),
    discardOwned: (writer, jobId) => discard(writer.id, () => writer.remove(), jobId),
  };
}
