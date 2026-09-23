// Small stand-ins for the inputs of web/deploy/assemble.mjs. The runtime fixture has the shape
// and checksums that assembly and the package installer verify but no Pyodide, so a release
// assembles in seconds and its runtime installs, but analysis cannot start.
import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { mkdir, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { inventory } from '../../web/deploy/release.mjs';

export const ROOT = resolve(import.meta.dirname, '../..');
export const NOTICES = 'Fixture runtime notices';
export const LICENSE = 'Fixture license text';
export const APP_LICENSE = 'Fixture web application license';

async function write(path, contents) {
  await mkdir(resolve(path, '..'), { recursive: true });
  await writeFile(path, contents);
}

// `runtimeId` and `fill` (the byte every file repeats) let tests build successive releases.
export async function writeRuntimeFixture(runtime, { sourceBytes = 10, runtimeId = 'test-runtime', fill = 42 } = {}) {
  await write(resolve(runtime, 'LICENSES/fixture/COPYING'), LICENSE);
  await write(resolve(runtime, 'NOTICES.md'), NOTICES);
  const files = {};
  for (const name of ['pyodide/pyodide.asm.wasm', 'wheel.whl', 'application.zip', 'build-record.json', 'corresponding-source.tar.gz']) {
    const bytes = Buffer.alloc(name === 'corresponding-source.tar.gz' ? sourceBytes : 10, fill);
    await write(resolve(runtime, name), bytes);
    files[name] = { path: name, sha256: createHash('sha256').update(bytes).digest('hex'), size_bytes: bytes.length };
  }
  const manifest = { schema_version: 1, runtime_id: runtimeId, versions: { pyodide: 'fixture' },
    pyodide: { index_url: 'pyodide/', files: [files['pyodide/pyodide.asm.wasm']] },
    parselmouth: files['wheel.whl'], application: { ...files['application.zip'], source_revision: 'test-revision', worker_protocol_version: 1 },
    source: files['corresponding-source.tar.gz'], build_record: files['build-record.json'] };
  await writeFile(resolve(runtime, 'manifest.json'), JSON.stringify(manifest));
  await writeFile(resolve(runtime, 'SHA256SUMS'), (await inventory(runtime)).map(file => `${file.sha256}  ${file.path}\n`).join(''));
  return manifest;
}

export async function writeDocsFixture(docs) {
  await write(resolve(docs, 'manifest.json'), JSON.stringify({ index: 'Help', pitch: 'Pitch' }));
  await write(resolve(docs, 'index.html'), '<!doctype html><title>Help</title><a href="/docs/pitch">Pitch</a>');
  await write(resolve(docs, 'pitch.html'), '<!doctype html><title>Pitch</title>');
}

// A hand-written stand-in for a Vite build, for tests of assembly alone.
export async function writeAppFixture(app, { applicationMode = 'browser' } = {}) {
  await write(resolve(app, 'index.html'), '<!doctype html><title>App</title>');
  await write(resolve(app, 'assets/pyodide-worker/acoustic.worker.js'), 'postMessage("ready");');
  await write(resolve(app, 'licenses/fixture-LICENSE.txt'), APP_LICENSE);
  await write(resolve(app, 'shell-manifest.json'), JSON.stringify({ version: 'build-version', applicationMode, files: ['/index.html'] }));
}

// The real application, built as the Pages release builds it.
export function buildBrowserApp(app) {
  const build = spawnSync(resolve(ROOT, 'node_modules/.bin/vite'), ['build', '--outDir', app, '--emptyOutDir', '--logLevel', 'error'], {
    cwd: ROOT, encoding: 'utf8', env: { ...process.env, VITE_APPLICATION_MODE: 'browser' },
  });
  if (build.status !== 0) throw new Error(`vite build failed:\n${build.stdout}${build.stderr}`);
}

export function assemble({ app, runtime, docs, output, previous, revoke = [] }) {
  return spawnSync(process.execPath, [resolve(ROOT, 'web/deploy/assemble.mjs'),
    '--app-dir', app, '--runtime-dir', runtime, '--docs-dir', docs, '--output', output,
    ...previous ? ['--previous-release', previous] : [], ...revoke.flatMap(version => ['--revoke', version])], { encoding: 'utf8' });
}
