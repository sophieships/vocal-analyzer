import { ApplicationError } from '../application/contracts';

export const SPEAKER_IDENTITY = Object.freeze({
  model_name: 'wespeaker_voxceleb_resnet34',
  model_version: 'LM',
  artifact_sha256: '7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068',
  preprocessing_id: '114537c08f23d34dbf0df7b208717449af19ed6b9690fc54ff1a998312dce3d5',
});
export const SPEAKER_PACKAGE_ID = 'wespeaker_voxceleb_resnet34@LM-7bb2f06e9df1-114537c08f23-ort1.24.3';
export const SPEAKER_MODEL_FILE = 'voxceleb_resnet34_LM.onnx';
export const SPEAKER_WASM_FILE = 'ort-wasm-simd-threaded.wasm';
export const SPEAKER_MODULE_FILE = 'ort-wasm-simd-threaded.mjs';
export const SPEAKER_RUNTIME_HASHES = Object.freeze({
  [SPEAKER_WASM_FILE]: 'be0e129949062ad50290ef94683fac8be5bb6156f709e030b7a5f1661a2f6c17',
  [SPEAKER_MODULE_FILE]: '5687566b1bc1c8cf628d76c2ddb16b2a3b81a7997273d4666564880495088e57',
});
export interface SpeakerEmbedding {
  schema_version: 2;
  embedding: number[];
  model_name: string;
  model_version: string;
  artifact_sha256: string;
  preprocessing_id: string;
}
export function normalizeSpeakerEmbedding(values: ArrayLike<number>): SpeakerEmbedding {
  if (values.length !== 256) throw new ApplicationError('EMBEDDING_UNUSABLE', 'Expected a 256-dimensional speaker embedding.');
  let squaredNorm = 0;
  for (let i = 0; i < values.length; i++) squaredNorm += values[i] ** 2;
  if (!Number.isFinite(squaredNorm) || squaredNorm <= 0) {
    throw new ApplicationError('EMBEDDING_UNUSABLE', 'Speaker embedding must have a finite positive norm.');
  }
  const norm = Math.sqrt(squaredNorm);
  return { schema_version: 2, ...SPEAKER_IDENTITY, embedding: Array.from(values, value => Math.fround(value / norm)) };
}
export function compatibleSpeakerEmbedding(value: unknown): value is SpeakerEmbedding {
  if (!value || typeof value !== 'object') return false;
  const item = value as Partial<SpeakerEmbedding>;
  return item.schema_version === 2
    && Object.entries(SPEAKER_IDENTITY).every(([key, expected]) => item[key as keyof typeof SPEAKER_IDENTITY] === expected)
    && Array.isArray(item.embedding) && item.embedding.length === 256
    && item.embedding.every(value => typeof value === 'number' && Number.isFinite(value))
    && Math.abs(item.embedding.reduce((sum, value) => sum + value * value, 0) - 1) < 1e-4;
}
export function asPipelineEmbedding(value: unknown): [number[], string, string] {
  if (!compatibleSpeakerEmbedding(value)) {
    throw new ApplicationError('EMBEDDING_MODEL_MISMATCH', 'Speaker history uses an incompatible artifact or preprocessing recipe. Re-enroll or recompute from saved audio.');
  }
  return [value.embedding, value.model_name, value.model_version];
}
