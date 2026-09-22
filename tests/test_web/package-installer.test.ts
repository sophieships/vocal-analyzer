import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import test from 'node:test';
import { PackageDamagedError, PackageInstaller, type PackageEnvironment } from '../../web/app/packages/installer';
import { packageCache } from '../../web/app/packages/cache';
import { parseModelManifest, parseShellManifest, type ModelManifest } from '../../web/app/packages/manifest';
import { memoryCacheStorage } from './browser-cache-fixture';
import { readPackageFile } from '../../web/app/packages/files';

function environment(quota = 1_000_000): PackageEnvironment {
  const held = new Map<string, number>();
  return {
    origin: 'https://app.test', capabilities: new Set(['cache-storage', 'crypto-subtle', 'web-locks', 'webassembly', 'worker']),
    estimate: async () => ({ usage: 0, quota }),
    caches: memoryCacheStorage(),
    locks: {
      request: async (name: string, options: LockOptions, callback: (lock: Lock | null) => unknown) => {
        if (options.ifAvailable && held.has(name)) return callback(null);
        assert.ok(!held.has(name) || options.mode === 'shared', 'Test must not deadlock its own lease');
        held.set(name, (held.get(name) ?? 0) + 1);
        try { return await callback({ name, mode: options.mode ?? 'exclusive' }); }
        finally {
          const count = (held.get(name) ?? 1) - 1;
          if (count) held.set(name, count); else held.delete(name);
        }
      },
    } as unknown as LockManager,
  };
}

const contents = new TextEncoder().encode('verified model bytes');
const manifest: ModelManifest = {
  schema_version: 1, kind: 'model', package_id: 'voice-model', version: '1',
  versions: { model: '1' }, required_capabilities: ['webassembly'],
  assets: [{ path: 'model.bin', sha256: createHash('sha256').update(contents).digest('hex'), size_bytes: contents.byteLength }],
};
const remote = 'https://app.test/models/manifest.json';

function server(t: { after(fn: () => void): void }, model = manifest, payload = contents) {
  const original = globalThis.fetch;
  globalThis.fetch = async input => String(input).endsWith('manifest.json')
    ? new Response(JSON.stringify(model)) : new Response(payload);
  t.after(() => { globalThis.fetch = original; });
}

test('verified install is readable offline and removal preserves unrelated user storage', async t => {
  server(t);
  const env = environment();
  await env.caches.open('user-session-sentinel');
  const installer = new PackageInstaller(env);
  const progress: string[] = [];
  const installed = await installer.install(remote, { onProgress: item => progress.push(item.state) });
  assert.equal(installed.id, 'voice-model@1');
  assert.equal(progress.at(-1), 'installed');
  globalThis.fetch = async () => { throw new Error('Airplane mode'); };
  const lease = await installer.acquire(installed.id);
  assert.deepEqual(await lease.readAsset('model.bin'), contents);
  globalThis.fetch = async input => String(input).endsWith('manifest.json')
    ? new Response(JSON.stringify(manifest)) : new Response(contents);
  assert.equal((await installer.install(remote)).id, installed.id);
  await assert.rejects(installer.remove(installed.id), /in use/);
  lease.release();
  await new Promise(resolve => setImmediate(resolve));
  await installer.remove(installed.id);
  assert.equal(await installer.status(installed.id), null);
  assert.equal(await env.caches.has('user-session-sentinel'), true);
});

test('pinned installed manifests can be reused after an offline reload', async t => {
  server(t);
  const installer = new PackageInstaller(environment());
  const options = { packageId: 'voice-model@1', expectedManifestSha256: createHash('sha256').update(JSON.stringify(manifest)).digest('hex') };
  await assert.rejects(installer.install(remote, { ...options, packageId: 'unexpected@1' }), /identity/);
  await installer.install(remote, options);
  globalThis.fetch = async () => { throw new Error('Airplane mode'); };
  assert.equal((await installer.install(remote, options)).id, options.packageId);
  // A release naming other manifest bytes needs a download, and a failed one keeps the package.
  await assert.rejects(installer.install(remote, { ...options, expectedManifestSha256: '0'.repeat(64) }), /Airplane mode/);
  server(t);
  await assert.rejects(installer.install(remote, { ...options, expectedManifestSha256: '0'.repeat(64) }), /integrity/);
  assert.equal((await installer.status(options.packageId))?.manifestSha256, options.expectedManifestSha256);
});

