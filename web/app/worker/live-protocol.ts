import { ApplicationError, validate } from '../application/contracts';
import type { Contracts, ErrorInfo } from '../application/contracts';

export const LIVE_PROTOCOL = 'vocal-live-v1';
export type LiveRequest =
  | {
      kind: 'live';
      version: typeof LIVE_PROTOCOL;
      id: string;
      type: 'start';
      manifestUrl: string;
      expectedApplicationSha256?: string;
      config: Contracts['RealtimeConfig'];
    }
  | {
      kind: 'live';
      version: typeof LIVE_PROTOCOL;
      id: string;
      type: 'feed';
      sequence: number;
      samples: ArrayBuffer;
      timestamp: number;
      queueDepth: number;
      droppedPackets: number;
      droppedSamples: number;
    }
  | { kind: 'live'; version: typeof LIVE_PROTOCOL; id: string; type: 'close' };
export type LiveResponse =
  | {
      kind: 'live';
      version: typeof LIVE_PROTOCOL;
      id: string;
      type: 'started';
      config: Contracts['RealtimeConfig'];
    }
  | {
      kind: 'live';
      version: typeof LIVE_PROTOCOL;
      id: string;
      type: 'packets';
      sequence: number;
      packets: Contracts['RealtimePacket'][];
    }
  | { kind: 'live'; version: typeof LIVE_PROTOCOL; id: string; type: 'error'; error: ErrorInfo }
  | { kind: 'live'; version: typeof LIVE_PROTOCOL; id: string; type: 'closed' };

const invalid = () => new ApplicationError('CONTRACT_INVALID', 'Invalid live worker message.');
function envelope(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object') throw invalid();
  const data = value as Record<string, unknown>;
  if (
    data.kind !== 'live' ||
    data.version !== LIVE_PROTOCOL ||
    typeof data.id !== 'string' ||
    !data.id
  )
    throw invalid();
  return data;
}
export function parseLiveRequest(value: unknown): LiveRequest {
  const data = envelope(value);
  if (data.type === 'start') {
    if (
      typeof data.manifestUrl !== 'string' ||
      !data.manifestUrl ||
      (data.expectedApplicationSha256 !== undefined &&
        typeof data.expectedApplicationSha256 !== 'string')
    )
      throw invalid();
    validate('RealtimeConfig', data.config);
  } else if (data.type === 'feed') {
    if (
      !(data.samples instanceof ArrayBuffer) ||
      !data.samples.byteLength ||
      data.samples.byteLength % 4 ||
      typeof data.timestamp !== 'number' ||
      !Number.isFinite(data.timestamp) ||
      data.timestamp < 0
    )
      throw invalid();
    for (const key of ['sequence', 'queueDepth', 'droppedPackets', 'droppedSamples'])
      if (typeof data[key] !== 'number' || !Number.isSafeInteger(data[key]) || data[key] < 0)
        throw invalid();
  } else if (data.type !== 'close') throw invalid();
  return data as LiveRequest;
}
export function parseLiveResponse(value: unknown): LiveResponse {
  const data = envelope(value);
  if (data.type === 'started') validate('RealtimeConfig', data.config);
  else if (data.type === 'packets') {
    if (!Number.isSafeInteger(data.sequence) || !Array.isArray(data.packets)) throw invalid();
    data.packets.forEach((packet) => validate('RealtimePacket', packet));
  } else if (data.type === 'error') validate('OperationError', data.error);
  else if (data.type !== 'closed') throw invalid();
  return data as LiveResponse;
}
