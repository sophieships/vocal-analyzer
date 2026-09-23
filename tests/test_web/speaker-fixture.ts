import { normalizeSpeakerEmbedding, SPEAKER_IDENTITY, SPEAKER_MODEL_FILE, SPEAKER_PACKAGE_ID, SPEAKER_RUNTIME_HASHES } from '../../web/app/inference/speaker-identity';

export const embedding = normalizeSpeakerEmbedding(Array.from({ length: 256 }, (_, index) => index + 1));
/** A speaker package manifest that passes BrowserSpeakerInference's pinned-identity check. */
export const manifest = {
  package_id: 'wespeaker_voxceleb_resnet34', version: SPEAKER_PACKAGE_ID.split('@')[1],
  versions: { preprocessing: SPEAKER_IDENTITY.preprocessing_id, 'onnxruntime-web': '1.24.3' },
  assets: [{ path: SPEAKER_MODEL_FILE, sha256: SPEAKER_IDENTITY.artifact_sha256 },
    ...Object.entries(SPEAKER_RUNTIME_HASHES).map(([path, sha256]) => ({ path, sha256 }))],
};
export class FakeWorker {
  onmessage: ((event: MessageEvent<unknown>) => void) | null = null;
  onerror = null;
  onmessageerror = null;
  terminated = false;
  constructor(readonly act: (worker: FakeWorker, message: any) => void) {}
  postMessage(message: unknown) { this.act(this, message); }
  terminate() { this.terminated = true; }
  reply(data: unknown) { this.onmessage?.({ data } as MessageEvent<unknown>); }
}
/** Speaker capability checks require a Worker constructor, which Node lacks. */
export async function withWorkerGlobal(run: () => Promise<void>) {
  const original = Object.getOwnPropertyDescriptor(globalThis, 'Worker');
  Object.defineProperty(globalThis, 'Worker', { configurable: true, value: FakeWorker });
  try { await run(); }
  finally {
    if (original) Object.defineProperty(globalThis, 'Worker', original);
    else Reflect.deleteProperty(globalThis, 'Worker');
  }
}