test('corrupt and interrupted downloads never publish an installed package', async t => {
  server(t, manifest, new Uint8Array(contents.length));
  const installer = new PackageInstaller(environment());
  await assert.rejects(installer.install(remote, { expectedManifestSha256: '0'.repeat(64) }), /integrity/);
  assert.equal(await installer.status('voice-model@1'), null);
  await assert.rejects(installer.install(remote), /integrity/);
  assert.equal(await installer.status('voice-model@1'), null);
  globalThis.fetch = async input => String(input).endsWith('manifest.json')
    ? new Response(JSON.stringify(manifest)) : new Response(contents);
  const abort = new AbortController();
  await assert.rejects(installer.install(remote, { signal: abort.signal, onProgress: progress => {
    if (progress.receivedBytes) abort.abort();
  } }), { name: 'AbortError' });
  assert.equal(await installer.status('voice-model@1'), null);
  await installer.install(remote);
  assert.ok(await installer.status('voice-model@1'));
});

test('corrupted cache is detected and a retry repairs the package', async t => {
  server(t);
  const env = environment();
  const installer = new PackageInstaller(env);
  const installed = await installer.install(remote);
  const cache = await env.caches.open(packageCache(installed.id));
  await cache.put(new URL('model.bin', installed.manifestUrl), new Response('corruption'));
  await assert.rejects(installer.status(installed.id), PackageDamagedError);
  await assert.rejects(installer.acquire(installed.id), PackageDamagedError);
  assert.deepEqual((await installer.list()).map(entry => [entry.id, entry instanceof PackageDamagedError]), [[installed.id, true]]);
  await installer.install(remote);
  const lease = await installer.acquire(installed.id);
  assert.deepEqual(await lease.readAsset('model.bin'), contents);
  lease.release();
});

test('quota failure and failed upgrade preserve the previous installed version', async t => {
  server(t);
  const env = environment();
  const installer = new PackageInstaller(env);
  await installer.install(remote);
  env.estimate = async () => ({ usage: 10, quota: 10 });
  globalThis.fetch = async input => String(input).endsWith('manifest.json')
    ? new Response(JSON.stringify({ ...manifest, version: '2' })) : new Response(contents);
  await assert.rejects(installer.install(remote), { name: 'QuotaExceededError' });
  assert.ok(await installer.status('voice-model@1'));
  assert.equal(await installer.status('voice-model@2'), null);
});

test('an immutable package identity rejects different contents', async t => {
  server(t);
  const installer = new PackageInstaller(environment());
  await installer.install(remote);
  globalThis.fetch = async () => new Response(JSON.stringify({ ...manifest, versions: { model: 'changed' } }));
  await assert.rejects(installer.install(remote), /different contents/);
  assert.ok(await installer.status('voice-model@1'));
});

function runtimeManifest(id: string, application: string) {
  const file = (path: string, value: string) => ({ path, size_bytes: Buffer.byteLength(value), sha256: createHash('sha256').update(value).digest('hex') });
  const files: Record<string, string> = { 'pyodide/pyodide.asm.wasm': 'wasm', 'wheel.whl': 'wheel', 'application.zip': application };
  const value = {
    schema_version: 1, runtime_id: id, versions: { pyodide: '1' },
    pyodide: { index_url: 'pyodide/', files: [file('pyodide/pyodide.asm.wasm', 'wasm')] }, parselmouth: file('wheel.whl', 'wheel'),
    application: { ...file('application.zip', application), source_revision: 'revision', worker_protocol_version: 1 },
    source: file('source.tar.gz', 'source'), build_record: file('build-record.json', '{}'),
  };
  const bytes = JSON.stringify(value);
  return { bytes, files, sha256: createHash('sha256').update(bytes).digest('hex'), url: `https://app.test/runtime/${id}-${application}/manifest.json` };
}

