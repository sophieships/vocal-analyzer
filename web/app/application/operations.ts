import type { AnalysisSettings, Contracts, ErrorInfo } from './contracts';

export type JobEvent =
  | { type: 'progress'; progress: Contracts['JobProgress'] }
  | { type: 'done'; jobId: string }
  | { type: 'reconnecting'; attempt: number }
  | { type: 'error'; error: ErrorInfo };
interface Subscription {
  close(): void;
}
export interface AudioArtifact {
  url: string;
  release(): void;
}
export function audioArtifact(blob: Blob): AudioArtifact {
  const url = URL.createObjectURL(blob);
  let released = false;
  return {
    url,
    release() {
      if (!released) {
        released = true;
        URL.revokeObjectURL(url);
      }
    },
  };
}
export type LiveEvent =
  | { type: 'started'; config: Contracts['RealtimeConfig'] }
  | { type: 'packet'; packet: Contracts['RealtimePacket'] }
  | { type: 'stopped'; jobId: string | null }
  | { type: 'discarded' }
  | { type: 'closed'; code: number }
  // Capture ended early; the audio recorded so far is being saved and a
  // `stopped` or `error` event follows.
  | { type: 'interrupted'; error: ErrorInfo }
  // `recording` is the captured take when saving it failed, so the caller
  // can offer it for download.
  | { type: 'error'; error: ErrorInfo; recording?: File };
export interface LiveCapture extends Subscription {
  isOpen(): boolean;
  sendAudio(samples: ArrayBuffer): void;
  stop(): void;
  discard(): void;
}
export type TranscriptSource = 'whisper' | 'edited';
/** One word as the person typed it, with the span in seconds of the row they typed it into. */
export interface TypedWord {
  text: string;
  start?: number;
  end?: number;
}

export interface ApplicationOperations {
  getTargets(): Promise<Contracts['Targets']>;
  /**
   * The browser build builds a library from saved recordings with the analysis runtime; when that
   * needs the runtime, `runtimeUsable` says whether it may be used, and false rejects with `CANCELLED`.
   */
  getExercises(runtimeUsable: () => Promise<boolean>): Promise<Contracts['ExerciseLibrary']>;
  listPracticeRecords(): Promise<Contracts['PracticeRecordList']>;
  createPracticeRecord(
    record: Contracts['PracticeRecordCreate']
  ): Promise<Contracts['PracticeRecord']>;
  deletePracticeRecord(id: string): Promise<void>;
  listReferences(): Promise<Contracts['ReferenceList']>;
  createReference(name: string, file: File): Promise<Contracts['Reference']>;
  deleteReference(name: string): Promise<void>;
  similarityTrajectory(reference?: string): Promise<Contracts['SimilarityTrajectory']>;
  authStatus(): Promise<Contracts['AuthStatus']>;
  checkAuth(): Promise<Contracts['AuthCheck']>;
  getDocsLinks(): Promise<Contracts['DocsLinks']>;
  getEvidenceStatus(): Promise<Contracts['EvidenceCatalog']>;
  getBenchmarkHistory(suite?: string): Promise<Contracts['BenchmarkPayload']>;
  getBenchmarkRun(id: string): Promise<Contracts['BenchmarkPayload']>;
  getBenchmarkResults(id: string): Promise<Contracts['BenchmarkPayload']>;
  getBenchmarkPerformance(): Promise<Contracts['BenchmarkPayload']>;
  getBenchmarkTolerances(): Promise<Contracts['BenchmarkPayload']>;
  compareBenchmarks(
    metric: string,
    runIds: string[],
    entryId?: string
  ): Promise<Contracts['BenchmarkPayload']>;
  getConfig(): Promise<Contracts['AppConfig']>;
  updateConfig(update: Contracts['ConfigUpdate']): Promise<Contracts['AppConfig']>;
  getCapabilities(): Promise<{
    environment: 'http' | 'browser';
    analysis: true;
    live: boolean;
    cancel: boolean;
    /** The longest recording analyzed, in decoded seconds; null when there is no limit. */
    analysisMaxSeconds: number | null;
    /** The longest live take, in seconds of captured audio; null when there is no limit. */
    liveMaxSeconds: number | null;
    optional: Contracts['AppConfig']['capabilities'];
  }>;
  getProfiles(): Promise<Contracts['Profiles']>;
  getPreferences(): Promise<Contracts['Preferences']>;
  patchPreferences(patch: Contracts['PreferencesPatch']): Promise<Contracts['Preferences']>;
  listSessions(cursor?: string): Promise<Contracts['SessionList']>;
  getSession(id: string): Promise<Contracts['Session']>;
  deleteSession(id: string): Promise<void>;
  sessionAudio(id: string, signal?: AbortSignal): Promise<AudioArtifact>;
  jobAudio(id: string): Promise<AudioArtifact>;
  finalizeRecording(
    file: File,
    settings: AnalysisSettings,
    mode: 'hold' | 'analyze',
    label?: string,
    recordId?: string
  ): Promise<Contracts['JobAccepted']>;
  /** `original` is the file the person chose when `file` is cut from it; the browser records its SHA-256 as the analysis input. */
  startAnalysis(
    file: File,
    settings: AnalysisSettings,
    original?: File
  ): Promise<Contracts['JobAccepted']>;
  /** `transcriptSource` "edited" analyzes with the session's edited transcript instead of Whisper's words. */
  rerunSession(
    id: string,
    settings: AnalysisSettings,
    transcriptSource?: TranscriptSource
  ): Promise<Contracts['JobAccepted']>;
  /**
   * Replaces a session's edited transcript with `words`, in order, and returns what was stored. The
   * browser build times the words with the analysis runtime; `runtimeUsable` says whether it may be
   * used, and false rejects with `CANCELLED` and stores nothing.
   */
  putSessionTranscript(
    id: string,
    words: TypedWord[],
    runtimeUsable: () => Promise<boolean>
  ): Promise<Contracts['EditedTranscript']>;
  submitHeldJob(id: string): Promise<Contracts['JobAccepted']>;
  /** Queued and running analyses, including jobs started by another page. */
  listActiveJobs(): Promise<Contracts['ActiveJobList']>;
  getJob(id: string): Promise<Contracts['Job']>;
  hasAnalysis(id: string): Promise<boolean>;
  watchJob(
    id: string,
    onEvent: (event: JobEvent) => void,
    options?: { maxReconnects?: number }
  ): Subscription;
  cancelJob(id: string): Promise<void>;
  startLive(
    config: Contracts['RealtimeStart'],
    onEvent: (event: LiveEvent) => void,
    finalize?: { mode: 'hold'; label?: string; record_id?: string },
    settings?: AnalysisSettings
  ): LiveCapture;
}
