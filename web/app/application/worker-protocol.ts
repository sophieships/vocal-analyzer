import { validate } from './contracts';
import type { Contracts } from './contracts';
export const WORKER_PROTOCOL_VERSION = 1;
export type WorkerRequest = Contracts['WorkerRequest'];
export type WorkerEvent = Contracts['WorkerEvent'];
export const parseWorkerRequest = (value: unknown): WorkerRequest =>
  validate('WorkerRequest', value);
export const parseWorkerEvent = (value: unknown): WorkerEvent => validate('WorkerEvent', value);
export function isCurrentEvent(
  event: WorkerEvent,
  active: { requestId: string; jobId: string; generation: number },
): boolean {
  return (
    event.requestId === active.requestId &&
    event.jobId === active.jobId &&
    event.generation === active.generation
  );
}
