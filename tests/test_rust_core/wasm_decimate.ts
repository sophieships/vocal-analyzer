// Decimates replay streams with the WebAssembly core, loaded through
// web/vocal-core/vocal-core.ts as the browser loads it, for test_wasm_bit_identity.py.
//
// Usage: node wasm_decimate.ts <vocal_core_wasm.wasm> <manifest.json>
// Each manifest entry names an input file of little-endian float32 samples, the source
// rate and the chunk sizes, and the output file that receives the decimated float32
// samples of all chunks in order.
import { readFileSync, writeFileSync } from 'node:fs';

import { loadVocalCore } from '../../web/vocal-core/vocal-core.ts';

interface ReplayStream {
  input: string;
  output: string;
  sourceRateHz: number;
  chunkSizes: number[];
}

const [wasmPath, manifestPath] = process.argv.slice(2);
if (wasmPath === undefined || manifestPath === undefined) {
  throw new Error('usage: node wasm_decimate.ts <vocal_core_wasm.wasm> <manifest.json>');
}
const core = await loadVocalCore(new WebAssembly.Module(readFileSync(wasmPath)));
const streams = JSON.parse(readFileSync(manifestPath, 'utf8')) as ReplayStream[];
for (const stream of streams) {
  const samples = new Float32Array(new Uint8Array(readFileSync(stream.input)).buffer);
  const decimator = core.createDecimator(stream.sourceRateHz, 16_000, 201);
  const outputs: Float32Array[] = [];
  let start = 0;
  for (const size of stream.chunkSizes) {
    outputs.push(decimator.process(samples.subarray(start, start + size)));
    start += size;
  }
  decimator.free();
  const output = new Float32Array(outputs.reduce((total, chunk) => total + chunk.length, 0));
  let offset = 0;
  for (const chunk of outputs) {
    output.set(chunk, offset);
    offset += chunk.length;
  }
  writeFileSync(stream.output, new Uint8Array(output.buffer));
}
