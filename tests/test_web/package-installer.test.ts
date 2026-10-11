import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import test, { type TestContext } from 'node:test';
import { PackageDamagedError, PackageInstaller, type PackageEnvironment } from '../../web/app/packages/installer';
import { packageCache } from '../../web/app/packages/cache';
import { parseModelManifest, parseShellManifest, type ModelManifest } from '../../web/app/packages/manifest';
import { memoryCacheStorage } from './browser-cache-fixture';
import { memoryLocks } from './web-locks-fixture';
import { readPackageFile } from '../../web/app/packages/files';

function environment(quota = 1_000_000, shared: Partial<PackageEnvironment> = {}): PackageEnvironment {
  return {
    origin: 'https://app.test', capabilities: new Set(['cache-storage', 'crypto-subtle', 'web-locks', 'webassembly', 'worker']),
    estimate: async () => ({ usage: 0, quota }),
    caches: memoryCacheStorage(),
    locks: memoryLocks(),
    channel: null,
    ...shared,
  };
}

/** Counts the bytes passed to SHA-256 from now on. */
function hashedBytes(t: TestContext): () => number {
  let total = 0;
  const digest = crypto.subtle.digest.bind(crypto.subtle);
  t.mock.method(crypto.subtle, 'digest', (algorithm: AlgorithmIdentifier, data: BufferSource) => {
    total += data.byteLength;
    return digest(algorithm, data);
  });
  return () => total;
}

/** Resolves once `channel` has delivered its next message to the listeners added before this call. */
function delivered(channel: BroadcastChannel): Promise<void> {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('No package change arrived')), 5000);
    channel.addEventListener('message', () => { clearTimeout(timer); resolve(); }, { once: true });
  });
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

test('the download size comes from the manifest alone, and is 0 once the package is installed', async t => {
  server(t);
  const requested: string[] = [];
  const serve = globalThis.fetch;
  globalThis.fetch = async (input, init) => { requested.push(new URL(String(input)).pathname); return serve(input, init); };
  const installer = new PackageInstaller(environment());
  const options = { packageId: 'voice-model@1' };
  assert.equal(await installer.downloadSize(remote, options), contents.byteLength);
  assert.deepEqual(requested, ['/models/manifest.json']);
  await installer.install(remote, options);
  requested.length = 0;
  assert.equal(await installer.downloadSize(remote, options), 0);
  assert.deepEqual(requested, []);
});

test('a page hashes an installed package once; its later acquires compare the manifest only', async t => {
  server(t);
  const env = environment();
  const { id } = await new PackageInstaller(env).install(remote);
  const page = new PackageInstaller(env);
  const hashed = hashedBytes(t);
  (await page.acquire(id)).release();
  const first = hashed();
  assert.ok(first >= contents.byteLength);
  const lease = await page.acquire(id);
  assert.equal(hashed(), first);
  assert.deepEqual(await lease.readAsset('model.bin'), contents);
  assert.equal(hashed(), first + contents.byteLength);
  lease.release();
});

test('an installation, removal or damage in another tab makes this tab verify the package again', async t => {
  server(t);
  const name = crypto.randomUUID();
  const [here, there] = [new BroadcastChannel(name), new BroadcastChannel(name)];
  t.after(() => { here.close(); there.close(); });
  const storage = { caches: memoryCacheStorage(), locks: memoryLocks() };
  const page = new PackageInstaller(environment(undefined, { ...storage, channel: here }));
  const other = new PackageInstaller(environment(undefined, { ...storage, channel: there }));
  let change = delivered(here);
  const { id, manifestUrl } = await other.install(remote);
  await change;
  const hashed = hashedBytes(t);
  assert.ok(await page.status(id));
  const verified = hashed();
  assert.ok(await page.status(id));
  assert.equal(hashed(), verified);

  change = delivered(here);
  await other.remove(id);
  await change;
  change = delivered(here);
  await other.install(remote);
  await change;
  assert.ok(await page.status(id));
  assert.ok(hashed() >= verified + contents.byteLength);

  const cache = await storage.caches.open(packageCache(id));
  await cache.put(new URL('model.bin', manifestUrl), new Response(new Uint8Array(contents.byteLength)));
  const lease = await other.acquire(id);
  change = delivered(here);
  await assert.rejects(lease.readAsset('model.bin'), PackageDamagedError);
  await change;
  lease.release();
  await assert.rejects(page.status(id), PackageDamagedError);
});

