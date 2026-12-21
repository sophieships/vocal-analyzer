import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { createReadStream } from 'node:fs';
import { mkdir, writeFile } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { parseArgs } from 'node:util';
import { ACOUSTIC_WORKERS, SPEAKER_WORKERS } from './headers.mjs';
import { checkWorkerEvidence } from './worker-evidence.mjs';
import {
  checkLimits,
  inventory,
  localPath,
  readJson,
  shellVersion,
  verifyFile,
} from './release.mjs';

const { values } = parseArgs({
  options: {
    dir: { type: 'string' },
    url: { type: 'string' },
    save: { type: 'string' },
    evidence: { type: 'string' },
    commit: { type: 'string' },
  },
});
if (Boolean(values.dir) === Boolean(values.url))
  throw new Error('Choose --dir RELEASE_DIRECTORY or --url ORIGIN [--save NEW_DIRECTORY]');
if (values.save && !values.url) throw new Error('--save copies a deployment; use it with --url');
const root = values.dir && resolve(values.dir);
// --save writes the verified files of the deployment to a new directory, which the next
// release assembles with --previous-release. Pages does not serve _headers, so it is not copied.
const save = values.save && resolve(values.save);
if (save) await mkdir(save); // An existing directory is never overwritten.
const origin = values.url && new URL(values.url);
const localPreview =
  origin?.protocol === 'http:' && ['localhost', '127.0.0.1', '[::1]'].includes(origin.hostname);
