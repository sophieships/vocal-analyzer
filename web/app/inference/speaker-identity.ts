import { ApplicationError } from '../application/contracts';
import type { WorkerRequest } from '../application/worker-protocol';

export const SPEAKER_IDENTITY = Object.freeze({
  model_name: 'wespeaker_voxceleb_resnet34',
  model_version: 'LM',
  artifact_sha256: '7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068',
  preprocessing_id: '114537c08f23d34dbf0df7b208717449af19ed6b9690fc54ff1a998312dce3d5',
});
export const SPEAKER_PACKAGE_ID =
  'wespeaker_voxceleb_resnet34@LM-7bb2f06e9df1-114537c08f23-ort1.24.3';
export const SPEAKER_MODEL_FILE = 'voxceleb_resnet34_LM.onnx';
export const SPEAKER_WASM_FILE = 'ort-wasm-simd-threaded.wasm';
export const SPEAKER_MODULE_FILE = 'ort-wasm-simd-threaded.mjs';
export const SPEAKER_RUNTIME_HASHES = Object.freeze({
  [SPEAKER_WASM_FILE]: 'be0e129949062ad50290ef94683fac8be5bb6156f709e030b7a5f1661a2f6c17',
  [SPEAKER_MODULE_FILE]: '5687566b1bc1c8cf628d76c2ddb16b2a3b81a7997273d4666564880495088e57',
});
/** The worker protocol's `[vector, model name, model version]` embedding; the vector has exactly 256 values. */
export type PipelineEmbedding = NonNullable<
  Extract<WorkerRequest, { type: 'analyze' }>['speakerEmbedding']
>;
type SpeakerVector = PipelineEmbedding[0];
const isSpeakerVector = (values: number[]): values is SpeakerVector => values.length === 256;
export interface SpeakerEmbedding {
  schema_version: 2;
  embedding: SpeakerVector;
  model_name: string;
  model_version: string;
  artifact_sha256: string;
  preprocessing_id: string;
}
export function normalizeSpeakerEmbedding(values: ArrayLike<number>): SpeakerEmbedding {
  const vector = Array.from(values);
  if (!isSpeakerVector(vector))
    throw new ApplicationError(
      'EMBEDDING_UNUSABLE',
      'Expected a 256-dimensional speaker embedding.'
    );
  let squaredNorm = 0;
  for (let i = 0; i < vector.length; i++) squaredNorm += vector[i] ** 2;
  if (!Number.isFinite(squaredNorm) || squaredNorm <= 0) {
    throw new ApplicationError(
      'EMBEDDING_UNUSABLE',
      'Speaker embedding must have a finite positive norm.'
    );
  }
  const norm = Math.sqrt(squaredNorm);
  for (let i = 0; i < vector.length; i++) vector[i] = Math.fround(vector[i] / norm);
  return { schema_version: 2, ...SPEAKER_IDENTITY, embedding: vector };
}
export function compatibleSpeakerEmbedding(value: unknown): value is SpeakerEmbedding {
  if (!value || typeof value !== 'object') return false;
  const item = value as Partial<SpeakerEmbedding>;
  return (
    item.schema_version === 2 &&
    Object.entries(SPEAKER_IDENTITY).every(
      ([key, expected]) => item[key as keyof typeof SPEAKER_IDENTITY] === expected
    ) &&
    Array.isArray(item.embedding) &&
    isSpeakerVector(item.embedding) &&
    item.embedding.every((value) => typeof value === 'number' && Number.isFinite(value)) &&
    Math.abs(item.embedding.reduce((sum, value) => sum + value * value, 0) - 1) < 1e-4
  );
}
export function asPipelineEmbedding(value: unknown): PipelineEmbedding {
  if (!compatibleSpeakerEmbedding(value)) {
    throw new ApplicationError(
      'EMBEDDING_MODEL_MISMATCH',
      'Speaker history uses an incompatible artifact or preprocessing recipe. Re-enroll or recompute from saved audio.'
    );
  }
  return [value.embedding, value.model_name, value.model_version];
}
