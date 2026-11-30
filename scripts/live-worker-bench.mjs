// Measures the browser's live worker: the real handler (web/app/worker/live-worker.ts) and the
// committed WebAssembly core, in a dedicated worker, driven through the live protocol on a
// fixed PCM input. docs/deploy/live-worker-measurement.md has the procedure, phone included.
//
// Usage: node scripts/live-worker-bench.mjs [--runs 5] [--seconds 30] [--pace realtime|fast]
//          [--browser chromium|firefox|webkit] [--out result.json] [--serve] [--host 127.0.0.1] [--port 0]
//
// The input is the 16 kHz CMU ARCTIC sample spikes/fixtures/cmu-slt-a0001.wav, upsampled
// three times by linear interpolation to 48 kHz and repeated to --seconds, fed in 20 ms
// frames (960 samples), one frame in flight as the capture keeps it. With --pace realtime a
// frame is posted no earlier than its time in the take. Each run is one take: start, every
// frame, close. Per run it reports start_ms (the first run's includes fetching, verifying and
// compiling the module) and, as median, p95 and max in ms:
//   compute: the handler's time for one feed inside the worker, from the request to its reply;
//   latency: from the page posting a feed to the page receiving its packets.
// After each run it reports the core's linear memory (memoryBytes), its live allocations and,
// when the page is cross-origin isolated, performance.measureUserAgentSpecificMemory().
//
// Without --serve it launches the browser headless and muted, prints the result as JSON and
// writes it to --out. With --serve it only serves the page, for a phone: open the printed URL
// over HTTPS (see the procedure) and press Run.
import { readFileSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { resolve } from 'node:path';
import { parseArgs } from 'node:util';
import { build } from 'esbuild';

const ROOT = resolve(import.meta.dirname, '..');
const RATE_HZ = 48_000;
const FRAME = 960;
const { values: args } = parseArgs({
  options: {
    runs: { type: 'string', default: '5' },
    seconds: { type: 'string', default: '30' },
    pace: { type: 'string', default: 'realtime' },
    browser: { type: 'string', default: 'chromium' },
    out: { type: 'string' },
    serve: { type: 'boolean', default: false },
    host: { type: 'string', default: '127.0.0.1' },
    port: { type: 'string', default: '0' },
  },
});
if (!['realtime', 'fast'].includes(args.pace)) throw new Error('--pace is realtime or fast');

/** The fixture as 48 kHz float32, `seconds` long. */
function input(seconds) {
  const wav = readFileSync(resolve(ROOT, 'spikes/fixtures/cmu-slt-a0001.wav'));
  const data = wav.indexOf('data', 12);
  const source = new Int16Array(
    wav.buffer.slice(
      wav.byteOffset + data + 8,
      wav.byteOffset + data + 8 + wav.readUInt32LE(data + 4)
    )
  );
  const length = Math.round((seconds * RATE_HZ) / FRAME) * FRAME;
  const output = new Float32Array(length);
  for (let n = 0; n < length; n++) {
    const position = (n / 3) % source.length;
    const index = Math.floor(position);
    const next = source[(index + 1) % source.length];
    output[n] = (source[index] + (next - source[index]) * (position - index)) / 32768;
  }
  return output;
}

const WORKER_ENTRY = `
import { handleLiveRequest } from './web/app/worker/live-worker';
import { liveCore } from './web/app/worker/live-core';
self.onmessage = async ({ data }) => {
  if (data.kind === 'bench-memory') {
    const core = await liveCore();
    self.postMessage({ kind: 'bench-memory', memoryBytes: core.memoryBytes(), allocations: core.liveAllocations() });
    return;
  }
  const started = performance.now();
  await handleLiveRequest(data, reply => self.postMessage({ reply, computeMs: performance.now() - started }));
};`;

async function workerSource() {
  const bundled = await build({
    stdin: { contents: WORKER_ENTRY, resolveDir: ROOT, loader: 'ts' },
    bundle: true,
    write: false,
    format: 'esm',
    target: 'es2022',
    logLevel: 'silent',
    plugins: [
      {
        name: 'module-url',
        setup(builder) {
          builder.onResolve({ filter: /\.wasm\?url$/ }, () => ({
            path: 'module-url',
            namespace: 'module-url',
          }));
          builder.onLoad({ filter: /.*/, namespace: 'module-url' }, () => ({
            contents: 'export default "/vocal_core_wasm.wasm";',
          }));
        },
      },
    ],
  });
  return bundled.outputFiles[0].text;
}

// The page: runs every take in the worker and leaves the summary in window.benchResult.
const PAGE = (
  runs,
  pace
) => `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Live worker measurement</title><button id="run">Run</button><pre id="out">Ready: ${runs} runs, pace ${pace}.</pre>
<script type="module">
const out = document.getElementById('out');
const RATE = ${RATE_HZ}, FRAME = ${FRAME};
const stats = values => {
  const sorted = [...values].sort((a, b) => a - b);
  const at = q => sorted[Math.min(sorted.length - 1, Math.ceil(q * sorted.length) - 1)];
  return { count: sorted.length, median: at(0.5), p95: at(0.95), max: sorted.at(-1) };
};
async function run() {
  document.getElementById('run').disabled = true;
  const pcm = new Float32Array(await (await fetch('/input.f32')).arrayBuffer());
  const worker = new Worker('/worker.js', { type: 'module' });
  let pending;
  worker.onmessage = ({ data }) => { const resolve = pending; pending = undefined; resolve({ data, at: performance.now() }); };
  const ask = message => new Promise(resolve => { pending = resolve; worker.postMessage(message.message, message.transfer); });
  const result = { userAgent: navigator.userAgent, crossOriginIsolated, pace: '${pace}', seconds: pcm.length / RATE, runs: [] };
  for (let index = 0; index < ${runs}; index++) {
    const id = 'run-' + index;
    const base = { kind: 'live', version: 'vocal-live-v1', id };
    const config = { schema_version: 'realtime-config-v1', sample_rate_hz: RATE, channel_count: 1 };
    const asked = performance.now();
    const started = await ask({ message: { ...base, type: 'start', manifestUrl: '/unused.json', config } });
    if (started.data.reply.type !== 'started') throw new Error(JSON.stringify(started.data.reply));
    const compute = [], latency = []; let packets = 0;
    const t0 = performance.now();
    for (let sequence = 0; sequence * FRAME < pcm.length; sequence++) {
      const due = t0 + sequence * FRAME / RATE * 1000;
      if ('${pace}' === 'realtime' && performance.now() < due) await new Promise(r => setTimeout(r, due - performance.now()));
      const samples = pcm.slice(sequence * FRAME, (sequence + 1) * FRAME).buffer;
      const posted = performance.now();
      const { data, at } = await ask({ message: { ...base, type: 'feed', sequence, samples, timestamp: sequence * FRAME / RATE,
        queueDepth: 0, droppedPackets: 0, droppedSamples: 0 }, transfer: [samples] });
      if (data.reply.type !== 'packets') throw new Error(JSON.stringify(data.reply));
      compute.push(data.computeMs); latency.push(at - posted); packets += data.reply.packets.length;
    }
    const memory = (await ask({ message: { kind: 'bench-memory' } })).data;
    let userAgentBytes = null;
    if (crossOriginIsolated && performance.measureUserAgentSpecificMemory) {
      try { userAgentBytes = (await performance.measureUserAgentSpecificMemory()).bytes; } catch (error) { userAgentBytes = String(error); }
    }
    await ask({ message: { ...base, type: 'close' } });
    result.runs.push({ start_ms: started.at - asked, feeds: compute.length, packets, compute_ms: stats(compute), latency_ms: stats(latency),
      memory_bytes: memory.memoryBytes, live_allocations: memory.allocations, user_agent_memory_bytes: userAgentBytes });
    out.textContent = JSON.stringify(result, null, 1);
  }
  worker.terminate();
  window.benchResult = result;
}
document.getElementById('run').onclick = () => run().catch(error => { out.textContent = 'Failed: ' + error; window.benchResult = { error: String(error) }; });
</script>`;

const files = {
  '/': ['text/html', PAGE(Number(args.runs), args.pace)],
  '/worker.js': ['text/javascript', await workerSource()],
  '/vocal_core_wasm.wasm': [
    'application/wasm',
    readFileSync(resolve(ROOT, 'web/vocal-core/vocal_core_wasm.wasm')),
  ],
  '/input.f32': ['application/octet-stream', Buffer.from(input(Number(args.seconds)).buffer)],
};
const server = createServer((request, response) => {
  const file = files[new URL(request.url, 'http://bench.invalid').pathname];
  if (!file) {
    response.writeHead(404).end();
    return;
  }
  // Cross-origin isolation makes performance.measureUserAgentSpecificMemory available.
  response.writeHead(200, {
    'Content-Type': file[0],
    'Cross-Origin-Opener-Policy': 'same-origin',
    'Cross-Origin-Embedder-Policy': 'require-corp',
    'Cache-Control': 'no-store',
  });
  response.end(file[1]);
});
await new Promise((done) => server.listen(Number(args.port), args.host, done));
const url = `http://${args.host}:${server.address().port}/`;
if (args.serve) {
  console.log(`Serving ${url}; stop with Ctrl-C.`);
} else {
  const { MUTED } = await import('../tests/e2e/browsers.mjs');
  const playwright = await import('@playwright/test');
  const browser = await playwright[args.browser].launch(MUTED[args.browser] ?? {});
  try {
    const page = await browser.newPage();
    await page.goto(url);
    await page.click('#run');
    const handle = await page.waitForFunction(() => window.benchResult, null, {
      timeout: 0,
      polling: 500,
    });
    const result = {
      browser: `${args.browser} ${browser.version()}`,
      ...(await handle.jsonValue()),
    };
    const text = JSON.stringify(result, null, 2);
    console.log(text);
    if (args.out) writeFileSync(args.out, text + '\n');
    if (result.error) process.exitCode = 1;
  } finally {
    await browser.close();
    server.close();
  }
}
