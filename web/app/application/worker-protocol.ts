import { isBlob } from './analysis-report-payload';
import { ApplicationError, validate } from './contracts';
import type { Contracts } from './contracts';
export const WORKER_PROTOCOL_VERSION = 2;
export type WorkerRequest = Contracts['WorkerRequest'];
type JsonEvent = Contracts['WorkerEvent'];
export type WorkerEvent =
  | Exclude<JsonEvent, { type: 'result' }>
  | (Extract<JsonEvent, { type: 'result' }> & { reportBlob?: Blob });
export const parseWorkerRequest = (value: unknown): WorkerRequest =>
  validate('WorkerRequest', value);
// Binary attachments travel beside the versioned JSON envelope, as audio does on requests.
export function parseWorkerEvent(value: unknown): WorkerEvent {
  const attached = value !== null && typeof value === 'object' && 'reportBlob' in value;
  const { reportBlob, ...message } = attached ? value : { reportBlob: undefined };
  const event = validate('WorkerEvent', attached ? message : value);
  const artifact =
    event.type === 'result' &&
    event.artifacts.find((item) => item.kind === 'report' && item.id === event.jobId);
  if (!attached && !artifact) return event;
  if (
    event.type !== 'result' ||
    !artifact ||
    !isBlob(reportBlob) ||
    reportBlob.type !== 'application/json' ||
    artifact.mediaType !== reportBlob.type ||
    !reportBlob.size ||
    artifact.byteLength !== reportBlob.size
  )
    throw new ApplicationError('CONTRACT_INVALID', 'Invalid report attachment.');
  return { ...event, reportBlob };
}
export function isCurrentEvent(
  event: WorkerEvent,
  active: { requestId: string; jobId: string; generation: number }
): boolean {
  return (
    event.requestId === active.requestId &&
    event.jobId === active.jobId &&
    event.generation === active.generation
  );
}
