import type { AnalysisSettings, Contracts, ErrorInfo } from './contracts';

export type JobEvent =
  | { type: 'progress'; progress: Contracts['JobProgress'] }
  | { type: 'done'; jobId: string }
  | { type: 'reconnecting'; attempt: number }
  | { type: 'error'; error: ErrorInfo };
export interface Subscription {
  close(): void;
}
export interface AudioArtifact {
  url: string;
  release(): void;
}
export type LiveEvent =
  | { type: 'started'; config: Contracts['RealtimeConfig'] }
  | { type: 'packet'; packet: Contracts['RealtimePacket'] }
  | { type: 'stopped'; jobId: string | null }
  | { type: 'discarded' }
  | { type: 'closed'; code: number }
  | { type: 'error'; error: ErrorInfo };
export interface LiveCapture extends Subscription {
  isOpen(): boolean;
  sendAudio(samples: ArrayBuffer): void;
  stop(): void;
  discard(): void;
}
export interface ApplicationOperations {
  getCatalog(): Promise<Contracts['Catalog']>;
  getConfig(): Promise<Contracts['AppConfig']>;
  updateConfig(update: Contracts['ConfigUpdate']): Promise<Contracts['AppConfig']>;
  getCapabilities(): Promise<{
    analysis: true;
    live: boolean;
    cancel: boolean;
    optional: Contracts['AppConfig']['capabilities'];
  }>;
  getProfiles(): Promise<Contracts['Profiles']>;
  getPreferences(): Promise<Contracts['Preferences']>;
  patchPreferences(patch: Contracts['PreferencesPatch']): Promise<Contracts['Preferences']>;
  listSessions(cursor?: string): Promise<Contracts['SessionList']>;
  getSession(id: string): Promise<Contracts['Session']>;
  deleteSession(id: string): Promise<void>;
  sessionAudio(id: string): Promise<AudioArtifact>;
  jobAudio(id: string): Promise<AudioArtifact>;
  exportSession(id: string): Promise<Blob>;
  startAnalysis(file: File, settings: AnalysisSettings): Promise<Contracts['JobAccepted']>;
  rerunSession(id: string, settings: AnalysisSettings): Promise<Contracts['JobAccepted']>;
  submitHeldJob(id: string): Promise<Contracts['JobAccepted']>;
  getJob(id: string): Promise<Contracts['Job']>;
  watchJob(
    id: string,
    onEvent: (event: JobEvent) => void,
    options?: { maxReconnects?: number },
  ): Subscription;
  cancelJob(id: string): Promise<void>;
  startLive(
    config: Contracts['RealtimeStart'],
    onEvent: (event: LiveEvent) => void,
    finalize?: { mode: 'hold'; label?: string },
    settings?: AnalysisSettings,
  ): LiveCapture;
}
