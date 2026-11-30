import { createBrowserLiveRuntime } from '../../web/app/worker/live-capture';
import type { BrowserLiveOptions } from '../../web/app/worker/live-capture';
import { LIVE_PROTOCOL, parseLiveRequest } from '../../web/app/worker/live-protocol';
import type { LiveRequest } from '../../web/app/worker/live-protocol';
import type { WorkerPort } from '../../web/app/worker/scheduler';
import type { LiveEvent } from '../../web/app/application/operations';
import { openTakeLog } from '../../web/app/storage/takes';
import { validate, type Contracts } from '../../web/app/application/contracts';

export const flush = () => new Promise<void>((resolve) => setImmediate(resolve));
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
  reply(event: object) {
    this.onmessage?.({
      data: { kind: 'live', version: LIVE_PROTOCOL, id: this.messages[0].id, ...event },
    } as MessageEvent);
  }
}
export const config: Contracts['RealtimeConfig'] = {
  schema_version: 'realtime-config-v1',
  sample_rate_hz: 16000,
  channel_count: 1,
};

export async function recording(
  options: {
    sampleRate?: number;
    save?: () => Promise<{ job_id: string }>;
    takes?: BrowserLiveOptions['takes'];
  } = {}
) {
  const worker = new FakeWorker();
  const events: LiveEvent[] = [];
  const saves: { file: File; mode: string; label?: string }[] = [];
  const liveConfig = { ...config, sample_rate_hz: options.sampleRate ?? 16000 };
  const runtime = createBrowserLiveRuntime({
    manifestUrl: '/manifest.json',
    runtime: { reserveLive: async () => ({ worker, release() {} }) },
    finalize: async (file, _settings, mode, label) => {
      saves.push({ file, mode, label });
      return (options.save ?? (async () => ({ job_id: 'held' })))();
    },
    takes: options.takes,
  });
  const capture = runtime.startLive(liveConfig, (event) => events.push(event), {
    mode: 'hold',
    label: 'Practice',
  });
  await flush();
  worker.reply({ type: 'started', config: liveConfig });
  return { worker, events, saves, capture };
}

export const twoSeconds = (capture: { sendAudio(samples: ArrayBuffer): void }) => {
  for (let i = 0; i < 20; i++) capture.sendAudio(new Float32Array(1600).fill(0.25).buffer);
};

export const settle = async (done: () => Promise<boolean>) => {
  for (let i = 0; i < 500; i++) {
    if (await done()) return;
    await flush();
  }
  throw new Error('The take log did not settle.');
};
/** Waits until the logs in the database hold `samples` samples (ascending), read without locks as another tab would. */
export const logged = (factory: IDBFactory, samples: number[]) =>
  settle(async () => {
    const observer = await openTakeLog({ indexedDB: factory, locks: null });
    const takes = await observer.list();
    observer.close();
    return (
      JSON.stringify(takes.map((take) => take.record?.sampleCount).sort((a, b) => a! - b!)) ===
      JSON.stringify(samples)
    );
  });

export function wavReport(file: ArrayBuffer) {
  const view = new DataView(file);
  const sampleRate = view.getUint32(24, true);
  const duration = view.getUint32(40, true) / 2 / sampleRate;
  return validate('AnalysisReport', {
    analysis: {
      audio_info: {
        duration_seconds: duration,
        sample_rate: sampleRate,
        num_channels: 1,
        file_path: 'take.wav',
      },
      pitch: {
        mean: 200,
        median: 200,
        min: 180,
        max: 220,
        std_dev: 10,
        range: 40,
        percentage_voiced: 1,
      },
      formants: {},
      harmonicity: { mean_hnr_db: null },
      spectral_tilt: null,
    },
    timeline: {
      duration,
      pitch_contour: [[0, null]],
      formant_tracks: [],
      intensity_contour: [],
      waveform_samples: [],
      waveform_sample_rate: 4000,
    },
    metrics: [],
  });
}