function serveRuntimes(t: { after(fn: () => void): void }, ...runtimes: ReturnType<typeof runtimeManifest>[]) {
  const original = globalThis.fetch;
  globalThis.fetch = async input => {
    const url = String(input);
    const runtime = runtimes.find(item => url.startsWith(item.url.replace('manifest.json', '')))!;
    return new Response(url === runtime.url ? runtime.bytes : runtime.files[url.slice(runtime.url.length - 'manifest.json'.length)]);
  };
  t.after(() => { globalThis.fetch = original; });
}

test('a release replaces an installed runtime that reused its identity with other contents', async t => {
  const previous = runtimeManifest('runtime', 'first');
  const current = runtimeManifest('runtime', 'second');
  serveRuntimes(t, previous, current);
  const installer = new PackageInstaller(environment());
  await installer.install(previous.url, { packageId: 'runtime', expectedManifestSha256: previous.sha256 });
  const replaced = await installer.install(current.url, { packageId: 'runtime', expectedManifestSha256: current.sha256 });
  assert.equal(replaced.manifestSha256, current.sha256);
  const lease = await installer.acquire('runtime');
  assert.deepEqual(new TextDecoder().decode(await lease.readAsset('application.zip')), 'second');
  lease.release();
});

test('old runtimes are removed once unused; the current runtime and models stay', async t => {
  const old = runtimeManifest('runtime-old', 'old');
  const held = runtimeManifest('runtime-held', 'held');
  const current = runtimeManifest('runtime-current', 'current');
  serveRuntimes(t, old, held, current);
  const installer = new PackageInstaller(environment());
  for (const runtime of [old, held, current]) await installer.install(runtime.url);
  globalThis.fetch = async input => String(input).endsWith('manifest.json') ? new Response(JSON.stringify(manifest)) : new Response(contents);
  await installer.install(remote);
  const lease = await installer.acquire('runtime-held');
  assert.deepEqual(await installer.removeUnusedRuntimes('runtime-current'), ['runtime-old']);
  lease.release();
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(await installer.removeUnusedRuntimes('runtime-current'), ['runtime-held']);
  assert.deepEqual((await installer.list()).map(entry => entry.id).sort(), ['runtime-current', 'voice-model@1']);
});

test('manifest validation rejects unsafe paths and allocation sizes', () => {
  assert.throws(() => parseModelManifest({ ...manifest, assets: [{ ...manifest.assets[0], path: '../outside' }] }), /path/);
  assert.throws(() => parseModelManifest({ ...manifest, assets: [{ ...manifest.assets[0], size_bytes: Infinity }] }), /size/);
  assert.throws(() => parseShellManifest({ version: 'a'.repeat(64), files: [{ ...manifest.assets[0], path: '/app.js', size_bytes: -1 }] }), /size/);
});

test('sharded model files validate declared pieces and whole-file integrity', async () => {
  const half = Math.floor(contents.length / 2);
  const parts = [contents.slice(0, half), contents.slice(half)];
  const assets = parts.map((part, index) => ({ path: `model.part${index}`, size_bytes: part.length, sha256: createHash('sha256').update(part).digest('hex') }));
  const packageManifest = parseModelManifest({ ...manifest, assets, files: [{ ...manifest.assets[0], parts: assets.map(item => item.path) }] });
  const lease = { manifest: packageManifest, readAsset: async (path: string) => parts[assets.findIndex(item => item.path === path)]! };
  assert.deepEqual(await readPackageFile(lease, 'model.bin'), contents);
  assert.throws(() => parseModelManifest({ ...packageManifest, files: [{ ...packageManifest.files![0], parts: ['undeclared'] }] }), /undeclared/);
  await assert.rejects(readPackageFile({ ...lease, manifest: { ...packageManifest, files: [{ ...packageManifest.files![0]!, sha256: '0'.repeat(64) }] } }, 'model.bin'), /integrity/);
});
