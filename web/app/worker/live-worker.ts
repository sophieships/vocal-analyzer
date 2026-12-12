import { ApplicationError, validate } from '../application/contracts';
import type { LiveSession } from '../../vocal-core/vocal-core';
import { discardLiveCore, liveCore } from './live-core';
import { LIVE_PROTOCOL, parseLiveRequest } from './live-protocol';
import type { LiveResponse } from './live-protocol';

/** Preview may skip packets. Save uses the complete PCM retained by live-capture. */
let session: { id: string; live: LiveSession } | undefined;
let busy = false;

function endSession(): void {
  const ending = session;
  session = undefined;
  ending?.live.free();
}

/** The scheduler grants this handler exclusive acoustic-worker ownership. */
export async function handleLiveRequest(
  data: unknown,
  send: (message: LiveResponse) => void
): Promise<void> {
  let id =
    typeof data === 'object' && data && 'id' in data && typeof data.id === 'string'
      ? data.id
      : 'invalid';
  let acquired = false;
  try {
    const request = parseLiveRequest(data);
    id = request.id;
    if (busy)
      throw new ApplicationError('JOB_CONFLICT', 'Live worker received overlapping requests.');
    busy = true;
    acquired = true;
    const identity = { kind: 'live' as const, version: LIVE_PROTOCOL, id } as const;
    if (request.type === 'start') {
      if (session) throw new ApplicationError('JOB_CONFLICT', 'Live analysis is already active.');
      // The core's message for a configuration it rejects is the reference's ValueError message.
      session = { id, live: (await liveCore()).createLiveSession(JSON.stringify(request.config)) };
      try {
        send({
          ...identity,
          type: 'started',
          config: validate('RealtimeConfig', JSON.parse(session.live.config)),
        });
      } catch (error) {
        endSession();
        throw error;
      }
    } else {
      if (!session || session.id !== id)
        throw new ApplicationError('CANCELLED', 'Live session is no longer current.');
      if (request.type === 'close') {
        endSession();
        send({ ...identity, type: 'closed' });
      } else {
        try {
          const meta = JSON.stringify({
            timestamp_s: request.timestamp,
            queue_depth: request.queueDepth,
            dropped_packets: request.droppedPackets,
            dropped_samples: request.droppedSamples,
          });
          const packets: unknown = JSON.parse(
            session.live.acceptPcmJson(new Uint8Array(request.samples), meta)
          );
          if (!Array.isArray(packets))
            throw new ApplicationError('CONTRACT_INVALID', 'Invalid live packets.');
          send({
            ...identity,
            type: 'packets',
            sequence: request.sequence,
            packets: packets.map((packet) => validate('RealtimePacket', packet)),
          });
        } catch (error) {
          // The capture abandons a preview after any error; free the session with it.
          endSession();
          throw error;
        }
      }
    }
  } catch (error) {
    // A trap (a Rust panic) leaves the module's memory in an unknown state, so the next
    // start instantiates the module again.
    if (typeof WebAssembly === 'object' && error instanceof WebAssembly.RuntimeError) {
      session = undefined;
      discardLiveCore();
    }
    send({
      kind: 'live',
      version: LIVE_PROTOCOL,
      id,
      type: 'error',
      error: {
        code: error instanceof ApplicationError ? error.code : 'ENGINE_ERROR',
        message: error instanceof Error ? error.message : String(error),
      },
    });
  } finally {
    if (acquired) busy = false;
  }
}
