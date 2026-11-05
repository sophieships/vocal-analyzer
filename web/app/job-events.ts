import { application } from './application/bootstrap';
import { applicationMode } from './application/mode';
import type { Contracts, ErrorInfo } from './application/contracts';
export interface JobWatchError {transient?: boolean; exhausted?: boolean; message?: string; payload?: ErrorInfo}
export interface JobHandlers {
  onProgress?: (progress: Contracts['JobProgress']) => void;
  onDone?: () => void;
  onError?: (error: JobWatchError) => void;
  maxReconnects?: number;
}
export function watchJob(jobId: string, handlers: JobHandlers = {}) {
  if (applicationMode === 'http' && typeof EventSource === 'undefined') return null;
  return application.watchJob(jobId, event => {
    if (event.type === 'progress') handlers.onProgress?.(event.progress);
    else if (event.type === 'done') handlers.onDone?.();
    else if (event.type === 'reconnecting') handlers.onError?.({transient: true});
    else if (event.error.code === 'CONNECTION_LOST') handlers.onError?.({exhausted: true});
    else handlers.onError?.({message: event.error.message, payload: event.error});
  }, {maxReconnects: handlers.maxReconnects});
}
export const jobEvents = {watchJob};
