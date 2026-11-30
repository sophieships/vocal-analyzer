import { createHash } from 'node:crypto';
import { copyFile, mkdir, readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';

const [buildDirectory, modelPath, outputDirectory] = process.argv
  .slice(2)
  .map((path) => resolve(path));
if (!outputDirectory)
  throw new Error('Usage: node package.mjs BUILD_DIRECTORY MODEL_PATH OUTPUT_DIRECTORY');
const model = await readFile(modelPath);
const modelHash = createHash('sha256').update(model).digest('hex');
if (modelHash !== 'c77c5766f1cef09b6b7d47f21b546cbddd4157886b3b5d6d4f709e91e66c7c2b') {
  throw new Error('Model differs from the pinned tiny.en-q5_1 candidate.');
}
await mkdir(outputDirectory);
const assets = [];
const files = [];
const maxAssetBytes = 24 * 1024 * 1024;
for (const [path, source] of [
  ['browser-speech.mjs', resolve(buildDirectory, 'browser-speech.mjs')],
  ['browser-speech.wasm', resolve(buildDirectory, 'browser-speech.wasm')],
  ['ggml-tiny.en-q5_1.bin', modelPath],
  ['WHISPER-LICENSE', resolve(import.meta.dirname, 'WHISPER-LICENSE')],
  ['WHISPER-MODEL-LICENSE', resolve(import.meta.dirname, 'WHISPER-MODEL-LICENSE')],
  ['EMSCRIPTEN-LICENSE', resolve(import.meta.dirname, 'EMSCRIPTEN-LICENSE')],
]) {
  const bytes = await readFile(source);
  if (bytes.length > maxAssetBytes) {
    const parts = [];
    for (let offset = 0; offset < bytes.length; offset += maxAssetBytes) {
      const chunk = bytes.subarray(offset, offset + maxAssetBytes);
      const part = `${path}.part${String(parts.length).padStart(3, '0')}`;
      await writeFile(resolve(outputDirectory, part), chunk);
      assets.push({
        path: part,
        size_bytes: chunk.length,
        sha256: createHash('sha256').update(chunk).digest('hex'),
      });
      parts.push(part);
    }
    files.push({
      path,
      size_bytes: bytes.length,
      sha256: createHash('sha256').update(bytes).digest('hex'),
      parts,
    });
    continue;
  }
  await copyFile(source, resolve(outputDirectory, path));
  assets.push({
    path,
    size_bytes: bytes.length,
    sha256: createHash('sha256').update(bytes).digest('hex'),
  });
}
await writeFile(
  resolve(outputDirectory, 'manifest.json'),
  JSON.stringify(
    {
      schema_version: 1,
      kind: 'model',
      package_id: 'whisper-cpp-tiny-en-candidate',
      version: '1.7.6-r1',
      versions: {
        whisper_cpp: 'a8d002cfd879315632a579e73f0148d06959de36',
        emscripten: '4.0.9',
        model: 'tiny.en-q5_1',
        model_revision: '5359861c739e955e79d9a303bcbc70fb988958b1',
        word_timing_method: 'whisper-cpp-token-timestamps-split-on-word-v1',
      },
      assets,
      files,
      required_capabilities: ['webassembly', 'worker'],
      estimated_memory_bytes: 1_073_741_824,
      licenses: [
        {
          title: 'whisper.cpp MIT license',
          url: 'https://github.com/ggml-org/whisper.cpp/blob/a8d002cfd879315632a579e73f0148d06959de36/LICENSE',
        },
        {
          title: 'Whisper model MIT license',
          url: 'https://github.com/openai/whisper/blob/86098128c0b4f24f0e2aa2994de830614b474227/LICENSE',
        },
      ],
    },
    null,
    2
  )
);
