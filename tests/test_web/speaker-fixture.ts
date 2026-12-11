import { report } from './browser-application-fixture';
import type { BrowserContext } from '../../web/app/application/browser';
import { BrowserSpeakerInference } from '../../web/app/inference/speaker';
import { speakerAnalysisHooks } from '../../web/app/inference/speaker-analysis';
import { BrowserSpeakerHistory } from '../../web/app/inference/speaker-history';
import { BrowserAnalysisRuntime } from '../../web/app/worker/scheduler';
import type { ModelManifest } from '../../web/app/packages/manifest';
import {
  normalizeSpeakerEmbedding,
  SPEAKER_IDENTITY,
  SPEAKER_MODEL_FILE,
  SPEAKER_PACKAGE_ID,
  SPEAKER_RUNTIME_HASHES,
  SPEAKER_RUNTIME_VERSION,
} from '../../web/app/inference/speaker-identity';

export const embedding = normalizeSpeakerEmbedding(
  Array.from({ length: 256 }, (_, index) => index + 1)
);
/** A speaker package manifest that passes BrowserSpeakerInference's pinned-identity check. */
export const manifest = {
  schema_version: 1,
  kind: 'model',
  package_id: 'wespeaker_voxceleb_resnet34',
  version: SPEAKER_PACKAGE_ID.split('@')[1],
  versions: {
    preprocessing: SPEAKER_IDENTITY.preprocessing_id,
    'onnxruntime-web': SPEAKER_RUNTIME_VERSION,
  },
  required_capabilities: [],
  assets: [
    { path: SPEAKER_MODEL_FILE, sha256: SPEAKER_IDENTITY.artifact_sha256, size_bytes: 1 },
    ...Object.entries(SPEAKER_RUNTIME_HASHES).map(([path, sha256]) => ({
      path,
      sha256,
      size_bytes: 1,
    })),
  ],
} satisfies ModelManifest;
export class FakeWorker {
  onmessage: ((event: MessageEvent<unknown>) => void) | null = null;
  onerror = null;
  onmessageerror = null;
  terminated = false;
  constructor(readonly act: (worker: FakeWorker, message: unknown) => void) {}
  postMessage(message: unknown) {
    this.act(this, message);
  }
  terminate() {
    this.terminated = true;
  }
  reply(data: unknown) {
    this.onmessage?.({ data } as MessageEvent<unknown>);
  }
}
/** Speaker capability checks require a Worker constructor, which Node lacks. */
export async function withWorkerGlobal(run: () => Promise<void>) {
  const original = Object.getOwnPropertyDescriptor(globalThis, 'Worker');
  Object.defineProperty(globalThis, 'Worker', { configurable: true, value: FakeWorker });
  try {
    await run();
  } finally {
    if (original) Object.defineProperty(globalThis, 'Worker', original);
    else Reflect.deleteProperty(globalThis, 'Worker');
  }
}
/** Speaker hooks over the real scheduler's live reservations; `hold` keeps each speaker model inference running until released. */
export function withSpeaker(
  context: BrowserContext,
  hold = false,
  saveFails: { error: Error | null } = { error: null }
) {
  const acoustic = new BrowserAnalysisRuntime({
    manifestUrl: 'https://test.invalid/runtime/manifest.json',
    createWorker: () =>
      new FakeWorker((worker) =>
        setImmediate(() =>
          worker.reply({ kind: 'speaker-features', frames: 1, features: new Float32Array(80) })
        )
      ),
  });
  const held: Array<() => void> = [];
  let reservations = 0;
  const speaker = new BrowserSpeakerInference({
    manifestUrl: 'https://test.invalid/runtime/manifest.json',
    runtime: {
      reserveLive: (signal) => {
        reservations += 1;
        return acoustic.reserveLive(signal);
      },
    },
    packages: {
      async status() {
        return { manifest };
      },
      async acquire() {
        return {
          manifest,
          readAsset: async () => new Uint8Array([1]),
          release() {},
        };
      },
      async remove() {},
    },
    createWorker: () =>
      new FakeWorker((worker) => {
        const reply = () => worker.reply({ type: 'complete', embedding });
        if (hold) held.push(reply);
        else setImmediate(reply);
      }),
  });
  const analyzed: string[] = [];
  context.runtime.analyze = async (task) => {
    if (task.speakerEmbedding) analyzed.push(task.jobId);
    return report;
  };
  const history = new BrowserSpeakerHistory(context.store, speaker);
  const saveSession = history.saveSession.bind(history);
  history.saveSession = async (session) => {
    if (saveFails.error) throw saveFails.error;
    return saveSession(session);
  };
  Object.assign(context, speakerAnalysisHooks(speaker, history));
  return {
    analyzed,
    held,
    speaker,
    history,
    reservations: () => reservations,
    dispose: () => acoustic.dispose(),
  };
}
