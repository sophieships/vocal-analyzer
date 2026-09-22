import { ApplicationError, validate } from '../application/contracts';
import { LIVE_PROTOCOL, parseLiveRequest } from './live-protocol';
import type { LiveResponse } from './live-protocol';
import { getRuntime } from './runtime';
import type { Pyodide } from './runtime';

let session: { id: string; py: Pyodide } | undefined;
let busy = false;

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
      const config = await py.runPythonAsync(`
import json
from vocal_analyzer.realtime.browser import BrowserRealtimeSession
_live_session = BrowserRealtimeSession(json.loads(_live_config_json))
json.dumps(_live_session.config.to_dict(), allow_nan=False)
`);
      py.globals.delete('_live_config_json');
      if (typeof config !== 'string') throw new ApplicationError('ENGINE_ERROR', 'Invalid live configuration.');
      session = { id, py };
      send({ ...identity, type: 'started', config: validate('RealtimeConfig', JSON.parse(config)) });
    } else {
      if (!session || session.id !== id) throw new ApplicationError('CANCELLED', 'Live session is no longer current.');
      const py = session.py;
      if (request.type === 'close') {
        await py.runPythonAsync('del _live_session');
        session = undefined;
        send({ ...identity, type: 'closed' });
      } else {
        py.globals.set('_live_pcm', new Uint8Array(request.samples));
        py.globals.set('_live_meta_json', JSON.stringify({ timestamp_s: request.timestamp,
          queue_depth: request.queueDepth, dropped_packets: request.droppedPackets, dropped_samples: request.droppedSamples }));
        try {
          const encoded = await py.runPythonAsync(`
json.dumps(_live_session.accept_pcm(bytes(_live_pcm.to_py()), **json.loads(_live_meta_json)), allow_nan=False)
`);
          if (typeof encoded !== 'string') throw new ApplicationError('ENGINE_ERROR', 'Invalid live packet response.');
          const packets: unknown = JSON.parse(encoded);
          if (!Array.isArray(packets)) throw new ApplicationError('CONTRACT_INVALID', 'Invalid live packets.');
          send({ ...identity, type: 'packets', sequence: request.sequence, packets: packets.map(packet => validate('RealtimePacket', packet)) });
        } finally {
          py.globals.delete('_live_pcm');
          py.globals.delete('_live_meta_json');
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
