import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { build } from 'esbuild';

const here = dirname(fileURLToPath(import.meta.url));
const runtime = resolve(process.argv[2]);
const manifest = JSON.parse(await readFile(resolve(runtime, 'manifest.json'), 'utf8'));
const reference = JSON.parse(await readFile(resolve(here, 'fixtures/jfk.json'), 'utf8'));
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');
const bundles = new Map();
for (const [route, entry] of [
  ['/adapter.js', '../app/inference/transcription.ts'],
  ['/transcription.worker.ts', '../app/inference/transcription.worker.ts'],
]) {
  const output = await build({
    entryPoints: [resolve(here, entry)],
    bundle: true,
    write: false,
    format: 'esm',
    platform: 'browser',
  });
  bundles.set(route, output.outputFiles[0].contents);
}
const files = new Map([
  ['/browser-speech.mjs', resolve(runtime, 'browser-speech.mjs')],
  ['/browser-speech.wasm', resolve(runtime, 'browser-speech.wasm')],
  ['/manifest.json', resolve(runtime, 'manifest.json')],
  ['/jfk.wav', resolve(here, 'fixtures/jfk.wav')],
]);
for (const asset of manifest.assets) files.set(`/${asset.path}`, resolve(runtime, asset.path));
const server = createServer(async (req, res) => {
  const route = req.url;
  res.setHeader(
    'Content-Type',
    route.endsWith('.wasm')
      ? 'application/wasm'
      : route.endsWith('.mjs') || bundles.has(route)
        ? 'text/javascript'
        : 'application/octet-stream'
  );
  if (route === '/') {
    res.setHeader('Content-Type', 'text/html');
    res.end('<title>Speech candidate probe</title>');
  } else if (bundles.has(route)) res.end(bundles.get(route));
  else if (files.has(route)) res.end(await readFile(files.get(route)));
  else {
    res.statusCode = 404;
    res.end();
  }
});
await new Promise((ready) => server.listen(0, '127.0.0.1', ready));
const browser = await chromium.launch({ headless: true });
try {
  const page = await browser.newPage();
  await page.goto(`http://127.0.0.1:${server.address().port}`);
  const prepared = await page.evaluate(async () => {
    const { BrowserTranscriptionCandidate } = await import('/adapter.js');
    const audio = new AudioContext({ sampleRate: 16_000 });
    const decoded = await audio.decodeAudioData(await (await fetch('/jfk.wav')).arrayBuffer());
    window.samples = decoded.getChannelData(0).slice();
    await audio.close();
    window.releases = 0;
    const lease = {
      manifestUrl: new URL('/manifest.json', location.href).href,
      manifest: await (await fetch('/manifest.json')).json(),
      readAsset: async (path) => new Uint8Array(await (await fetch(`/${path}`)).arrayBuffer()),
      release: () => {
        window.releases += 1;
      },
    };
    window.candidate = new BrowserTranscriptionCandidate(lease);
    const start = performance.now();
    await window.candidate.load();
    return { loadMs: performance.now() - start, samples: window.samples.length };
  });
  await page.context().setOffline(true);
  const measured = await page.evaluate(async () => {
    const runs = [];
    for (let index = 0; index < 2; index++) {
      const start = performance.now();
      const result = await window.candidate.transcribe(window.samples);
      runs.push({ milliseconds: performance.now() - start, result });
    }
    let limitRefused = false;
    try {
      await window.candidate.transcribe(new Float32Array(30 * 16_000 + 1));
    } catch (error) {
      limitRefused = error instanceof RangeError;
    }
    const controller = new AbortController();
    const pending = window.candidate.transcribe(window.samples, controller.signal);
    controller.abort();
    let cancelled = false;
    try {
      await pending;
    } catch (error) {
      cancelled = error.name === 'AbortError';
    }
    return { runs, limitRefused, cancelled, releases: window.releases };
  });
  assert.equal(measured.limitRefused, true);
  assert.equal(measured.cancelled, true);
  assert.equal(measured.releases, 1);
  assert.deepEqual(measured.runs[0].result, measured.runs[1].result);
  assert.equal(
    measured.runs[0].result.text.toLowerCase().replace(/[^\w\s]/g, ''),
    reference.text.toLowerCase().replace(/[^\w\s]/g, '')
  );
  console.log(JSON.stringify({ browser: browser.version(), ...prepared, ...measured }, null, 2));
} finally {
  await browser.close();
  server.close();
}
