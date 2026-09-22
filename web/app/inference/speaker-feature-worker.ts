import { getRuntime } from '../worker/runtime';

export interface SpeakerFeatureRequest {
  kind: 'speaker-features';
  id: string;
  manifestUrl: string;
  expectedApplicationSha256?: string;
  file: ArrayBuffer;
  name: string;
}
export async function handleSpeakerFeatures(data: SpeakerFeatureRequest): Promise<void> {
  const scope = self as unknown as { postMessage(message: unknown, transfer?: Transferable[]): void };
  try {
    const py = await getRuntime(data.manifestUrl, data.expectedApplicationSha256);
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
      scope.postMessage({ kind: 'speaker-features', id: data.id, frames: value.frames, features }, [features.buffer]);
    } finally {
      py.FS.unlink(path);
      py.globals.delete('_speaker_result');
    }
  } catch (error) {
    scope.postMessage({ kind: 'speaker-features-error', id: data.id, message: error instanceof Error ? error.message : String(error) });
  }
}
