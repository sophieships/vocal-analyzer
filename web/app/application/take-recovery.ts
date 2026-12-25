// Saves or discards a live take whose tab closed before it was saved, from the take log.
import { ApplicationError } from './contracts';
import type { Contracts } from './contracts';
import { practiceRecord, submitPracticeAnalysis } from './take-records';
import type { ApplicationOperations } from './operations';
import type { TakeWriter } from './take-log';
import type { TakeLog } from '../storage/takes';
import { BYTES_PER_SAMPLE, recordingFile } from './wav';
import type { BrowserLiveOptions } from '../worker/live-capture';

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
export const TAKE_RECORD_DELETED = "This take's record was deleted, so it can't be saved again.";
const recordDeleted = () =>
  new ApplicationError('practice_record_deleted', TAKE_RECORD_DELETED, 409);
const unavailable = () =>
  new ApplicationError('NOT_FOUND', 'The analysis is unavailable. Save again to retry.', 404);
const unreadable = () =>
  new ApplicationError(
    'TAKE_UNREADABLE',
    'This recording was stored by another version of Vocal Analyzer. Download it or discard it.'
  );
export interface TakeRecovery {
  /**
   * The takes to offer. The takes whose record was deleted then leave the log, unless a read failed;
   * `alsoRead` is the last of the reads.
   */
  list(alsoRead?: () => Promise<unknown>): Promise<InterruptedTake[]>;
  /** The take in the saved recording format, or the log's raw bytes when it cannot be read. */
  file(id: string): Promise<File>;
  /** Saves the take through the live save path and queues its analysis, then deletes the log. */
  save(id: string): Promise<RecoveredSave>;
  saveOwned(writer: TakeWriter): Promise<RecoveredSave>;
  discardOwned(writer: TakeWriter, jobId?: string | null): Promise<void>;
  discard(id: string): Promise<void>;
}

interface RecoveredSave {
  job_id: string;
  practice?: Contracts['PracticeRecord'];
}

