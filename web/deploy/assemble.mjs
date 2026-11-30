import { createHash } from 'node:crypto';
import { existsSync } from 'node:fs';
import { cp, mkdir, open, readFile, stat, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { parseArgs } from 'node:util';
import { brotliCompressSync, constants as zlib } from 'node:zlib';
import {
  checkLimits,
  digest,
  inventory,
  isDeploymentPath,
  localPath,
  readJson,
  shellVersion,
  verifyFile,
} from './release.mjs';
import { modelPackage } from './model-package.mjs';

const { values } = parseArgs({
  options: {
    'app-dir': { type: 'string' },
    'runtime-dir': { type: 'string' },
    'docs-dir': { type: 'string' },
    output: { type: 'string' },
    'speaker-package-dir': { type: 'string' },
    'previous-release': { type: 'string' },
    revoke: { type: 'string', multiple: true, default: [] },
  },
});
if (!values['app-dir'] || !values['runtime-dir'] || !values['docs-dir'] || !values.output) {
  throw new Error(
    'Usage: node web/deploy/assemble.mjs --app-dir BUILD --runtime-dir DISTRIBUTION --docs-dir GENERATED_DOCS --output NEW_DIRECTORY [--speaker-package-dir SPEAKER_PACKAGE] [--previous-release ASSEMBLED_DIRECTORY] [--revoke SHELL_VERSION ...]'
  );
}
const app = resolve(values['app-dir']);
const runtime = resolve(values['runtime-dir']);
const docs = resolve(values['docs-dir']);
const output = resolve(values.output);
const speakerPackage = values['speaker-package-dir'] && resolve(values['speaker-package-dir']);
// vite.config.ts emits every worker that loads Pyodide here; only these scripts may evaluate code.
const PYODIDE_WORKERS = 'assets/pyodide-worker';
const PYODIDE_WORKER_POLICY =
  "default-src 'self'; script-src 'self' blob: 'unsafe-eval' 'wasm-unsafe-eval'; connect-src 'self'; object-src 'none'; base-uri 'self'";
// vite.config.ts emits the speaker worker here. ONNX Runtime imports the package's verified
// runtime module from a blob: URL (inference/speaker.worker.ts); it evaluates no generated code.
const SPEAKER_WORKERS = 'assets/speaker-worker';
const SPEAKER_WORKER_POLICY =
  "default-src 'self'; script-src 'self' blob: 'wasm-unsafe-eval'; connect-src 'self'; object-src 'none'; base-uri 'self'";
async function runtimeChecksums(directory) {
  const checksums = new Map();
  for (const line of (await readFile(resolve(directory, 'SHA256SUMS'), 'utf8'))
    .trim()
    .split('\n')) {
    const match = /^([a-f0-9]{64})  (.+)$/.exec(line);
    if (!match || checksums.has(match[2])) throw new Error('Invalid runtime checksum inventory');
    checksums.set(match[2], match[1]);
  }
  return checksums;
}
// The bytes a browser receives for each file the runtime download fetches. Pages sends
// JavaScript, JSON and WebAssembly Brotli-compressed and the wheels and zip archives as stored.
// Brotli quality 4 came within 3% of what app.vocal-analyzer.com served for each compressed file
// on 2026-11-16; the consent's size and the download's progress count these bytes.
const PAGES_COMPRESSED = /\.(m?js|json|wasm)$/;
async function transferBytes(directory, assets) {
  const sizes = {};
  for (const asset of assets) {
    sizes[asset.path] = PAGES_COMPRESSED.test(asset.path)
      ? Math.min(
          asset.size_bytes,
          brotliCompressSync(await readFile(localPath(directory, asset.path)), {
            params: { [zlib.BROTLI_PARAM_QUALITY]: 4 },
          }).length
        )
      : asset.size_bytes;
  }
  return sizes;
}
function checkInventory(files, checksums) {
  for (const file of files) {
    if (file.path !== 'SHA256SUMS' && checksums.get(file.path) !== file.sha256)
      throw new Error(`Unverified runtime file: ${file.path}`);
  }
}
const manifest = await readJson(resolve(runtime, 'manifest.json'));
if (manifest.schema_version !== 1) throw new Error('Unsupported runtime manifest');
const runtimeFiles = await inventory(runtime);
const checksums = await runtimeChecksums(runtime);
for (const [path, sha256] of checksums) {
  if ((await digest(localPath(runtime, path))) !== sha256)
    throw new Error(`Runtime checksum mismatch: ${path}`);
}
checkInventory(runtimeFiles, checksums);
for (const asset of [
  ...manifest.pyodide.files,
  manifest.parselmouth,
  manifest.application,
  manifest.source,
  manifest.build_record,
]) {
  await verifyFile(runtime, asset);
}
await stat(resolve(runtime, 'LICENSES'));
await stat(resolve(runtime, 'NOTICES.md'));
const appFiles = await inventory(app);
if (!appFiles.some((file) => file.path === 'index.html'))
  throw new Error('App build has no index.html');
if (!appFiles.some((file) => file.path === 'shell-manifest.json'))
  throw new Error('App build has no offline shell inventory');
const { applicationMode } = await readJson(resolve(app, 'shell-manifest.json'));
if (applicationMode !== 'browser') {
  throw new Error(
    `App build uses application mode ${JSON.stringify(applicationMode)}; build it with VITE_APPLICATION_MODE=browser`
  );
}
if (!appFiles.some((file) => file.path.startsWith(`${PYODIDE_WORKERS}/`)))
  throw new Error(`App build has no Pyodide worker in ${PYODIDE_WORKERS}/`);
if (!appFiles.some((file) => file.path.startsWith(`${SPEAKER_WORKERS}/`)))
  throw new Error(`App build has no speaker worker in ${SPEAKER_WORKERS}/`);
for (const file of appFiles) {
  if (isDeploymentPath(file.path)) {
    throw new Error(`App build contains reserved deployment path: ${file.path}`);
  }
}
const docsFiles = (await inventory(docs)).map((file) => ({ ...file, path: 'docs/' + file.path }));
const docsManifest = await readJson(resolve(docs, 'manifest.json'));
if (!Object.hasOwn(docsManifest, 'index')) throw new Error('Generated docs lack an index page');
for (const slug of Object.keys(docsManifest)) {
  if (!/^[a-z0-9-]+$/.test(slug) || !docsFiles.some((file) => file.path === `docs/${slug}.html`))
    throw new Error(`Missing or invalid generated docs page: ${slug}`);
}
const speaker = speakerPackage && (await modelPackage(speakerPackage));
checkLimits([...appFiles, ...docsFiles, ...(speaker?.files ?? [])]);
const runtimeHash = await digest(resolve(runtime, 'manifest.json'));
const runtimeBase = `runtime/${runtimeHash}`;
// A tab still running the previous release installs that release's runtime from this
// deployment, which replaces every file of the previous one. Its runtime directory (without
// the source archive, as published) and its source parts stay published for one more release.
let previous, previousSpeaker;
if (values['previous-release']) {
  const directory = resolve(values['previous-release']);
  const descriptor = await readJson(resolve(directory, 'release.json'));
  const match = /^\/runtime\/([a-f0-9]{64})\/manifest\.json$/.exec(
    descriptor.runtimeManifestUrl ?? ''
  );
  if (descriptor.schema_version !== 1 || !match || match[1] !== descriptor.runtimeManifestSha256)
    throw new Error('Invalid previous release descriptor');
  const base = `runtime/${match[1]}`;
  if ((await digest(localPath(directory, `${base}/manifest.json`))) !== match[1])
    throw new Error('Previous runtime manifest does not match its release');
  const files = await inventory(localPath(directory, base));
  checkInventory(files, await runtimeChecksums(localPath(directory, base)));
  for (const part of descriptor.source.parts) {
    if (
      !/^\/sources\/[a-f0-9]{64}\/part-\d{3}$/.test(part.url) ||
      (await digest(localPath(directory, part.url.slice(1)))) !== part.sha256
    ) {
      throw new Error(`Previous source part does not match its release: ${part.url}`);
    }
  }
  if (base !== runtimeBase) previous = { directory, base, files, release: descriptor };
  // A tab of the previous release installs that release's speaker package from this deployment
  // too, so a package this release replaces stays published for one more release.
  if (descriptor.speakerPackage) {
    const { manifestUrl, manifestSha256 } = descriptor.speakerPackage;
    if (
      manifestUrl !== `/models/${manifestSha256}/manifest.json` ||
      !/^[a-f0-9]{64}$/.test(manifestSha256)
    )
      throw new Error('Invalid previous speaker package descriptor');
    const carried = await modelPackage(localPath(directory, `models/${manifestSha256}`));
    if (carried.descriptor.manifestSha256 !== manifestSha256)
      throw new Error('Previous speaker package does not match its release');
    if (carried.base !== speaker?.base) previousSpeaker = carried;
  }
}
// Installed workers of these shell versions unregister (service-worker.ts). A revocation stays
// listed in every later release assembled with --previous-release.
const revoked = new Set(values.revoke);
if (values['previous-release']) {
  // Releases assembled before revocation existed have no list.
  const list = resolve(values['previous-release'], 'revoked-releases.json');
  if (existsSync(list))
    for (const shellVersion of (await readJson(list)).shellVersions) revoked.add(shellVersion);
}
for (const shellVersion of revoked) {
  if (!/^[a-f0-9]{64}$/.test(shellVersion))
    throw new Error(`Invalid revoked shell version: ${shellVersion}`);
}
const releaseId = createHash('sha256')
  .update(
    JSON.stringify({
      appFiles,
      runtimeFiles,
      docsFiles,
      ...(speaker && { speakerFiles: speaker.files }),
      ...(previous && { previousRuntimeFiles: previous.files }),
      ...(previousSpeaker && { previousSpeakerFiles: previousSpeaker.files }),
    })
  )
  .digest('hex');
await mkdir(output); // An existing output is never overwritten.
await cp(app, output, { recursive: true });
await cp(docs, resolve(output, 'docs'), { recursive: true });
for (const file of runtimeFiles) {
  if (file.path === manifest.source.path) continue;
  const destination = localPath(output, `${runtimeBase}/${file.path}`);
  await mkdir(resolve(destination, '..'), { recursive: true });
  await cp(localPath(runtime, file.path), destination);
}
for (const model of [speaker, previousSpeaker]) {
  if (model) await cp(model.directory, localPath(output, model.base), { recursive: true });
}
if (previous) {
  await cp(localPath(previous.directory, previous.base), localPath(output, previous.base), {
    recursive: true,
  });
  for (const part of previous.release.source.parts) {
    const path = part.url.slice(1);
    await mkdir(resolve(localPath(output, path), '..'), { recursive: true });
    await cp(localPath(previous.directory, path), localPath(output, path));
  }
}
const sourceDirectory = `sources/${manifest.source.sha256}`;
await mkdir(resolve(output, sourceDirectory), { recursive: true });
const source = await open(localPath(runtime, manifest.source.path));
const parts = [];
const chunkBytes = 24 * 1024 * 1024;
try {
  for (let offset = 0; offset < manifest.source.size_bytes; offset += chunkBytes) {
    const bytes = Buffer.alloc(Math.min(chunkBytes, manifest.source.size_bytes - offset));
    const { bytesRead } = await source.read(bytes, 0, bytes.length, offset);
    if (bytesRead !== bytes.length) throw new Error('Source archive truncated while packaging');
    const name = `part-${String(parts.length).padStart(3, '0')}`;
    const path = `${sourceDirectory}/${name}`;
    await writeFile(resolve(output, path), bytes);
    parts.push({
      url: `/${path}`,
      sha256: createHash('sha256').update(bytes).digest('hex'),
      size_bytes: bytes.length,
    });
  }
} finally {
  await source.close();
}
const release = {
  schema_version: 1,
  releaseId,
  runtimeManifestUrl: `/${runtimeBase}/manifest.json`,
  runtimeManifestSha256: runtimeHash,
  runtimeId: manifest.runtime_id,
  runtimeTransferBytes: await transferBytes(runtime, [
    ...manifest.pyodide.files,
    manifest.parselmouth,
    manifest.application,
  ]),
  applicationSourceRevision: manifest.application.source_revision,
  source: { ...manifest.source, parts },
  noticesUrl: `/${runtimeBase}/NOTICES.md`,
  sourcesUrl: '/sources.html',
  ...(speaker && { speakerPackage: speaker.descriptor }),
};
await writeFile(resolve(output, 'release.json'), `${JSON.stringify(release, null, 2)}\n`);
const releaseAsset = {
  path: '/release.json',
  size_bytes: (await stat(resolve(output, 'release.json'))).size,
  sha256: await digest(resolve(output, 'release.json')),
};
const shellFiles = [...appFiles, ...docsFiles]
  .filter((file) => file.path !== 'shell-manifest.json')
  .map((file) => ({ ...file, path: '/' + file.path }));
shellFiles.push(releaseAsset);
await writeFile(
  resolve(output, 'shell-manifest.json'),
  JSON.stringify({ version: shellVersion(shellFiles), applicationMode, files: shellFiles }) + '\n'
);
// The Sources and 404 pages wear the user guide's look: the app's theme (theme.js) and the
// guide's stylesheet, both in the app build at fixed paths (vite.config.ts).
const GUIDE_HEAD =
  '<script src="/theme.js"></script><link rel="preload" as="font" type="font/woff2" crossorigin href="/fonts/atkinson-hyperlegible-next-latin-wght-normal.woff2"><link rel="stylesheet" href="/guide.css">';
const partLinks = (list) =>
  list
    .map(
      (part) =>
        `<li><a href="${part.url}" download>${part.url.split('/').at(-1)}</a> — ${part.size_bytes} bytes; SHA-256 <code>${part.sha256}</code></li>`
    )
    .join('\n');
const previousSources = previous
  ? `<h2>Runtime of the previous release</h2><p>Pages opened before this release can still install runtime <code>${previous.release.runtimeId}</code>. Its corresponding source archive has SHA-256 <code>${previous.release.source.sha256}</code>; reconstruct it from these parts as above.</p><ul>${partLinks(previous.release.source.parts)}</ul><p><a href="${previous.release.noticesUrl}">Notices</a></p>`
  : '';
// The speaker package carries its license and notice texts as .txt assets; its manifest links the originals.
const modelLicenses = (title, model) =>
  model
    ? `<h3>${title}</h3><ul>${model.manifest.assets
        .filter((asset) => asset.path.endsWith('.txt'))
        .map((asset) => `<li><a href="/${model.base}/${asset.path}">${asset.path}</a></li>`)
        .join('\n')}</ul>`
    : '';
const links = partLinks(parts);
const commands = parts
  .map((part) => `curl --fail --retry 3 --continue-at - -O "$ORIGIN${part.url}"`)
  .join('\n');
await writeFile(
  resolve(output, 'sources.html'),
  `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Vocal Analyzer source and licenses</title>${GUIDE_HEAD}<main class="docs-content docs-standalone"><h1>Source and licenses</h1><p>Release <code>${releaseId}</code>. Download all parts to reconstruct the complete corresponding source archive. The runtime manifest records the original archive identity; this page and release.json describe its static delivery.</p><ul>${links}</ul><p><a href="${release.noticesUrl}">Notices</a> · <a href="/release.json">Release manifest</a> · <a href="/${runtimeBase}/SHA256SUMS">Original runtime checksums</a></p><h2>Reconstruct the source archive</h2><p>ORIGIN is this site's HTTPS origin. These commands write one archive to disk using bounded streaming memory.</p><pre>ORIGIN=<span id="origin"></span>
${commands}
cat ${parts.map((part) => part.url.split('/').at(-1)).join(' ')} &gt; corresponding-source.tar.gz
printf '%s  %s\\n' '${manifest.source.sha256}' corresponding-source.tar.gz | shasum -a 256 -c -
tar -xzf corresponding-source.tar.gz</pre><h2>Licenses</h2><h3>Acoustic runtime</h3><ul>${runtimeFiles
    .filter((file) => file.path.startsWith('LICENSES/'))
    .map((file) => `<li><a href="/${runtimeBase}/${file.path}">${file.path}</a></li>`)
    .join('\n')}</ul><h3>Web application</h3><ul>${appFiles
    .filter((file) => file.path.startsWith('licenses/'))
    .map((file) => `<li><a href="/${file.path}">${file.path}</a></li>`)
    .join(
      '\n'
    )}</ul>${modelLicenses('Speaker similarity model', speaker)}${modelLicenses('Speaker similarity model of the previous release', previousSpeaker)}${previousSources}</main><script src="/sources.js"></script></html>\n`
);
await writeFile(
  resolve(output, 'revoked-releases.json'),
  `${JSON.stringify({ schema_version: 1, shellVersions: [...revoked].sort() }, null, 2)}\n`
);
await writeFile(
  resolve(output, 'sources.js'),
  "document.getElementById('origin').textContent = location.origin;\n"
);
await writeFile(
  resolve(output, '404.html'),
  `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Page not found</title>${GUIDE_HEAD}<main class="docs-content docs-standalone"><h1>Page not found</h1><p>There is no page at this address. <a href="/">Open Vocal Analyzer</a> · <a href="/sources">Source and licenses</a></p></main></html>\n`
);
// Only the Pyodide worker evaluates generated JavaScript (the pinned Emscripten glue). It and the
// speaker worker import blob: modules: runtime.ts loads the verified Pyodide loader that way, and
// ONNX Runtime the speaker package's runtime module. A worker's policy comes from its own
// response. Pages removes the page policy for those scripts (`! Content-Security-Policy`) before
// setting theirs; a repeated header would otherwise be appended, and the browser enforces both.
await writeFile(
  resolve(output, '_headers'),
  `/*
  Content-Security-Policy: default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; connect-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'none'
  Cross-Origin-Opener-Policy: same-origin
  Cross-Origin-Embedder-Policy: require-corp
  Cross-Origin-Resource-Policy: same-origin
  X-Content-Type-Options: nosniff
  Referrer-Policy: no-referrer
  Permissions-Policy: microphone=(self), camera=(), geolocation=()
/
  Cache-Control: no-cache
/index.html
  Cache-Control: no-cache
/release.json
  Cache-Control: no-cache
/delivery.json
  Cache-Control: no-cache
/revoked-releases.json
  Cache-Control: no-cache
/docs/*
  Cache-Control: no-cache
/sources
  Cache-Control: no-cache
/sources.html
  Cache-Control: no-cache
/sources.js
  Cache-Control: no-cache
/package-service-worker.js
  Cache-Control: no-cache
/shell-manifest.json
  Cache-Control: no-cache
/assets/*
  Cache-Control: public, max-age=31536000, immutable
/runtime/*
  Cache-Control: public, max-age=31536000, immutable
/sources/*
  Cache-Control: public, max-age=31536000, immutable
/models/*
  Cache-Control: public, max-age=31536000, immutable
/${PYODIDE_WORKERS}/*
  ! Content-Security-Policy
  Content-Security-Policy: ${PYODIDE_WORKER_POLICY}
/${SPEAKER_WORKERS}/*
  ! Content-Security-Policy
  Content-Security-Policy: ${SPEAKER_WORKER_POLICY}
/*.wasm
  Content-Type: application/wasm
/${runtimeBase}/NOTICES.md
  Content-Type: text/plain; charset=utf-8
/${runtimeBase}/LICENSES/*
  Content-Type: text/plain; charset=utf-8
${
  previous
    ? `/${previous.base}/NOTICES.md
  Content-Type: text/plain; charset=utf-8
/${previous.base}/LICENSES/*
  Content-Type: text/plain; charset=utf-8
`
    : ''
}https://:project.pages.dev/*
  X-Robots-Tag: noindex
https://:version.:project.pages.dev/*
  X-Robots-Tag: noindex
`
);
const files = await inventory(output);
checkLimits(files);
const delivery = {
  schema_version: 1,
  releaseId,
  maxFileBytes: 25 * 1024 * 1024,
  maxFiles: 20_000,
  files,
};
await writeFile(resolve(output, 'delivery.json'), `${JSON.stringify(delivery, null, 2)}\n`);
checkLimits(await inventory(output));
console.log(
  JSON.stringify(
    {
      output,
      releaseId,
      runtimeManifestUrl: release.runtimeManifestUrl,
      fileCount: files.length + 1,
      sourceParts: parts.length,
    },
    null,
    2
  )
);
