import { createHash } from 'node:crypto';
import { cp, mkdir, open, readFile, stat, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { parseArgs } from 'node:util';
import { checkLimits, digest, inventory, localPath, readJson, shellVersion, verifyFile } from './release.mjs';

const { values } = parseArgs({ options: {
  'app-dir': { type: 'string' }, 'runtime-dir': { type: 'string' }, 'docs-dir': { type: 'string' }, output: { type: 'string' },
} });
if (!values['app-dir'] || !values['runtime-dir'] || !values['docs-dir'] || !values.output) {
  throw new Error('Usage: node web/deploy/assemble.mjs --app-dir BUILD --runtime-dir DISTRIBUTION --docs-dir GENERATED_DOCS --output NEW_DIRECTORY');
}
const app = resolve(values['app-dir']);
const runtime = resolve(values['runtime-dir']);
const docs = resolve(values['docs-dir']);
const output = resolve(values.output);
// vite.config.ts emits every worker that loads Pyodide here; only these scripts may evaluate code.
const PYODIDE_WORKERS = 'assets/pyodide-worker';
const PYODIDE_WORKER_POLICY = "default-src 'self'; script-src 'self' blob: 'unsafe-eval' 'wasm-unsafe-eval'; connect-src 'self'; object-src 'none'; base-uri 'self'";
const manifest = await readJson(resolve(runtime, 'manifest.json'));
if (manifest.schema_version !== 1) throw new Error('Unsupported runtime manifest');
const runtimeFiles = await inventory(runtime);
const checksumLines = (await readFile(resolve(runtime, 'SHA256SUMS'), 'utf8')).trim().split('\n');
const checkedPaths = new Set();
for (const line of checksumLines) {
  const match = /^([a-f0-9]{64})  (.+)$/.exec(line);
  if (!match || checkedPaths.has(match[2])) throw new Error('Invalid runtime checksum inventory');
  checkedPaths.add(match[2]);
  if (await digest(localPath(runtime, match[2])) !== match[1]) throw new Error(`Runtime checksum mismatch: ${match[2]}`);
}
for (const file of runtimeFiles) {
  if (file.path !== 'SHA256SUMS' && !checkedPaths.has(file.path)) throw new Error(`Unverified runtime file: ${file.path}`);
}
for (const asset of [...manifest.pyodide.files, manifest.parselmouth, manifest.application, manifest.source, manifest.build_record]) {
  await verifyFile(runtime, asset);
}
await stat(resolve(runtime, 'LICENSES'));
await stat(resolve(runtime, 'NOTICES.md'));
const appFiles = await inventory(app);
if (!appFiles.some(file => file.path === 'index.html')) throw new Error('App build has no index.html');
if (!appFiles.some(file => file.path === 'shell-manifest.json')) throw new Error('App build has no offline shell inventory');
const { applicationMode } = await readJson(resolve(app, 'shell-manifest.json'));
if (applicationMode !== 'browser') {
  throw new Error(`App build uses application mode ${JSON.stringify(applicationMode)}; build it with VITE_APPLICATION_MODE=browser`);
}
if (!appFiles.some(file => file.path.startsWith(`${PYODIDE_WORKERS}/`))) throw new Error(`App build has no Pyodide worker in ${PYODIDE_WORKERS}/`);
for (const file of appFiles) {
  if (['release.json', 'delivery.json', '_headers', '_worker.js', '_redirects', 'sources.html', 'sources.js', '404.html'].includes(file.path) || /^(runtime|sources|functions|docs)\//.test(file.path)) {
    throw new Error(`App build contains reserved deployment path: ${file.path}`);
  }
}
const docsFiles = (await inventory(docs)).map(file => ({ ...file, path: 'docs/' + file.path }));
const docsManifest = await readJson(resolve(docs, 'manifest.json'));
if (!Object.hasOwn(docsManifest, 'index')) throw new Error('Generated docs lack an index page');
for (const slug of Object.keys(docsManifest)) {
  if (!/^[a-z0-9-]+$/.test(slug) || !docsFiles.some(file => file.path === `docs/${slug}.html`)) throw new Error(`Missing or invalid generated docs page: ${slug}`);
}
checkLimits([...appFiles, ...docsFiles]);
const runtimeHash = await digest(resolve(runtime, 'manifest.json'));
const runtimeBase = `runtime/${runtimeHash}`;
const releaseId = createHash('sha256').update(JSON.stringify({ appFiles, runtimeFiles, docsFiles })).digest('hex');
await mkdir(output); // An existing output is never overwritten.
await cp(app, output, { recursive: true });
await cp(docs, resolve(output, 'docs'), { recursive: true });
for (const file of runtimeFiles) {
  if (file.path === manifest.source.path) continue;
  const destination = localPath(output, `${runtimeBase}/${file.path}`);
  await mkdir(resolve(destination, '..'), { recursive: true });
  await cp(localPath(runtime, file.path), destination);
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
    parts.push({ url: `/${path}`, sha256: createHash('sha256').update(bytes).digest('hex'), size_bytes: bytes.length });
  }
} finally { await source.close(); }
const release = {
  schema_version: 1, releaseId, runtimeManifestUrl: `/${runtimeBase}/manifest.json`,
  runtimeManifestSha256: runtimeHash, runtimeId: manifest.runtime_id,
  applicationSourceRevision: manifest.application.source_revision,
  source: { ...manifest.source, parts },
  noticesUrl: `/${runtimeBase}/NOTICES.md`, sourcesUrl: '/sources.html',
};
await writeFile(resolve(output, 'release.json'), `${JSON.stringify(release, null, 2)}\n`);
const releaseAsset = { path: '/release.json', size_bytes: (await stat(resolve(output, 'release.json'))).size, sha256: await digest(resolve(output, 'release.json')) };
const shellFiles = [...appFiles, ...docsFiles].filter(file => file.path !== 'shell-manifest.json').map(file => ({ ...file, path: '/' + file.path }));
shellFiles.push(releaseAsset);
await writeFile(resolve(output, 'shell-manifest.json'), JSON.stringify({ version: shellVersion(shellFiles), applicationMode, files: shellFiles }) + '\n');
const links = parts.map(part => `<li><a href="${part.url}" download>${part.url.split('/').at(-1)}</a> — ${part.size_bytes} bytes; SHA-256 <code>${part.sha256}</code></li>`).join('\n');
const commands = parts.map(part => `curl --fail --retry 3 --continue-at - -O "$ORIGIN${part.url}"`).join('\n');
await writeFile(resolve(output, 'sources.html'), `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Vocal Analyzer source and licenses</title><h1>Source and licenses</h1><p>Release <code>${releaseId}</code>. Download all parts to reconstruct the complete corresponding source archive. The runtime manifest records the original archive identity; this page and release.json describe its static delivery.</p><ul>${links}</ul><p><a href="${release.noticesUrl}">Notices</a> · <a href="/release.json">Release manifest</a> · <a href="/${runtimeBase}/SHA256SUMS">Original runtime checksums</a></p><h2>Reconstruct the source archive</h2><p>ORIGIN is this site's HTTPS origin. These commands write one archive to disk using bounded streaming memory.</p><pre>ORIGIN=<span id="origin"></span>
${commands}
cat ${parts.map(part => part.url.split('/').at(-1)).join(' ')} &gt; corresponding-source.tar.gz
printf '%s  %s\\n' '${manifest.source.sha256}' corresponding-source.tar.gz | shasum -a 256 -c -
tar -xzf corresponding-source.tar.gz</pre><h2>Licenses</h2><h3>Acoustic runtime</h3><ul>${runtimeFiles.filter(file => file.path.startsWith('LICENSES/')).map(file => `<li><a href="/${runtimeBase}/${file.path}">${file.path}</a></li>`).join('\n')}</ul><h3>Web application</h3><ul>${appFiles.filter(file => file.path.startsWith('licenses/')).map(file => `<li><a href="/${file.path}">${file.path}</a></li>`).join('\n')}</ul><script src="/sources.js"></script></html>\n`);
await writeFile(resolve(output, 'sources.js'), "document.getElementById('origin').textContent = location.origin;\n");
await writeFile(resolve(output, '404.html'), `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Page not found</title><h1>Page not found</h1><p>There is no page at this address. <a href="/">Open Vocal Analyzer</a> · <a href="/sources">Source and licenses</a></p></html>\n`);
// Only the Pyodide worker imports blob: modules (runtime.ts loads the verified Pyodide loader
// that way) and evaluates generated JavaScript (the pinned Emscripten glue). A worker's policy comes from its own response. Pages removes the page policy for those scripts
// (`! Content-Security-Policy`) before setting theirs; a repeated header would otherwise be
// appended, and the browser enforces both policies.
await writeFile(resolve(output, '_headers'), `/*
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
/docs/*
  Cache-Control: no-cache
/sources
  Cache-Control: no-cache
/sources.html
  Cache-Control: no-cache
/sources.js
  Cache-Control: no-cache
/sw.js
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
/${PYODIDE_WORKERS}/*
  ! Content-Security-Policy
  Content-Security-Policy: ${PYODIDE_WORKER_POLICY}
/*.wasm
  Content-Type: application/wasm
/${runtimeBase}/NOTICES.md
  Content-Type: text/plain; charset=utf-8
/${runtimeBase}/LICENSES/*
  Content-Type: text/plain; charset=utf-8
https://:project.pages.dev/*
  X-Robots-Tag: noindex
https://:version.:project.pages.dev/*
  X-Robots-Tag: noindex
`);
const files = await inventory(output);
checkLimits(files);
const delivery = { schema_version: 1, releaseId, maxFileBytes: 25 * 1024 * 1024, maxFiles: 20_000, files };
await writeFile(resolve(output, 'delivery.json'), `${JSON.stringify(delivery, null, 2)}\n`);
checkLimits(await inventory(output));
console.log(JSON.stringify({ output, releaseId, runtimeManifestUrl: release.runtimeManifestUrl, fileCount: files.length + 1, sourceParts: parts.length }, null, 2));
