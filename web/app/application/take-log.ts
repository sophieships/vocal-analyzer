// The take log's row and the writer a live take writes it through. storage/takes.ts keeps the
// log in IndexedDB and storage/memory-takes.ts keeps it in page memory.
import type { AnalysisSettings, Contracts } from './contracts';
import type { PracticeRecordCreate2 } from './generated';

/** What the log records about the live take that writes it. */
export interface TakeLogRecord {
  version: 1;
  /** `practice` for a Practice take, logged under its record id with its context; `recording` for a browser-release recording. */
  owner: 'practice' | 'recording';
  id: string;
  startedAt: string;
  sampleRate: number;
  /** The take's recording limit; the log refuses appends beyond it. */
  maxSamples: number;
  sampleCount: number;
  chunkCount: number;
  settings: AnalysisSettings & {
    exercise?: NonNullable<Contracts['RealtimeStart']['exercise']> | null;
  };
  context?: Contracts['TakeContext'];
  jobId?: string;
  practice?: Partial<PracticeRecordCreate2>;
  label: string | null;
  /** Set when a save found the take's practice record deleted; the take cannot be saved again. */
  deleted?: boolean;
}
export type TakePatch = Partial<
  Pick<
    TakeLogRecord,
    'context' | 'jobId' | 'practice' | 'sampleRate' | 'maxSamples' | 'settings' | 'deleted'
  >
>;
export interface TakeWriter {
  readonly id: string;
  update(patch: TakePatch): Promise<void>;
  flush(): Promise<void>;
  /**
   * Queues 16-bit PCM for the log. Queued audio is written every 500 ms, when the page is hidden
   * or unloaded, and on `close` or `remove`. A failed write, or queued audio that grows past
   * 10 seconds because storage is slow, is reported once through `begin`'s `onFailure`.
   */
  append(pcm: ArrayBuffer): void;
  /** Writes what is queued and leaves the log for startup recovery. */
  close(): Promise<void>;
  /** Writes what is queued, then deletes the log: the take was saved or the user discarded it. */
  remove(): Promise<void>;
}
