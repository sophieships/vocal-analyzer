import * as ort from 'onnxruntime-web/wasm';
import { normalizeSpeakerEmbedding } from './speaker-identity';

interface SpeakerRequest {
  model: Uint8Array;
  wasm: Uint8Array;
  module: Uint8Array;
  features: Float32Array;
  frames: number;
}
// eslint-disable-next-line no-restricted-syntax -- dedicated worker global scope boundary
const scope = self as unknown as {
  onmessage: ((event: MessageEvent<SpeakerRequest>) => void) | null;
  postMessage(message: unknown): void;
};
scope.onmessage = ({ data }) => {
  void embed(data).then(
    (embedding) => scope.postMessage({ type: 'complete', embedding }),
    (error) =>
      scope.postMessage({
        type: 'failed',
        message: error instanceof Error ? error.message : String(error),
      })
  );
};

async function embed(data: SpeakerRequest) {
  let session: ort.InferenceSession | undefined;
  let moduleUrl: string | undefined;
  try {
    if (
      !Number.isInteger(data.frames) ||
      data.frames < 1 ||
      data.features.length !== data.frames * 80 ||
      !data.features.every(Number.isFinite)
    )
      throw new Error('Invalid speaker feature tensor.');
    ort.env.wasm.numThreads = 1;
    ort.env.wasm.proxy = false;
    moduleUrl = URL.createObjectURL(
      new Blob([data.module as BlobPart], { type: 'text/javascript' })
    );
    ort.env.wasm.wasmPaths = { mjs: moduleUrl };
    ort.env.wasm.wasmBinary = data.wasm;
    session = await ort.InferenceSession.create(data.model, { executionProviders: ['wasm'] });
    const output = await session.run({
      [session.inputNames[0]]: new ort.Tensor('float32', data.features, [1, data.frames, 80]),
    });
    const tensor = output[session.outputNames[0]];
    if (tensor.type !== 'float32' || tensor.dims.join(',') !== '1,256')
      throw new Error('Invalid speaker output tensor.');
    return normalizeSpeakerEmbedding(tensor.data as Float32Array);
  } finally {
    try {
      await session?.release();
    } finally {
      if (moduleUrl) URL.revokeObjectURL(moduleUrl);
    }
  }
}
