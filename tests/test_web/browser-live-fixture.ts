import assert from 'node:assert/strict';
import { createBrowserLiveRuntime } from '../../web/app/worker/live-capture';
import type { BrowserLiveOptions } from '../../web/app/worker/live-capture';
import { LIVE_PROTOCOL, parseLiveRequest } from '../../web/app/worker/live-protocol';
import type { LiveRequest } from '../../web/app/worker/live-protocol';
import type { WorkerPort } from '../../web/app/worker/scheduler';
import type { LiveEvent } from '../../web/app/application/operations';

export const flush = () => new Promise<void>(resolve => setImmediate(resolve));
export class FakeWorker implements WorkerPort {
  onmessage: WorkerPort['onmessage'] = null;
  onerror: WorkerPort['onerror'] = null;
  onmessageerror: WorkerPort['onmessageerror'] = null;
  messages: LiveRequest[] = [];
  /** Answers `close` with `closed` unless set to false. */
  closes = true;
  postMessage(message: unknown, transfer?: Transferable[]) {
    const request = parseLiveRequest(structuredClone(message, { transfer }));
    this.messages.push(request);
    if (request.type === 'close' && this.closes) this.reply({ type: 'closed' });
  }
  terminate() {}
  reply(event: object) { this.onmessage?.({ data: { kind: 'live', version: LIVE_PROTOCOL, id: this.messages[0].id, ...event } } as MessageEvent); }
}
export const config = { schema_version: 'realtime-config-v1', sample_rate_hz: 16000, channel_count: 1 };

export async function recording(options: { sampleRate?: number; save?: () => Promise<{ job_id: string }>; takes?: BrowserLiveOptions['takes'] } = {}) {
  const worker = new FakeWorker(); const events: LiveEvent[] = [];
  const saves: { file: File; mode: string; label?: string }[] = [];
  const liveConfig = { ...config, sample_rate_hz: options.sampleRate ?? 16000 };
  const runtime = createBrowserLiveRuntime({ manifestUrl: '/manifest.json',
    runtime: { reserveLive: async () => ({ worker, release() {} }) },
    finalize: async (file, _settings, mode, label) => { saves.push({ file, mode, label }); return (options.save ?? (async () => ({ job_id: 'held' })))(); },
    takes: options.takes,
  });
  const capture = runtime.startLive(liveConfig, event => events.push(event), { mode: 'hold', label: 'Practice' });
  await flush(); worker.reply({ type: 'started', config: liveConfig });
  return { worker, events, saves, capture };
}
