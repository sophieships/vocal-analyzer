import { getRuntime } from './runtime';

export interface SpeakerFeatureRequest {
  kind: 'speaker-features' | 'speaker-compare';
  id: string;
  manifestUrl: string;
  expectedApplicationSha256?: string;
  file?: ArrayBuffer;
  name?: string;
  reference?: number[];
  embeddings?: number[][];
}
export async function handleSpeakerFeatures(data: SpeakerFeatureRequest): Promise<void> {
  // eslint-disable-next-line no-restricted-syntax -- dedicated worker global scope boundary
  const scope = self as unknown as {
    postMessage(message: unknown, transfer?: Transferable[]): void;
  };
  try {
    const py = await getRuntime(data.manifestUrl, data.expectedApplicationSha256);
    if (data.kind === 'speaker-compare') {
      py.globals.set(
        '_speaker_comparison',
        JSON.stringify({ reference: data.reference, embeddings: data.embeddings })
      );
      try {
        const encoded = await py.runPythonAsync(`
import json
from vocal_analyzer.engine.neural.speaker_similarity import cosine_similarity
_speaker_pairs = json.loads(_speaker_comparison)
json.dumps([cosine_similarity(_speaker_pairs['reference'], vector) for vector in _speaker_pairs['embeddings']])
`);
        const scores: unknown = JSON.parse(String(encoded));
        scope.postMessage({ kind: 'speaker-comparison', id: data.id, scores });
      } finally {
        py.globals.delete('_speaker_comparison');
        py.globals.delete('_speaker_pairs');
      }
      return;
    }
    if (!(data.file instanceof ArrayBuffer)) throw new Error('Missing speaker audio.');
    const path = '/tmp/speaker-input';
    py.FS.writeFile(path, new Uint8Array(data.file));
    try {
      const raw = await py.runPythonAsync(`
import json
import parselmouth
from vocal_analyzer.engine.neural.speaker_embedding import compute_speaker_features
_speaker_features = compute_speaker_features(parselmouth.Sound('/tmp/speaker-input'))
_speaker_result = json.dumps({'frames': _speaker_features.shape[1], 'features': _speaker_features.ravel().tolist()})
del _speaker_features
_speaker_result
`);
      const value = JSON.parse(String(raw)) as { frames: number; features: number[] };
      const features = Float32Array.from(value.features);
      scope.postMessage({ kind: 'speaker-features', id: data.id, frames: value.frames, features }, [
        features.buffer,
      ]);
    } finally {
      py.FS.unlink(path);
      py.globals.delete('_speaker_result');
    }
  } catch (error) {
    scope.postMessage({
      kind: 'speaker-features-error',
      id: data.id,
      message: error instanceof Error ? error.message : String(error),
    });
  }
}
