import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { mkdtemp, mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { resolve } from 'node:path';
import test from 'node:test';
import { checkLimits, digest, inventory, localPath, MAX_FILE_BYTES } from '../../web/deploy/release.mjs';

const root = resolve(import.meta.dirname, '../..');
function command(script, args) {
  return spawnSync(process.execPath, [resolve(root, 'web/deploy', script), ...args], { encoding: 'utf8' });
}

test('Pages limits reject oversized assets and unsafe paths', () => {
  checkLimits([{ path: 'exact.wasm', size_bytes: MAX_FILE_BYTES }]);
  assert.throws(() => checkLimits([{ path: 'large.wasm', size_bytes: MAX_FILE_BYTES + 1 }]), /exceeds Pages/);
  assert.throws(() => checkLimits(Array(20_001).fill({ size_bytes: 1 })), /files exceeds/);
  assert.throws(() => localPath('/release', '../secret'), /Invalid release path/);
});

test('static assembly verifies runtime and reconstructs source parts without changing its manifest', async () => {
  const directory = await mkdtemp(resolve(tmpdir(), 'pages-release-'));
  try {
    const app = resolve(directory, 'app');
    const runtime = resolve(directory, 'runtime');
    const docs = resolve(directory, 'docs');
    const output = resolve(directory, 'release');
    await mkdir(app);
    await mkdir(docs);
    await writeFile(resolve(docs, 'manifest.json'), JSON.stringify({ index: 'Help', pitch: 'Pitch' }));
    await writeFile(resolve(docs, 'index.html'), '<!doctype html><a href="/docs/pitch">Pitch</a>');
    await writeFile(resolve(docs, 'pitch.html'), '<!doctype html><title>Pitch</title>');
    await mkdir(resolve(runtime, 'LICENSES'), { recursive: true });
    await writeFile(resolve(app, 'index.html'), '<!doctype html><title>App</title>');
    await mkdir(resolve(app, 'licenses'));
    await writeFile(resolve(app, 'licenses/ajv-LICENSE.txt'), 'ajv license');
    await writeFile(resolve(app, 'shell-manifest.json'), JSON.stringify({ version: 'build-version', files: ['/index.html'] }));
    await writeFile(resolve(runtime, 'LICENSES/COPYING'), 'license');
    await writeFile(resolve(runtime, 'NOTICES.md'), 'notices');
    const files = {};
    for (const name of ['core.wasm', 'wheel.whl', 'application.zip', 'build-record.json', 'corresponding-source.tar.gz']) {
      const bytes = Buffer.alloc(name === 'corresponding-source.tar.gz' ? MAX_FILE_BYTES + 1 : 10, 42);
      await writeFile(resolve(runtime, name), bytes);
      files[name] = { path: name, sha256: createHash('sha256').update(bytes).digest('hex'), size_bytes: bytes.length };
    }
    const manifest = { schema_version: 1, runtime_id: 'test-runtime', pyodide: { files: [files['core.wasm']] },
      parselmouth: files['wheel.whl'], application: { ...files['application.zip'], source_revision: 'test-revision' },
      source: files['corresponding-source.tar.gz'], build_record: files['build-record.json'] };
    await writeFile(resolve(runtime, 'manifest.json'), JSON.stringify(manifest));
    await writeFile(resolve(runtime, 'SHA256SUMS'), (await inventory(runtime)).map(file => `${file.sha256}  ${file.path}\n`).join(''));
    const args = ['--app-dir', app, '--runtime-dir', runtime, '--docs-dir', docs, '--output', output];
    const assembled = command('assemble.mjs', args);
    assert.equal(assembled.status, 0, assembled.stderr);
    const release = JSON.parse(await readFile(resolve(output, 'release.json')));
    assert.equal(release.source.parts.length, 2);
    const shell = JSON.parse(await readFile(resolve(output, 'shell-manifest.json')));
    assert.equal(shell.files.find(file => file.path === '/release.json').sha256, await digest(resolve(output, 'release.json')));
    assert.equal(shell.files.find(file => file.path === '/docs/pitch.html').sha256, await digest(resolve(docs, 'pitch.html')));
    assert.match(await readFile(resolve(output, 'docs/index.html'), 'utf8'), /href="\/docs\/pitch"/);
    const sources = await readFile(resolve(output, 'sources.html'), 'utf8');
    const runtimeBase = release.runtimeManifestUrl.slice(0, -'/manifest.json'.length);
    for (const [href, content] of [[release.noticesUrl, 'notices'], [`${runtimeBase}/LICENSES/COPYING`, 'license'], ['/licenses/ajv-LICENSE.txt', 'ajv license']]) {
      assert.ok(sources.includes(`href="${href}"`), `sources.html links ${href}`);
      assert.equal(await readFile(resolve(output, href.slice(1)), 'utf8'), content);
    }
    const checked = command('check.mjs', ['--dir', output]);
    assert.equal(checked.status, 0, checked.stderr);
    assert.notEqual(command('assemble.mjs', args).status, 0, 'existing output must survive');
    await writeFile(resolve(runtime, 'wheel.whl'), 'tampered');
    const rejected = command('assemble.mjs', [...args.slice(0, -1), resolve(directory, 'tampered')]);
    assert.notEqual(rejected.status, 0);
    assert.match(rejected.stderr, /Runtime checksum mismatch/);
  } finally { await rm(directory, { recursive: true, force: true }); }
});
