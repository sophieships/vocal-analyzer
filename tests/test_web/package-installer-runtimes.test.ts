// The package installer with acoustic runtimes: a release that replaces its runtime, an update that
// copies the unchanged files of a stored runtime, and the removal of runtimes no release uses.
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import test from 'node:test';
import { PackageInstaller } from '../../web/app/packages/installer';
import { packageCache } from '../../web/app/packages/cache';
import {
  contents,
  environment,
  fourAssetModel,
  manifest,
  remote,
  serveModel,
} from './package-installer-fixture';

function runtimeManifest(id: string, application: string) {
  const file = (path: string, value: string) => ({
    path,
    size_bytes: Buffer.byteLength(value),
    sha256: createHash('sha256').update(value).digest('hex'),
  });
  const files: Record<string, string> = {
    'pyodide/pyodide.asm.wasm': 'wasm',
    'wheel.whl': 'wheel',
    'application.zip': application,
  };
  const value = {
    schema_version: 1,
    runtime_id: id,
    versions: { pyodide: '1' },
    pyodide: { index_url: 'pyodide/', files: [file('pyodide/pyodide.asm.wasm', 'wasm')] },
    parselmouth: file('wheel.whl', 'wheel'),
    application: {
      ...file('application.zip', application),
      source_revision: 'revision',
      worker_protocol_version: 1,
    },
    source: file('source.tar.gz', 'source'),
    build_record: file('build-record.json', '{}'),
  };
  const bytes = JSON.stringify(value);
  return {
    bytes,
    files,
    sha256: createHash('sha256').update(bytes).digest('hex'),
    url: `https://app.test/runtime/${id}-${application}/manifest.json`,
  };
}

function serveRuntimes(
  t: { after(fn: () => void): void },
  ...runtimes: ReturnType<typeof runtimeManifest>[]
) {
  const original = globalThis.fetch;
  globalThis.fetch = async (input) => {
    const url = String(input);
    const runtime = runtimes.find((item) => url.startsWith(item.url.replace('manifest.json', '')))!;
    return new Response(
      url === runtime.url
        ? runtime.bytes
        : runtime.files[url.slice(runtime.url.length - 'manifest.json'.length)]
    );
  };
  t.after(() => {
    globalThis.fetch = original;
  });
}

test('a release replaces an installed runtime that reused its identity with other contents', async (t) => {
  const previous = runtimeManifest('runtime', 'first');
  const current = runtimeManifest('runtime', 'second');
  serveRuntimes(t, previous, current);
  const installer = new PackageInstaller(environment());
  await installer.install(previous.url, {
    packageId: 'runtime',
    expectedManifestSha256: previous.sha256,
  });
  const replaced = await installer.install(current.url, {
    packageId: 'runtime',
    expectedManifestSha256: current.sha256,
  });
  assert.equal(replaced.manifestSha256, current.sha256);
  const lease = await installer.acquire('runtime');
  assert.deepEqual(new TextDecoder().decode(await lease.readAsset('application.zip')), 'second');
  lease.release();
});

test('old runtimes are removed once unused; the current runtime and models stay', async (t) => {
  const old = runtimeManifest('runtime-old', 'old');
  const held = runtimeManifest('runtime-held', 'held');
  const current = runtimeManifest('runtime-current', 'current');
  serveRuntimes(t, old, held, current);
  const installer = new PackageInstaller(environment());
  for (const runtime of [old, held, current]) await installer.install(runtime.url);
  globalThis.fetch = async (input) =>
    String(input).endsWith('manifest.json')
      ? new Response(JSON.stringify(manifest))
      : new Response(contents);
  await installer.install(remote);
  const lease = await installer.acquire('runtime-held');
  assert.deepEqual(await installer.removeUnusedRuntimes('runtime-current'), ['runtime-old']);
  lease.release();
  await new Promise((resolve) => setImmediate(resolve));
  assert.deepEqual(await installer.removeUnusedRuntimes('runtime-current'), ['runtime-held']);
  assert.deepEqual((await installer.list()).map((entry) => entry.id).sort(), [
    'runtime-current',
    'voice-model@1',
  ]);
});

/** Records the path of every request from now on. */
function requestedPaths(t: { after(fn: () => void): void }): string[] {
  const paths: string[] = [];
  const serve = globalThis.fetch;
  globalThis.fetch = async (input, init) => {
    paths.push(new URL(String(input)).pathname);
    return serve(input, init);
  };
  t.after(() => {
    globalThis.fetch = serve;
  });
  return paths;
}

