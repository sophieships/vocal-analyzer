import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const runtime = resolve(process.argv[2]);
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');
const reference = JSON.parse(await readFile(resolve(here, 'fixtures/jfk.json'), 'utf8'));
const transcript = reference.text.toLowerCase().replace(/[^\w\s]/g, '');
const files = new Map([
  ['/browser-alignment.mjs', resolve(runtime, 'browser-alignment.mjs')],
  ['/browser-alignment.wasm', resolve(runtime, 'browser-alignment.wasm')],
  ['/browser-alignment.data', resolve(runtime, 'browser-alignment.data')],
  ['/jfk.wav', resolve(here, 'fixtures/jfk.wav')],
]);
const server = createServer(async (req, res) => {
  res.setHeader(
    'Content-Type',
    req.url.endsWith('.wasm')
      ? 'application/wasm'
      : req.url.endsWith('.mjs')
        ? 'text/javascript'
        : 'application/octet-stream'
  );
  if (req.url === '/') {
    res.setHeader('Content-Type', 'text/html');
    res.end('<title>Alignment candidate probe</title>');
  } else if (files.has(req.url)) res.end(await readFile(files.get(req.url)));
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
  const result = await page.evaluate(async (transcript) => {
    const audio = new AudioContext({ sampleRate: 16_000 });
    const decoded = await audio.decodeAudioData(await (await fetch('/jfk.wav')).arrayBuffer());
    const samples = decoded.getChannelData(0).slice();
    await audio.close();
    const source = `import create from '${location.origin}/browser-alignment.mjs';
      self.onmessage = async ({data}) => {
        try {
          const runtime = await create({print:()=>{},printErr:()=>{},locateFile:(path)=>'${location.origin}/'+path});
          const start = performance.now();
          self.postMessage({phones:runtime.align(data.samples,data.transcript), milliseconds:performance.now()-start});
        } catch (error) { self.postMessage({error:String(error)}); }
      };`;
    const url = URL.createObjectURL(new Blob([source], { type: 'text/javascript' }));
    const worker = new Worker(url, { type: 'module' });
    try {
      return await new Promise((resolve, reject) => {
        const timeout = setTimeout(
          () => reject(new Error('Alignment exceeded 30 second probe limit')),
          30_000
        );
        worker.onmessage = ({ data }) => {
          clearTimeout(timeout);
          data.error ? reject(new Error(data.error)) : resolve(data);
        };
        worker.onerror = ({ message }) => {
          clearTimeout(timeout);
          reject(new Error(message));
        };
        worker.postMessage({ samples, transcript });
      });
    } finally {
      worker.terminate();
      URL.revokeObjectURL(url);
    }
  }, transcript);
  assert.ok(result.phones.length > 30);
  let previousEnd = 0;
  for (const phone of result.phones) {
    assert.ok(phone.start >= previousEnd && phone.end > phone.start && phone.end <= 11);
    previousEnd = phone.end;
  }
  console.log(JSON.stringify({ browser: browser.version(), transcript, ...result }, null, 2));
} finally {
  await browser.close();
  server.close();
}