test('after a worker rejects a package this page verified, the next acquire finds the damage', async t => {
  server(t);
  const env = environment();
  const installer = new PackageInstaller(env);
  const installed = await installer.install(remote);
  (await installer.acquire(installed.id)).release();
  const cache = await env.caches.open(packageCache(installed.id));
  await cache.put(new URL('model.bin', installed.manifestUrl), new Response(new Uint8Array(contents.byteLength)));
  (await installer.acquire(installed.id)).release();
  installer.changed(installed.id);
  await assert.rejects(installer.acquire(installed.id), PackageDamagedError);
  await installer.install(remote);
  const lease = await installer.acquire(installed.id);
  assert.deepEqual(await lease.readAsset('model.bin'), contents);
  lease.release();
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

test('corrupted cache is detected on the next page and a retry repairs the package', async t => {
  server(t);
  const env = environment();
  const installed = await new PackageInstaller(env).install(remote);
  const cache = await env.caches.open(packageCache(installed.id));
  await cache.put(new URL('model.bin', installed.manifestUrl), new Response('corruption'));
  const installer = new PackageInstaller(env);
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
  assert.equal(await env.caches.has(packageCache('voice-model@2')), false);
});

/** A model package of four assets named a1.bin to a4.bin, each holding its own name. */
function fourAssetModel(prefix = 'a') {
  const files = Object.fromEntries([1, 2, 3, 4].map(index => [`${prefix}${index}.bin`, new TextEncoder().encode(`${prefix}${index} bytes`)]));
  const model: ModelManifest = { ...manifest, assets: Object.entries(files).map(([path, data]) => ({
    path, size_bytes: data.byteLength, sha256: createHash('sha256').update(data).digest('hex'),
  })) };
  return { model, files, sha256: createHash('sha256').update(JSON.stringify(model)).digest('hex') };
}

/** Serves `model`, records the asset paths it is asked for, and fails the requests `fails` names. */
function serveModel(t: { after(fn: () => void): void }, model: ModelManifest, files: Record<string, Uint8Array>) {
  const original = globalThis.fetch;
  const fetched: string[] = [];
  const fails = new Set<string>();
  globalThis.fetch = async input => {
    const path = new URL(String(input)).pathname.split('/').at(-1)!;
    if (path === 'manifest.json') return new Response(JSON.stringify(model));
    fetched.push(path);
    if (fails.has(path)) throw new TypeError('Network connection lost');
    return new Response(files[path]);
  };
  t.after(() => { globalThis.fetch = original; });
  return { fetched, fails };
}

test('a retry after a failed download fetches only the assets that were not stored', async t => {
  const { model, files } = fourAssetModel();
  const served = serveModel(t, model, files);
  const installer = new PackageInstaller(environment());
  served.fails.add('a3.bin');
  await assert.rejects(installer.install(remote), /Network connection lost/);
  assert.equal(await installer.status('voice-model@1'), null);
  assert.deepEqual(served.fetched, ['a1.bin', 'a2.bin', 'a3.bin']);
  // a1 and a2 hold 8 bytes each and are stored, so 16 of the 32 bytes remain to download.
  assert.equal(await installer.downloadSize(remote), 16);

  served.fails.clear();
  served.fetched.length = 0;
  const received: number[] = [];
  await installer.install(remote, { onProgress: progress => received.push(progress.receivedBytes) });
  assert.deepEqual(served.fetched, ['a3.bin', 'a4.bin']);
  // a1 and a2 hold 8 bytes each, so the resumed download starts at 16 of 32 bytes.
  assert.equal(received[0], 16);
  const lease = await installer.acquire('voice-model@1');
  for (const path of ['a1.bin', 'a2.bin', 'a3.bin', 'a4.bin']) assert.equal(new TextDecoder().decode(await lease.readAsset(path)), `${path.slice(0, 2)} bytes`);
  lease.release();
});

test('a retry downloads a stored asset again when it no longer verifies', async t => {
  const { model, files } = fourAssetModel();
  const served = serveModel(t, model, files);
  const env = environment();
  const installer = new PackageInstaller(env);
  served.fails.add('a3.bin');
  await assert.rejects(installer.install(remote), /Network connection lost/);
  const cache = await env.caches.open(packageCache('voice-model@1'));
  await cache.put('https://app.test/runtime-packages/voice-model%401/a1.bin', new Response('a9 bytes'));

  served.fails.clear();
  served.fetched.length = 0;
  await installer.install(remote);
  assert.deepEqual(served.fetched, ['a1.bin', 'a3.bin', 'a4.bin']);
  const lease = await installer.acquire('voice-model@1');
  assert.equal(new TextDecoder().decode(await lease.readAsset('a1.bin')), 'a1 bytes');
  lease.release();
});

test('a cancelled download, or a release with another manifest, starts again from nothing', async t => {
  const first = fourAssetModel('a');
  const served = serveModel(t, first.model, first.files);
  const env = environment();
  const installer = new PackageInstaller(env);
  served.fails.add('a3.bin');
  await assert.rejects(installer.install(remote, { packageId: 'voice-model@1', expectedManifestSha256: first.sha256 }), /Network connection lost/);

  const second = fourAssetModel('b');
  const next = serveModel(t, second.model, second.files);
  await installer.install(remote, { packageId: 'voice-model@1', expectedManifestSha256: second.sha256 });
  assert.deepEqual(next.fetched, ['b1.bin', 'b2.bin', 'b3.bin', 'b4.bin']);
  const cache = await env.caches.open(packageCache('voice-model@1'));
  assert.equal(await cache.match('https://app.test/runtime-packages/voice-model%401/a1.bin'), undefined);

  await installer.remove('voice-model@1');
  const third = serveModel(t, first.model, first.files);
  const abort = new AbortController();
  await assert.rejects(installer.install(remote, { signal: abort.signal, onProgress: progress => {
    if (progress.receivedBytes >= 16) abort.abort();
  } }), { name: 'AbortError' });
  assert.equal(await env.caches.has(packageCache('voice-model@1')), false);
  third.fetched.length = 0;
  await installer.install(remote);
  assert.deepEqual(third.fetched, ['a1.bin', 'a2.bin', 'a3.bin', 'a4.bin']);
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

test('removing unused runtimes also removes a failed download of another runtime, and leaves models', async t => {
  const failed = runtimeManifest('runtime-failed', 'failed');
  const current = runtimeManifest('runtime-current', 'current');
  serveRuntimes(t, failed, current);
  const serve = globalThis.fetch;
  globalThis.fetch = async (input, init) => {
    if (String(input).endsWith('/runtime-failed-failed/application.zip')) throw new TypeError('Network connection lost');
    return serve(input, init);
  };
  const env = environment();
  const installer = new PackageInstaller(env);
  await assert.rejects(installer.install(failed.url), /Network connection lost/);
  assert.equal(await env.caches.has(packageCache('runtime-failed')), true);
  await installer.install(current.url);
  const model = fourAssetModel();
  const served = serveModel(t, model.model, model.files);
  served.fails.add('a3.bin');
  await assert.rejects(installer.install(remote), /Network connection lost/);

  assert.deepEqual(await installer.removeUnusedRuntimes('runtime-current'), ['runtime-failed']);
  assert.equal(await env.caches.has(packageCache('runtime-failed')), false);
  assert.equal(await env.caches.has(packageCache('runtime-current')), true);
  assert.equal(await env.caches.has(packageCache('voice-model@1')), true);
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
