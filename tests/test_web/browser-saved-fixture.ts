import { readFileSync } from 'node:fs';
import { loadVocalCore } from '../../web/vocal-core/vocal-core';
import { decodeAudio } from '../../web/app/application/audio-decode';
import { task } from './browser-worker-fixture';

const moduleBytes = readFileSync('web/vocal-core/vocal_core_wasm.wasm');
const compiled = new WebAssembly.Module(moduleBytes);
export const instantiate = () => loadVocalCore(compiled);
export async function speech() {
  const file = new Blob([readFileSync('web/app/sample/sample.wav')]);
  const { samples } = await decodeAudio(file, 'sample.wav', file.size, instantiate);
  return samples.slice(0, 80000);
}
export function request(id: string) {
  return {
    ...task(id),
    version: 2 as const,
    type: 'analyze' as const,
    filename: 'take.wav',
    audio: { kind: 'audio' as const, id },
  };
}
