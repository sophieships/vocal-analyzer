import { ApplicationError, validate } from '../application/contracts';
import { LIVE_PROTOCOL, parseLiveRequest } from './live-protocol';
import type { LiveResponse } from './live-protocol';
import { getRuntime } from './runtime';
import type { Pyodide, PyProxy } from './runtime';

/** `accept` is the session's bound `accept_pcm_json`; it holds the Python session until destroyed. */
let session: { id: string; py: Pyodide; accept: PyProxy } | undefined;
let busy = false;

function endSession(): void {
  session?.accept.destroy();
  session = undefined;
}

/** The scheduler grants this handler exclusive acoustic-worker ownership. */
export async function handleLiveRequest(data: unknown, send: (message: LiveResponse) => void): Promise<void> {
  let id = typeof data === 'object' && data && 'id' in data && typeof data.id === 'string' ? data.id : 'invalid';
  let acquired = false;
  try {
    const request = parseLiveRequest(data);
    id = request.id;
    if (busy) throw new ApplicationError('JOB_CONFLICT', 'Live worker received overlapping requests.');
    busy = true; acquired = true;
    const identity = { kind: 'live' as const, version: LIVE_PROTOCOL, id } as const;
    if (request.type === 'start') {
      if (session) throw new ApplicationError('JOB_CONFLICT', 'Live analysis is already active.');
      const py = await getRuntime(request.manifestUrl, request.expectedApplicationSha256);
      py.globals.set('_live_config_json', JSON.stringify(request.config));
      let created: unknown;
      try {
        created = await py.runPythonAsync(`
import json
from vocal_analyzer.realtime.browser import BrowserRealtimeSession
(lambda session: (json.dumps(session.config.to_dict(), allow_nan=False), session.accept_pcm_json))(
    BrowserRealtimeSession(json.loads(_live_config_json)))
`);
      } finally {
        py.globals.delete('_live_config_json');
      }
      const result = created as PyProxy;
      session = { id, py, accept: result.get(1) as PyProxy };
      const config = result.get(0);
      result.destroy();
      try {
        if (typeof config !== 'string') throw new ApplicationError('ENGINE_ERROR', 'Invalid live configuration.');
        send({ ...identity, type: 'started', config: validate('RealtimeConfig', JSON.parse(config)) });
      } catch (error) {
        endSession();
        throw error;
      }
    } else {
      if (!session || session.id !== id) throw new ApplicationError('CANCELLED', 'Live session is no longer current.');
      if (request.type === 'close') {
        endSession();
        send({ ...identity, type: 'closed' });
      } else {
        try {
          const meta = JSON.stringify({ timestamp_s: request.timestamp, queue_depth: request.queueDepth,
            dropped_packets: request.droppedPackets, dropped_samples: request.droppedSamples });
          const pcm = session.py.toPy(new Uint8Array(request.samples));
          let encoded: unknown;
          try { encoded = session.accept(pcm, meta); } finally { pcm.destroy(); }
          if (typeof encoded !== 'string') throw new ApplicationError('ENGINE_ERROR', 'Invalid live packet response.');
          const packets: unknown = JSON.parse(encoded);
          if (!Array.isArray(packets)) throw new ApplicationError('CONTRACT_INVALID', 'Invalid live packets.');
          send({ ...identity, type: 'packets', sequence: request.sequence, packets: packets.map(packet => validate('RealtimePacket', packet)) });
        } catch (error) {
          // The capture abandons a preview after any error; release the Python session with it.
          endSession();
          throw error;
        }
      }
    }
  } catch (error) {
    send({ kind: 'live', version: LIVE_PROTOCOL, id, type: 'error', error: {
      code: error instanceof ApplicationError ? error.code : 'ENGINE_ERROR',
      message: error instanceof Error ? error.message : String(error),
    } });
  } finally { if (acquired) busy = false; }
}