test('a runtime update copies the files another stored runtime holds and downloads only the changed ones', async (t) => {
  const earlier = runtimeManifest('runtime-earlier', 'first');
  const update = runtimeManifest('runtime-update', 'second');
  serveRuntimes(t, earlier, update);
  const installer = new PackageInstaller(environment());
  await installer.install(earlier.url);
  const requested = requestedPaths(t);
  assert.equal(await installer.downloadSize(update.url), 6);
  await installer.install(update.url);
  assert.deepEqual(
    requested.filter((path) => !path.endsWith('manifest.json')),
    ['/runtime/runtime-update-second/application.zip']
  );
  await installer.remove('runtime-earlier');
  const lease = await installer.acquire('runtime-update');
  const text = async (path: string) => new TextDecoder().decode(await lease.readAsset(path));
  assert.deepEqual(
    [
      await text('pyodide/pyodide.asm.wasm'),
      await text('wheel.whl'),
      await text('application.zip'),
    ],
    ['wasm', 'wheel', 'second']
  );
  lease.release();
});

test('a runtime update downloads a file whose stored copy no longer verifies', async (t) => {
  const earlier = runtimeManifest('runtime-earlier', 'first');
  const update = runtimeManifest('runtime-update', 'second');
  serveRuntimes(t, earlier, update);
  const env = environment();
  const installer = new PackageInstaller(env);
  const { manifestUrl } = await installer.install(earlier.url);
  const cache = await env.caches.open(packageCache('runtime-earlier'));
  await cache.put(new URL('pyodide/pyodide.asm.wasm', manifestUrl), new Response('WASM'));
  const requested = requestedPaths(t);
  assert.equal(await installer.downloadSize(update.url), 10);
  await installer.install(update.url);
  assert.deepEqual(
    requested.filter((path) => !path.endsWith('manifest.json')),
    [
      '/runtime/runtime-update-second/pyodide/pyodide.asm.wasm',
      '/runtime/runtime-update-second/application.zip',
    ]
  );
});

test('another runtime counts as stored once it finished installing, and a partial download or a model package does not', async (t) => {
  const earlier = runtimeManifest('runtime-earlier', 'first');
  const update = runtimeManifest('runtime-update', 'second');
  serveRuntimes(t, earlier, update);
  const serve = globalThis.fetch;
  let offline = true;
  globalThis.fetch = async (input, init) => {
    if (offline && String(input).endsWith('/runtime-earlier-first/application.zip'))
      throw new TypeError('Network connection lost');
    return serve(input, init);
  };
  const installer = new PackageInstaller(environment());
  await installer.install(update.url);
  assert.equal(await installer.storesOtherRuntime('runtime-update'), false);
  await assert.rejects(installer.install(earlier.url), /Network connection lost/);
  assert.equal(await installer.storesOtherRuntime('runtime-update'), false);
  offline = false;
  await installer.install(earlier.url);
  assert.equal(await installer.storesOtherRuntime('runtime-update'), true);
  await installer.remove('runtime-earlier');
  globalThis.fetch = async (input) =>
    String(input).endsWith('manifest.json')
      ? new Response(JSON.stringify(manifest))
      : new Response(contents);
  await installer.install(remote);
  assert.equal(await installer.storesOtherRuntime('runtime-update'), false);
  assert.equal(await installer.storesOtherRuntime('runtime-earlier'), true);
});

test('an update reports progress in downloaded bytes, leaving out the files it copied', async (t) => {
  const earlier = runtimeManifest('runtime-earlier', 'first');
  const update = runtimeManifest('runtime-update', 'second');
  serveRuntimes(t, earlier, update);
  const installer = new PackageInstaller(environment());
  await installer.install(earlier.url);
  const reported: string[] = [];
  await installer.install(update.url, {
    onProgress: (item) => reported.push(`${item.state} ${item.receivedBytes}/${item.totalBytes}`),
  });
  assert.equal(reported[0], 'downloading 0/6');
  assert.equal(reported.at(-1), 'installed 6/6');
});

test('removing unused runtimes also removes a failed download of another runtime, and leaves models', async (t) => {
  const failed = runtimeManifest('runtime-failed', 'failed');
  const current = runtimeManifest('runtime-current', 'current');
  serveRuntimes(t, failed, current);
  const serve = globalThis.fetch;
  globalThis.fetch = async (input, init) => {
    if (String(input).endsWith('/runtime-failed-failed/application.zip'))
      throw new TypeError('Network connection lost');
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
