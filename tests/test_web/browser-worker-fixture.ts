import assert from 'node:assert/strict';
import { runInNewContext } from 'node:vm';
import { BrowserAnalysisRuntime } from '../../web/app/worker/scheduler';
import type { AnalysisTask, WorkerPort } from '../../web/app/worker/scheduler';

export class FakeWorker implements WorkerPort {
  onmessage: WorkerPort['onmessage'] = null;
  onerror: WorkerPort['onerror'] = null;
  onmessageerror: WorkerPort['onmessageerror'] = null;
  terminated = false;
  // Whatever the scheduler posted; each test reads the fields of the message kind it expects.
  // eslint-disable-next-line @typescript-eslint/no-explicit-any -- structured-clone boundary
  messages: any[] = [];
  postMessage(message: unknown, transfer?: Transferable[]) {
    this.messages.push(structuredClone(message, { transfer }));
  }
  terminate() {
    this.terminated = true;
  }
  event(event: Record<string, unknown>) {
    const last = this.messages.at(-1);
    assert.ok(last);
    const { request } = last;
    this.onmessage?.({
      data: {
        version: 2,
        jobId: request.jobId,
        requestId: request.requestId,
        generation: request.generation,
        ...event,
      },
    } as MessageEvent);
  }
}
export const flush = () => new Promise<void>((resolve) => setImmediate(resolve));
export const report = {
  analysis: {
    audio_info: {
      duration_seconds: 1,
      sample_rate: 16000,
      num_channels: 1,
      file_path: 'voice.wav',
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
  },
};
/** What a job passes to the worker about its input and runtime. */
export const taskProvenance: AnalysisTask['provenance'] = {
  input_sha256: 'e'.repeat(64),
  stored_sha256: null,
  rerun_of: null,
  runtime: { kind: 'browser', runtime_id: 'test-runtime', runtime_manifest_sha256: 'f'.repeat(64) },
};
export function task(jobId: string): AnalysisTask {
  return {
    jobId,
    requestId: `request-${jobId}`,
    generation: 1,
    file: new File(['source'], 'voice.wav', { type: 'audio/wav' }),
    settings: {},
    preferences: { schema_version: 2 },
    config: {
      analysis_settings: {},
      capabilities: {},
      goal_profile: 'feminine_reference',
      goal_profile_chosen: true,
      show_classification: true,
      supported_models: ['tiny'],
      supported_backends: ['auto'],
      whisper_model: 'tiny',
      whisper_backend: 'auto',
    },
    provenance: taskProvenance,
  };
}
export function setup() {
  const workers: FakeWorker[] = [];
  const runtime = new BrowserAnalysisRuntime({
    createWorker: () => {
      const worker = new FakeWorker();
      workers.push(worker);
      return worker;
    },
  });
  return { runtime, workers };
}

/** Bundle the worker with a stub for its WebAssembly binding. */
export async function bundledWorker(): Promise<string> {
  const { build } = await import('esbuild');
  const bundled = await build({
    entryPoints: ['web/app/worker/acoustic.worker.ts'],
    bundle: true,
    write: false,
    format: 'iife',
    logLevel: 'silent',
    plugins: [
      {
        name: 'runtime-test',
        setup(builder) {
          builder.onResolve({ filter: /^\.\/live-core$/ }, () => ({
            path: 'live-core',
            namespace: 'live-core',
          }));
          builder.onLoad({ filter: /.*/, namespace: 'live-core' }, () => ({
            contents:
              'export const liveCore = async () => ({ goalProfileJson() {} });\nexport const newCore = async () => ({ goalProfileJson() {}, pitchTrack() {} });\nexport function discardLiveCore() {}',
          }));
        },
      },
    ],
  });
  return bundled.outputFiles[0].text;
}

/** Runs the bundled worker with `globals` as its global scope and returns its message handler. */
export async function runBundledWorker(globals: Record<string, unknown>) {
  const scope: Record<string, unknown> & { onmessage?: (event: { data: unknown }) => void } =
    globals;
  runInNewContext(await bundledWorker(), scope);
  const { onmessage } = scope;
  assert.ok(typeof onmessage === 'function');
  return onmessage;
}