if (
  origin &&
  ((!localPreview && origin.protocol !== 'https:') ||
    origin.pathname !== '/' ||
    origin.search ||
    origin.hash)
) {
  throw new Error('Deployment URL must be an HTTPS origin or a loopback HTTP preview');
}
async function response(path) {
  const result = await fetch(new URL(path, origin), {
    cache: 'no-store',
    redirect: 'follow',
  });
  assert.equal(result.status, 200, `${path}: HTTP ${result.status}`);
  assert.equal(new URL(result.url).origin, origin.origin, `${path}: unexpected external redirect`);
  assert.equal(result.headers.get('cross-origin-opener-policy'), 'same-origin', `${path}: COOP`);
  assert.equal(result.headers.get('cross-origin-embedder-policy'), 'require-corp', `${path}: COEP`);
  assert.equal(result.headers.get('cross-origin-resource-policy'), 'same-origin', `${path}: CORP`);
  assert.equal(result.headers.get('x-content-type-options'), 'nosniff', `${path}: nosniff`);
  const mediaType = result.headers.get('content-type') || '';
  if (path.endsWith('.wasm')) assert.match(mediaType, /^application\/wasm/);
  if (/\.m?js$/.test(path)) assert.match(mediaType, /^(text|application)\/javascript/);
  if (path.endsWith('.css')) assert.match(mediaType, /^text\/css/);
  if (path.endsWith('.json')) assert.match(mediaType, /^application\/(json|manifest\+json)/);
  if (path.endsWith('.woff2')) assert.match(mediaType, /^font\/woff2/);
  if (/^\/(runtime|sources|models|assets)\//.test(path))
    assert.match(result.headers.get('cache-control') || '', /immutable/);
  if (
    [
      '/',
      '/release.json',
      '/sw.js',
      '/package-service-worker.js',
      '/shell-manifest.json',
      '/delivery.json',
    ].includes(path)
  )
    assert.match(result.headers.get('cache-control') || '', /no-cache/);
  return result;
}
async function json(path) {
  return root ? readJson(localPath(root, path.slice(1))) : (await response(path)).json();
}
const release = await json('/release.json');
const delivery = await json('/delivery.json');
assert.equal(release.schema_version, 1);
assert.equal(delivery.schema_version, 1);
assert.equal(release.releaseId, delivery.releaseId);
checkLimits(delivery.files);
if (values.evidence !== undefined || values.commit !== undefined) {
  assert.ok(values.evidence && values.commit, 'Provide both --evidence DIRECTORY and --commit SHA');
  await checkWorkerEvidence(values.evidence, values.commit, release, delivery);
}
const shell = await json('/shell-manifest.json');
assert.equal(shell.version, shellVersion(shell.files), 'Shell version mismatch');
assert.ok(
  shell.files.some((file) => file.path === '/release.json'),
  'Shell must pin release.json'
);
assert.equal(
  shell.applicationMode,
  'browser',
  'Application was not built with VITE_APPLICATION_MODE=browser'
);
for (const file of shell.files) {
  const published = delivery.files.find((asset) => '/' + asset.path === file.path);
  assert.ok(published, 'Missing shell asset: ' + file.path);
  assert.equal(file.sha256, published.sha256, 'Shell asset hash: ' + file.path);
  assert.equal(file.size_bytes, published.size_bytes, 'Shell asset size: ' + file.path);
}
const manifest = await json(release.runtimeManifestUrl);
assert.equal(manifest.runtime_id, release.runtimeId);
const downloaded = [...manifest.pyodide.files, manifest.parselmouth, manifest.application];
// The first release was published before release.json gave transfer sizes, and it is still saved
// as the previous release of the one that follows it.
if (!(save && release.runtimeTransferBytes === undefined)) {
  assert.deepEqual(
    Object.keys(release.runtimeTransferBytes ?? {}).sort(),
    downloaded.map((asset) => asset.path).sort(),
    'Runtime transfer sizes name the downloaded files'
  );
  for (const asset of downloaded) {
    const sent = release.runtimeTransferBytes[asset.path];
    assert.ok(
      Number.isSafeInteger(sent) && sent >= 0 && sent <= asset.size_bytes,
      `Runtime transfer size: ${asset.path}`
    );
  }
}
assert.equal(manifest.application.source_revision, release.applicationSourceRevision);
assert.equal(manifest.source.sha256, release.source.sha256);
assert.equal(manifest.source.size_bytes, release.source.size_bytes);
assert.equal(
  release.runtimeManifestSha256,
  delivery.files.find((file) => `/${file.path}` === release.runtimeManifestUrl)?.sha256
);
if (release.speakerPackage) {
  const { packageId, manifestUrl, manifestSha256, downloadBytes } = release.speakerPackage;
  assert.equal(
    manifestUrl,
    `/models/${manifestSha256}/manifest.json`,
    'Speaker package manifest URL'
  );
  assert.equal(
    delivery.files.find((file) => `/${file.path}` === manifestUrl)?.sha256,
    manifestSha256,
    'Speaker package manifest hash'
  );
  const speaker = await json(manifestUrl);
  assert.equal(`${speaker.package_id}@${speaker.version}`, packageId, 'Speaker package identity');
  assert.equal(
    speaker.assets.reduce((sum, asset) => sum + asset.size_bytes, 0),
    downloadBytes,
    'Speaker package download size'
  );
  for (const asset of speaker.assets) {
    const published = delivery.files.find(
      (file) => file.path === `models/${manifestSha256}/${asset.path}`
    );
    assert.ok(published, `Missing speaker package asset: ${asset.path}`);
    assert.equal(published.sha256, asset.sha256, `Speaker package asset hash: ${asset.path}`);
    assert.equal(
      published.size_bytes,
      asset.size_bytes,
      `Speaker package asset size: ${asset.path}`
    );
  }
}
if (root) {
  const actual = await inventory(root);
  checkLimits(actual);
  assert.deepEqual(
    actual.filter((file) => file.path !== 'delivery.json'),
    delivery.files,
    'Release inventory differs'
  );
} else {
  const entry = await response('/');
  const csp = entry.headers.get('content-security-policy') || '';
  assert.match(csp, /script-src 'self' 'wasm-unsafe-eval';/);
  assert.match(csp, /connect-src 'self';/);
  assert.match(entry.headers.get('content-type') || '', /^text\/html/);
  await entry.body.cancel();
  const workers = (dir) => delivery.files.filter((file) => file.path.startsWith(dir + '/'));
  const acousticWorkers = workers(ACOUSTIC_WORKERS);
  const pyodideWorkers = workers('assets/pyodide-worker');
  // Only the predecessor copied for open tabs can use the Pyodide worker policy.
  if (pyodideWorkers.length) {
    assert.ok(save && !values.evidence && !acousticWorkers.length, 'Unexpected Pyodide worker');
  } else {
    assert.ok(acousticWorkers.length, 'Release has no acoustic worker');
  }
  const speakerWorkers = workers(SPEAKER_WORKERS);
  assert.ok(speakerWorkers.length, 'Release has no speaker worker');
  for (const [file, scriptPolicy, name] of [
    ...acousticWorkers.map((file) => [file, "script-src 'self' 'wasm-unsafe-eval';", 'Acoustic']),
    ...pyodideWorkers.map((file) => [
      file,
      "script-src 'self' blob: 'unsafe-eval' 'wasm-unsafe-eval';",
      'Pyodide',
    ]),
    ...speakerWorkers.map((file) => [
      file,
      "script-src 'self' blob: 'wasm-unsafe-eval';",
      'speaker',
    ]),
  ]) {
    const worker = await response(`/${file.path}`);
    const policy = worker.headers.get('content-security-policy') || '';
    assert.doesNotMatch(policy, /,/, `${file.path}: more than one Content-Security-Policy`);
    assert.ok(policy.includes(scriptPolicy), `${file.path}: ${name} worker policy`);
    await worker.body.cancel();
  }
  for (const path of ['/api/v1/sessions', '/no-such-page']) {
    const missing = await fetch(new URL(path, origin), {
      cache: 'no-store',
      redirect: 'manual',
    });
    assert.equal(
      missing.status,
      404,
      `${path}: unknown paths must return 404, not the application`
    );
    await missing.body?.cancel();
  }
}
for (const file of delivery.files) {
  if (root) await verifyFile(root, file);
  else if (file.path !== '_headers') {
    const result = await response(`/${file.path}`);
    const hash = createHash('sha256');
    const chunks = [];
    let size = 0;
    for await (const chunk of result.body) {
      hash.update(chunk);
      size += chunk.length;
      if (save) chunks.push(chunk);
    }
    assert.equal(size, file.size_bytes, `${file.path}: size mismatch`);
    assert.equal(hash.digest('hex'), file.sha256, `${file.path}: checksum mismatch`);
    if (save) {
      const path = localPath(save, file.path);
      await mkdir(dirname(path), { recursive: true });
      await writeFile(path, Buffer.concat(chunks));
    }
  }
}
const sourceHash = createHash('sha256');
let sourceBytes = 0;
for (const part of release.source.parts) {
  const expected = delivery.files.find((file) => `/${file.path}` === part.url);
  assert.ok(expected, `Source part missing: ${part.url}`);
  assert.equal(expected.sha256, part.sha256);
  assert.equal(expected.size_bytes, part.size_bytes);
  const chunks = root
    ? createReadStream(localPath(root, part.url.slice(1)))
    : (await response(part.url)).body;
  for await (const chunk of chunks) {
    sourceHash.update(chunk);
    sourceBytes += chunk.length;
  }
}
assert.equal(sourceHash.digest('hex'), release.source.sha256, 'Reconstructed source hash');
assert.equal(sourceBytes, release.source.size_bytes, 'Reconstructed source size');
console.log(
  `Verified ${delivery.files.length} assets and corresponding source for ${release.releaseId}`
);