export function createTakeRecovery(
  takes: Pick<TakeLog, 'list' | 'metadata' | 'read' | 'remove' | 'withLock' | 'update' | 'forget'>,
  finalize: BrowserLiveOptions['finalize'],
  application?: Pick<
    ApplicationOperations,
    | 'createPracticeRecord'
    | 'listPracticeRecords'
    | 'submitHeldJob'
    | 'deleteSession'
    | 'hasAnalysis'
  >
): TakeRecovery {
  async function recording(id: string) {
    const { record, chunks } = await takes.read(id);
    if (!record)
      return {
        record,
        file: new File(chunks, `unsaved-take-${id}.pcm`, { type: 'application/octet-stream' }),
      };
    const sampleCount = chunks.reduce(
      (total, chunk) => total + chunk.byteLength / BYTES_PER_SAMPLE,
      0
    );
    return {
      record,
      sampleCount,
      file: recordingFile(chunks, sampleCount, record.sampleRate, 'realtime-session.wav'),
    };
  }
  async function save(id: string, remove: () => Promise<void>): Promise<RecoveredSave> {
    // The log commits its sample count with each batch of audio. A held job already
    // owns its WAV, so only a new upload needs the logged audio again.
    const record = await takes.metadata(id);
    if (!record) throw unreadable();
    if (record.deleted) throw recordDeleted();
    const { exercise, ...settings } = record.settings;
    async function upload(mode: 'hold' | 'analyze') {
      const { record: source, sampleCount, file } = await recording(id);
      if (!source || sampleCount !== source.sampleCount) throw unreadable();
      if (source.deleted) throw recordDeleted();
      if (sampleCount < source.sampleRate)
        throw new ApplicationError(
          'AUDIO_TOO_SHORT',
          'Less than one second was recorded, so the take cannot be analyzed. Download it or discard it.'
        );
      // The take id also deduplicates recordings if saving the returned job id fails.
      const jobId = (
        await finalize(
          file,
          settings,
          mode,
          source.label ?? undefined,
          source.context?.record_id ?? id
        )
      ).job_id;
      await takes.update(id, { jobId });
      return jobId;
    }
    if (record.owner === 'recording') {
      let jobId = record.jobId;
      if (!(application && jobId && (await submitPracticeAnalysis(application, jobId)).linked))
        jobId = await upload('analyze');
      if (application && !(await application.hasAnalysis(jobId))) throw unavailable();
      await remove();
      return { job_id: jobId };
    }
    if (!application)
      throw new ApplicationError('TAKE_UNREADABLE', 'Practice recovery requires practice storage.');
    const context = record.context!;
    // The record is created while its analysis is held, and only the analysis it links is submitted:
    // a save refused because the record was deleted leaves no analysis behind.
    async function link(jobId: string): Promise<Contracts['PracticeRecord'] | null> {
      let practice: Contracts['PracticeRecord'];
      try {
        practice = await application!.createPracticeRecord(
          practiceRecord(context, record!.sampleCount / record!.sampleRate, {
            exercise: exercise?.title ?? null,
            ...record!.practice,
          })
        );
      } catch (error) {
        if (!(error instanceof ApplicationError && error.code === 'practice_record_deleted'))
          throw error;
        await deleteAnalysis(jobId);
        await takes.update(id, { deleted: true });
        throw recordDeleted();
      }
      // A newer analysis may own the take. Verify that link before discarding the held copy.
      if (
        !practice.session_id ||
        !(await submitPracticeAnalysis(application!, practice.session_id)).linked
      )
        return null;
      if (!(await application!.hasAnalysis(practice.session_id))) throw unavailable();
      if (practice.session_id !== jobId) await deleteAnalysis(jobId);
      return practice;
    }
    const practice =
      (await link(record.jobId ?? (await upload('hold')))) ?? (await link(await upload('hold')));
    if (!practice) throw unavailable();
    await remove();
    return { job_id: practice.session_id!, practice };
  }
  async function deleteAnalysis(jobId: string) {
    try {
      await application!.deleteSession(jobId);
    } catch (error) {
      if (!(error instanceof ApplicationError && error.status === 404)) throw error;
    }
  }
  async function discard(id: string, remove: () => Promise<void>, knownJobId?: string | null) {
    const record = await takes.metadata(id);
    const jobId = record?.jobId ?? knownJobId;
    if (jobId) {
      if (!application)
        throw new ApplicationError('TAKE_UNREADABLE', 'Discard requires analysis storage.');
      // A practice record that links this analysis keeps it: the take was saved.
      const linked =
        record?.context &&
        (await application.listPracticeRecords()).items.some((saved) => saved.session_id === jobId);
      if (!linked) await deleteAnalysis(jobId);
    }
    await remove();
  }
  return {
    async list(alsoRead) {
      const rows = await takes.list();
      // A take whose record was deleted is not offered, and its rows go: the delete was on purpose.
      const deleted =
        application && rows.some((row) => row.record?.owner === 'practice')
          ? new Set((await application.listPracticeRecords()).deleted_ids)
          : new Set<string>();
      await alsoRead?.();
      const offered = [];
      for (const row of rows) {
        if (row.record?.owner === 'practice' && deleted.has(row.record.context!.record_id))
          // A row that stays is not offered either, and the next page load tries again.
          await takes
            .forget(row.id)
            .catch((error) => console.warn('A deleted take is still in the take log.', error));
        else offered.push(row);
      }
      return offered.map(({ id, record }) => ({
        id,
        startedAt: record?.startedAt ?? null,
        label: record?.label ?? null,
        savable: !!record,
        deleted: !!record?.deleted,
        durationSeconds: record ? record.sampleCount / record.sampleRate : null,
      }));
    },
    async file(id) {
      return (await recording(id)).file;
    },
    save: (id) => takes.withLock(id, (remove) => save(id, remove)),
    saveOwned: async (writer) => {
      await writer.flush();
      return save(writer.id, () => writer.remove());
    },
    discard: (id) => takes.withLock(id, (remove) => discard(id, remove)),
    discardOwned: (writer, jobId) => discard(writer.id, () => writer.remove(), jobId),
  };
}
