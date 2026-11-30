// Pins the WebAssembly core that the browser release ships.
//
// Usage: node web/vocal-core/pin.mjs write|check <built vocal_core_wasm.wasm>
//
// write: copies the built module to web/vocal-core/vocal_core_wasm.wasm and writes its size
//   and SHA-256 to module-pin.ts, which the live worker checks the fetched bytes against.
// check: fails unless the built module, the committed module and the pin all agree, so a
//   change under rust/ that changes the module also commits the module it builds.
import { createHash } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';

const MODULE = resolve(import.meta.dirname, 'vocal_core_wasm.wasm');
const PIN = resolve(import.meta.dirname, 'module-pin.ts');

function pinSource(bytes) {
  const sha256 = createHash('sha256').update(bytes).digest('hex');
  return `// Written by \`make rust-wasm-pin\` (web/vocal-core/pin.mjs); \`make rust-wasm-check\` rebuilds the
// module from rust/ and fails unless the committed module and this pin match the build.
export const VOCAL_CORE_MODULE = {
  path: 'vocal_core_wasm.wasm',
  sha256: '${sha256}',
  size_bytes: ${bytes.length},
};
`;
}

const [mode, built] = process.argv.slice(2);
if (!['write', 'check'].includes(mode) || !built) {
  throw new Error('usage: node web/vocal-core/pin.mjs write|check <vocal_core_wasm.wasm>');
}
const bytes = readFileSync(built);
if (mode === 'write') {
  writeFileSync(MODULE, bytes);
  writeFileSync(PIN, pinSource(bytes));
} else {
  const problems = [];
  if (!readFileSync(MODULE).equals(bytes))
    problems.push(`${MODULE} differs from the module built at ${built}.`);
  if (readFileSync(PIN, 'utf8') !== pinSource(bytes))
    problems.push(`${PIN} does not pin the built module.`);
  if (problems.length) {
    console.error([...problems, 'Run `make rust-wasm-pin` and commit both files.'].join('\n'));
    process.exit(1);
  }
  console.log(`The committed WebAssembly core is the build of rust/ (${bytes.length} bytes).`);
}
