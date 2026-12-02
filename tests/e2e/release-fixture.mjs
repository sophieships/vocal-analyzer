// Inputs of web/deploy/assemble.mjs: small stand-ins, the real application build, and the inputs
// recovered from an assembled release. The runtime fixture has the shape
// and checksums that assembly and the package installer verify but no Pyodide, so a release
// assembles in seconds and its runtime installs, but analysis cannot start. Its `pyodide`
// option adds a loader that is enough for opening saved reports. Live capture needs no loader:
// its analyzer is the application's WebAssembly core.
import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { appendFile, cp, mkdir, readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import speakerRuntime from '../../web/app/inference/speaker-runtime.json' with { type: 'json' };
import { inventory, isDeploymentPath, localPath, readJson } from '../../web/deploy/release.mjs';

export const ROOT = resolve(import.meta.dirname, '../..');
export const NOTICES = 'Fixture runtime notices';
export const LICENSE = 'Fixture license text';
export const APP_LICENSE = 'Fixture web application license';
export const DATA_NOTICES = 'Fixture data notices';

async function write(path, contents) {
  await mkdir(resolve(path, '..'), { recursive: true });
  await writeFile(path, contents);
}

// A stand-in for the Pyodide loader that answers the Python the acoustic worker runs for opening
// a saved report: the version check and presenting a report, which returns it unchanged. With
// `exercises` (the catalog's exercise libraries by goal profile), it also answers the exercise
// library with the one for the request's goal profile. With `analysis` (a report), it also saves
// a transcript edit and analyses (editingAnswers). Any other Python, such as the practice targets,
// fails. Its WebAssembly memory is one 64 KiB page, well under the size at which the scheduler
// retires a worker.
//
// The edit rule and an analysis, as the runtime's Python answers them for the transcript tests: an
// edit gives each typed word the time of the Whisper word in its place, so a test changes words one
// for one; an analysis returns `report`, with the edited words as its transcript when it has them,
// and the provenance block the worker's request names (transcript_edit "1" for edited words).
const editingAnswers = (report, analysisGate) => `
      if (code.includes('edit_transcript_json(')) {
        const { previous, result, words } = JSON.parse(globals.get('_browser_input'));
        const whisper = previous?.whisper_words ?? result.transcript.segments.map(({ text, start, end }) => ({ text, start, end }));
        return JSON.stringify({ schema: 1, edited_at: new Date().toISOString(), consumed_by: previous?.consumed_by ?? null, whisper_words: whisper,
          words: words.map((word, index) => ({ text: word.text, start: whisper[index].start, end: whisper[index].end, changed: word.text !== whisper[index].text })) });
      }
      if (code.includes('analyze_json(')) {
        ${
          analysisGate
            ? `
        const gate = new BroadcastChannel(${JSON.stringify(analysisGate)});
        const outcome = await new Promise((resolve) => {
          gate.onmessage = ({ data }) => resolve(data);
          gate.postMessage('analyzing');
        });
        gate.close();
        if (outcome === 'fail') throw new Error('The fixture analysis failed');`
            : ''
        }
        const { editedTranscript: edited, provenance } = JSON.parse(globals.get('_browser_input'));
        const report = ${JSON.stringify(report)};
        return JSON.stringify({ report: { ...report,
          transcript: edited ? { ...report.transcript, segments: edited.words.map(({ text, start, end }) => ({ text, start, end })) } : report.transcript,
          provenance: { method_versions: edited ? { transcript_edit: '1' } : {}, analysis_settings: {},
            input_sha256: provenance.input_sha256, stored_sha256: provenance.stored_sha256, runtime: provenance.runtime,
            profile: { key: 'feminine_reference', target_bands: {}, target_directions: {}, overrides: {} },
            ...(provenance.rerun_of ? { rerun_of: provenance.rerun_of } : {}),
            ...(edited ? { transcript_source: 'edited', edited_word_count: edited.words.filter(word => word.changed).length } : {}) } } });
      }`;
const fakePyodide = (exercises, analysis, analysisGate) => `export async function loadPyodide() {
  const globals = new Map();
  return {
    FS: { writeFile() {}, unlink() {}, mkdirTree() {} },
    globals: { set: (name, value) => globals.set(name, value), delete: name => globals.delete(name) },
    async loadPackage() {},
    unpackArchive() {},
    async runPythonAsync(code) {
      if (code.includes('platform.python_version()')) return JSON.stringify(['3.13.2', '2.2.5', '0.4.7', '6.1.38']);
      if (code.includes('present_json(')) return JSON.stringify({ report: JSON.parse(globals.get('_browser_input')).report });
      ${exercises ? `if (code.includes('exercises_json(')) return JSON.stringify(${JSON.stringify(exercises)}[JSON.parse(globals.get('_browser_input')).config.goal_profile]);` : ''}
      ${analysis ? editingAnswers(analysis, analysisGate) : ''}
      if (code.includes('gc.collect()')) return undefined;
      throw new Error('The fixture runtime cannot run this Python');
    },
    _module: { HEAP8: new Int8Array(64 * 1024) },
  };
}
`;
// The smallest valid WebAssembly module: the magic number and version.
const EMPTY_WASM = Buffer.from([0x00, 0x61, 0x73, 0x6d, 0x01, 0x00, 0x00, 0x00]);

// `runtimeId` and `fill` (the byte every file repeats) let tests build successive releases.
// `assetBytes` is the size of each file of the package that Settings installs (the Pyodide
// WebAssembly, the wheel and the application archive).
// With `pyodide`, the runtime loads in the acoustic worker (see fakePyodide) and opens saved
// reports; with `exercises` as well the runtime answers the exercise library, and with `analysis`
// (a report) it saves transcript edits and analyses (editingAnswers). `analysisGate` names a
// channel that can hold each analysis until the test tells it to fail or finish.
export async function writeRuntimeFixture(
  runtime,
  {
    sourceBytes = 10,
    assetBytes = 10,
    runtimeId = 'test-runtime',
    fill = 42,
    pyodide = false,
    exercises = false,
    analysis = null,
    analysisGate = null,
  } = {}
) {
  const libraries =
    exercises && (await readJson(resolve(ROOT, 'web/app/application/catalog.json'))).exercises;
  await write(resolve(runtime, 'LICENSES/fixture/COPYING'), LICENSE);
  await write(resolve(runtime, 'NOTICES.md'), NOTICES);
  const contents = {
    'pyodide/pyodide.asm.wasm': Buffer.alloc(assetBytes, fill),
    'wheel.whl': Buffer.alloc(assetBytes, fill),
    'application.zip': Buffer.alloc(assetBytes, fill),
    'build-record.json': Buffer.alloc(10, fill),
    'corresponding-source.tar.gz': Buffer.alloc(sourceBytes, fill),
    ...(pyodide && {
      'pyodide/pyodide.asm.wasm': EMPTY_WASM,
      'pyodide/pyodide.asm.js': 'export {};\n',
      'pyodide/pyodide.mjs': fakePyodide(libraries, analysis, analysisGate),
      'pyodide/python_stdlib.zip': Buffer.alloc(10, fill),
      'pyodide/pyodide-lock.json': '{}',
      'pyodide/numpy-2.2.5-fixture.whl': Buffer.alloc(10, fill),
    }),
  };
  const files = {};
  for (const [name, bytes] of Object.entries(contents)) {
    await write(resolve(runtime, name), bytes);
    files[name] = {
      path: name,
      sha256: createHash('sha256').update(bytes).digest('hex'),
      size_bytes: Buffer.byteLength(bytes),
    };
  }
  const manifest = {
    schema_version: 1,
    runtime_id: runtimeId,
    versions: pyodide
      ? {
          pyodide: '0.29.5',
          python: '3.13.2',
          numpy: '2.2.5',
          parselmouth: '0.4.7',
          praat: '6.1.38',
        }
      : { pyodide: 'fixture' },
    pyodide: {
      index_url: 'pyodide/',
      files: Object.values(files).filter((file) => file.path.startsWith('pyodide/')),
    },
    parselmouth: files['wheel.whl'],
    application: {
      ...files['application.zip'],
      source_revision: 'test-revision',
      worker_protocol_version: 1,
    },
    source: files['corresponding-source.tar.gz'],
    build_record: files['build-record.json'],
  };
  await writeFile(resolve(runtime, 'manifest.json'), JSON.stringify(manifest));
  await writeChecksums(runtime);
  return manifest;
}

async function writeChecksums(runtime) {
  const files = (await inventory(runtime)).filter((file) => file.path !== 'SHA256SUMS');
  await writeFile(
    resolve(runtime, 'SHA256SUMS'),
    files.map((file) => `${file.sha256}  ${file.path}\n`).join('')
  );
}

// A copy of a real runtime distribution under another identity, for a release that updates
// the runtime: the files are the same, the manifest differs.
export async function writeRuntimeCopy(source, runtime, runtimeId) {
  await cp(source, runtime, { recursive: true });
  const manifest = await readJson(resolve(runtime, 'manifest.json'));
  await writeFile(
    resolve(runtime, 'manifest.json'),
    JSON.stringify({ ...manifest, runtime_id: runtimeId })
  );
  await writeChecksums(runtime);
}

// The application build, docs and runtime distribution that an assembled release was made from,
// so that tests can assemble further releases from them.
export async function extractReleaseInputs(release, directory) {
  const paths = {
    app: resolve(directory, 'app'),
    docs: resolve(directory, 'docs'),
    runtime: resolve(directory, 'runtime'),
  };
  for (const file of await inventory(release)) {
    if (isDeploymentPath(file.path)) continue;
    await mkdir(resolve(localPath(paths.app, file.path), '..'), { recursive: true });
    await cp(localPath(release, file.path), localPath(paths.app, file.path));
  }
  await cp(resolve(release, 'docs'), paths.docs, { recursive: true });
  const descriptor = await readJson(resolve(release, 'release.json'));
  await cp(
    localPath(release, descriptor.runtimeManifestUrl.slice(1).replace(/manifest\.json$/, '')),
    paths.runtime,
    { recursive: true }
  );
  // Assembly publishes the runtime's source archive in parts and leaves it out of the runtime directory.
  const archive = localPath(
    paths.runtime,
    (await readJson(resolve(paths.runtime, 'manifest.json'))).source.path
  );
  await writeFile(archive, '');
  for (const part of descriptor.source.parts)
    await appendFile(archive, await readFile(localPath(release, part.url.slice(1))));
  return paths;
}

// Protocol Buffers encoding, enough for the ONNX model below: varint and length-delimited fields.
const varint = (value) => {
  const bytes = [];
  for (let rest = BigInt(value); ; rest >>= 7n) {
    if (rest < 0x80n) {
      bytes.push(Number(rest));
      return Buffer.from(bytes);
    }
    bytes.push(Number(rest & 0x7fn) | 0x80);
  }
};
const field = (number, value) =>
  typeof value === 'number' || typeof value === 'bigint'
    ? Buffer.concat([varint(number << 3), varint(value)])
    : Buffer.concat([
        varint((number << 3) | 2),
        varint(Buffer.byteLength(value)),
        Buffer.from(value),
      ]);
const message = (...fields) => Buffer.concat(fields);

// An ONNX model with the speaker model's interface, float32 [1, T, 80] in and [1, 256] out: the
// mean over time of the 80 features times a fixed 80 × 256 matrix. ONNX Runtime runs it in the
// real speaker worker in milliseconds.
export function speakerModelFixture() {
  const weights = Buffer.alloc(80 * 256 * 4);
  for (let index = 0; index < 80 * 256; index++)
    weights.writeFloatLE(((index % 7) - 3) / 10, index * 4);
  const tensorType = (dims) =>
    field(
      1,
      message(
        field(1, 1),
        field(
          2,
          message(
            ...dims.map((dim) => field(1, typeof dim === 'string' ? field(2, dim) : field(1, dim)))
          )
        )
      )
    );
  const graph = message(
    field(
      1,
      message(
        field(1, 'features'),
        field(2, 'mean'),
        field(4, 'ReduceMean'),
        field(5, message(field(1, 'axes'), field(8, 1), field(20, 7))),
        field(5, message(field(1, 'keepdims'), field(3, 0), field(20, 2)))
      )
    ),
    field(
      1,
      message(field(1, 'mean'), field(1, 'weights'), field(2, 'embedding'), field(4, 'MatMul'))
    ),
    field(2, 'speaker-fixture'),
    field(
      5,
      message(field(1, 80), field(1, 256), field(2, 1), field(8, 'weights'), field(9, weights))
    ),
    field(11, message(field(1, 'features'), field(2, tensorType([1, 'frames', 80])))),
    field(12, message(field(1, 'embedding'), field(2, tensorType([1, 256]))))
  );
  return message(field(1, 8), field(7, graph), field(8, message(field(1, ''), field(2, 13))));
}

// A model package in the layout web/app/inference/speaker-package.py writes, under the pinned
// package identity. With `runnable`, it holds speakerModelFixture and the ONNX Runtime files the
// speaker worker loads, so the worker runs; otherwise each file is a few stand-in bytes.
export async function writeSpeakerPackageFixture(
  directory,
  { runnable = false, version = `LM-7bb2f06e9df1-114537c08f23-ort${speakerRuntime.version}` } = {}
) {
  const ort = (name) => readFile(resolve(ROOT, 'node_modules/onnxruntime-web/dist', name));
  const contents = {
    'voxceleb_resnet34_LM.onnx': runnable ? speakerModelFixture() : 'fixture model',
    'ort-wasm-simd-threaded.wasm': runnable ? await ort('ort-wasm-simd-threaded.wasm') : EMPTY_WASM,
    'ort-wasm-simd-threaded.mjs': runnable
      ? await ort('ort-wasm-simd-threaded.mjs')
      : 'export {};\n',
    'CC-BY-4.0.txt': 'Fixture model license',
  };
  const assets = [];
  for (const [name, bytes] of Object.entries(contents)) {
    await write(resolve(directory, name), bytes);
    assets.push({
      path: name,
      sha256: createHash('sha256').update(bytes).digest('hex'),
      size_bytes: Buffer.byteLength(bytes),
    });
  }
  const manifest = {
    schema_version: 1,
    kind: 'model',
    package_id: 'wespeaker_voxceleb_resnet34',
    version,
    versions: { model: 'LM', 'onnxruntime-web': speakerRuntime.version },
    assets,
    required_capabilities: ['webassembly', 'worker', 'crypto-subtle'],
  };
  await writeFile(resolve(directory, 'manifest.json'), JSON.stringify(manifest));
  return manifest;
}

export async function writeDocsFixture(docs) {
  await write(resolve(docs, 'manifest.json'), JSON.stringify({ index: 'Help', pitch: 'Pitch' }));
  await write(
    resolve(docs, 'index.html'),
    '<!doctype html><title>Help</title><a href="/docs/pitch">Pitch</a>'
  );
  await write(resolve(docs, 'pitch.html'), '<!doctype html><title>Pitch</title>');
}

// A hand-written stand-in for a Vite build, for tests of assembly alone.
export async function writeAppFixture(
  app,
  { applicationMode = 'browser', dataNotices = true } = {}
) {
  await write(resolve(app, 'index.html'), '<!doctype html><title>App</title>');
  await write(resolve(app, 'assets/pyodide-worker/acoustic.worker.js'), 'postMessage("ready");');
  await write(resolve(app, 'assets/speaker-worker/speaker.worker.js'), 'postMessage("ready");');
  await write(resolve(app, 'licenses/fixture-LICENSE.txt'), APP_LICENSE);
  if (dataNotices) await write(resolve(app, 'licenses/DATA-NOTICES.md'), DATA_NOTICES);
  await write(
    resolve(app, 'shell-manifest.json'),
    JSON.stringify({ version: 'build-version', applicationMode, files: ['/index.html'] })
  );
}

// The stand-in app, runtime and docs in one directory, and the output path beside them.
export async function writeReleaseFixtures(
  directory,
  { applicationMode, dataNotices, ...runtimeOptions } = {}
) {
  const paths = {
    app: resolve(directory, 'app'),
    runtime: resolve(directory, 'runtime'),
    docs: resolve(directory, 'docs'),
    output: resolve(directory, 'release'),
  };
  await writeAppFixture(paths.app, { applicationMode, dataNotices });
  await writeRuntimeFixture(paths.runtime, runtimeOptions);
  await writeDocsFixture(paths.docs);
  return paths;
}

// The real help pages, built as the Pages release builds them.
export function buildBrowserDocs(docs) {
  const build = spawnSync('make', ['--no-print-directory', 'docs-browser', `DOCS_OUTPUT=${docs}`], {
    cwd: ROOT,
    encoding: 'utf8',
  });
  if (build.status !== 0) throw new Error(`docs build failed:\n${build.stdout}${build.stderr}`);
}

// The real application, built as the Pages release builds it.
export function buildBrowserApp(app) {
  const build = spawnSync(
    'npm',
    ['run', '--silent', 'build', '--', '--outDir', app, '--emptyOutDir', '--logLevel', 'error'],
    {
      cwd: ROOT,
      encoding: 'utf8',
      env: { ...process.env, VITE_APPLICATION_MODE: 'browser' },
    }
  );
  if (build.status !== 0) throw new Error(`vite build failed:\n${build.stdout}${build.stderr}`);
}

export function assemble({ app, runtime, docs, output, speaker, previous, revoke = [] }) {
  return spawnSync(
    process.execPath,
    [
      resolve(ROOT, 'web/deploy/assemble.mjs'),
      '--app-dir',
      app,
      '--runtime-dir',
      runtime,
      '--docs-dir',
      docs,
      '--output',
      output,
      ...(speaker ? ['--speaker-package-dir', speaker] : []),
      ...(previous ? ['--previous-release', previous] : []),
      ...revoke.flatMap((version) => ['--revoke', version]),
    ],
    { encoding: 'utf8' }
  );
}
