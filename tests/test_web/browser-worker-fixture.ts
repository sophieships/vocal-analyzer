import assert from 'node:assert/strict';
import { runInNewContext } from 'node:vm';
import type { WorkerEvent, WorkerRequest } from '../../web/app/application/worker-protocol';
import { BrowserAnalysisRuntime } from '../../web/app/worker/scheduler';
import type { AnalysisTask, WorkerPort } from '../../web/app/worker/scheduler';

export class FakeWorker implements WorkerPort {
  onmessage: WorkerPort['onmessage'] = null;
  onerror: WorkerPort['onerror'] = null;
  onmessageerror: WorkerPort['onmessageerror'] = null;
  terminated = false;
  messages: { request: WorkerRequest; bytes?: ArrayBuffer }[] = [];
  postMessage(message: unknown, transfer?: Transferable[]) {
    this.messages.push(structuredClone(message, { transfer }) as (typeof this.messages)[number]);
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
        version: 1,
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
    manifestUrl: 'https://example.test/runtime/manifest.json',
    createWorker: () => {
      const worker = new FakeWorker();
      workers.push(worker);
      return worker;
    },
  });
  return { runtime, workers };
}

/**
 * acoustic.worker.ts bundled with a runtime module that hands it `globalThis.testPython`. The
 * live core's module URL is left empty: these tests send no live request.
 */
export async function runBundledWorker(
  globals: { postMessage(event: WorkerEvent): void } & Record<string, unknown>
) {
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
          builder.onResolve({ filter: /^\.\/runtime$/ }, () => ({
            path: 'runtime',
            namespace: 'test',
          }));
          builder.onResolve({ filter: /\.wasm\?url$/ }, () => ({
            path: 'module-url',
            namespace: 'module-url',
          }));
          builder.onLoad({ filter: /.*/, namespace: 'module-url' }, () => ({
            contents: 'export default "";',
          }));
          builder.onLoad({ filter: /.*/, namespace: 'test' }, () => ({
            contents:
              'export const getRuntime = async () => globalThis.testPython;\nexport const loadedApplicationSha256 = () => "a".repeat(64);',
          }));
        },
      },
    ],
  });
  const scope: typeof globals & { onmessage?: (event: { data: unknown }) => void } = {
    ...globals,
  };
  runInNewContext(bundled.outputFiles[0].text, scope);
  const { onmessage } = scope;
  assert.ok(typeof onmessage === 'function');
  return (data: unknown) => onmessage({ data });
}
