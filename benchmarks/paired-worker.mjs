// One browser per Node process so each RSS sample covers only that browser's descendants.
import { execFile } from 'node:child_process';
import { readFileSync } from 'node:fs';
import * as playwright from 'playwright';
import { MUTED } from '../tests/e2e/browsers.mjs';

function workerMain() {
  let core;
  let ptr;
  const decoder = new TextDecoder();
  self.onmessage = async ({ data }) => {
    const start = performance.now();
    let size = 0;
    if (data.bytes) {
      const { instance } = await WebAssembly.instantiate(data.bytes);
      core = instance.exports;
    } else if (data.begin) {
      ptr = core.begin();
    } else if (data.pcm) {
      const samples = data.pcm;
      new Float64Array(core.memory.buffer, ptr, samples.length).set(samples);
      size = core.push(samples.length);
    } else if (data.finish) {
      size = core.finish();
    } else {
      core.reset();
    }
    const reading = size
      ? decoder.decode(new Uint8Array(core.memory.buffer, core.result_ptr(), size))
      : null;
    self.postMessage({
      reading,
      compute: performance.now() - start,
      live: core.live_allocation_bytes(),
      count: core.live_allocation_count(),
      linear: core.memory.buffer.byteLength,
    });
  };
}

async function replay({ script, wasm, audio, rate }) {
  const url = URL.createObjectURL(new Blob([script], { type: 'text/javascript' }));
  const worker = new Worker(url);
  function decode(text) {
    const raw = atob(text);
    const bytes = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
    return bytes.buffer;
  }
  let peak = 0;
  function send(data, transfer, due) {
    return new Promise((resolve, reject) => {
      const timeout = setTimeout(() => reject(Error('Worker response timed out')), 10000);
      const fail = (error) => {
        clearTimeout(timeout);
        reject(error);
      };
      worker.onerror = (error) => fail(Error(error.message));
      worker.onmessage = ({ data }) => {
        const received = performance.now();
        clearTimeout(timeout);
        peak = Math.max(peak, data.live);
        resolve({
          ...data,
          latency: received - due,
          backlog: posted - due,
          roundTrip: received - posted,
        });
      };
      const posted = performance.now();
      worker.postMessage(data, transfer);
    });
  }
  async function trial(holds) {
    const packets = [],
      updates = [],
      flush = [];
    await send({ begin: true }, [], performance.now());
    let offset = 0;
    const start = performance.now();
    for (const [index, hold] of holds.entries()) {
      const hop = rate / 50;
      for (let i = 0; i < hold.length; i += hop) {
        const end = Math.min(i + hop, hold.length);
        const due = start + (1000 * (offset + end)) / rate;
        // Never restart the clock after a slow reply. The next packet inherits the delay.
        while (performance.now() < due)
          await new Promise((resolve) => setTimeout(resolve, due - performance.now()));
        const pcm = hold.slice(i, end);
        const { reading, compute, backlog, roundTrip, latency } = await send(
          { pcm },
          [pcm.buffer],
          due
        );
        packets.push({ compute, backlog, roundTrip, latency });
        if (reading !== null) {
          if (index !== 1 || JSON.parse(reading).ms !== (end * 1000) / rate)
            throw Error('Unexpected update time');
          updates.push({ reading, latency });
        }
      }
      offset += hold.length;
      const done = await send({ finish: true }, [], start + (1000 * offset) / rate);
      if ((done.reading === null) !== (index === 0)) throw Error('Unexpected finalization');
      flush.push(done);
    }
    return { packets, updates, flush };
  }
  try {
    const pairs = audio.map((pair) => pair.map((text) => new Float32Array(decode(text))));
    const bytes = decode(wasm);
    const initial = await send({ bytes }, [bytes], performance.now());
    await window.setPlayback(true);
    const trials = [];
    for (const [a, b] of pairs) {
      trials.push(await trial([a, b]), await trial([b, a]));
    }
    await window.setPlayback(false);
    const released = await send({ reset: true }, [], performance.now());
    if (released.live || released.count) throw Error('Paired worker retained allocations');
    return { trials, initial, peak, released };
  } finally {
    worker.terminate();
    URL.revokeObjectURL(url);
  }
}

function sampleRss() {
  return new Promise((resolve, reject) => {
    const ps = execFile(
      'ps',
      ['-axo', 'pid=,ppid=,rss='],
      { maxBuffer: 4194304 },
      (error, stdout) => {
        if (error) return reject(error);
        const children = new Map();
        for (const line of stdout.trim().split('\n')) {
          const [pid, parent, kib] = line.trim().split(/\s+/).map(Number);
          if (pid === ps.pid) continue;
          if (!children.has(parent)) children.set(parent, []);
          children.get(parent).push({ pid, kib });
        }
        function total(parent) {
          return (children.get(parent) ?? []).reduce(
            (sum, { pid, kib }) => sum + kib + total(pid),
            0
          );
        }
        resolve(total(process.pid));
      }
    );
  });
}

const engine = process.argv[2];
const input = JSON.parse(readFileSync(0, 'utf8'));
const browser = await playwright[engine].launch(MUTED[engine] ?? {});
try {
  const page = await browser.newPage();
  const initialRss = await sampleRss();
  let peakRss = initialRss,
    playbackRss = 0,
    samples = 1;
  let playing = false;
  async function recordRss() {
    const rss = await sampleRss();
    peakRss = Math.max(peakRss, rss);
    if (playing) playbackRss = Math.max(playbackRss, rss);
    samples++;
  }
  await page.exposeFunction('setPlayback', async (active) => {
    playing = active;
    if (active) await recordRss();
  });
  const timer = setInterval(recordRss, 250);
  try {
    const script = '(' + workerMain.toString() + ')()';
    const result = await page.evaluate(replay, { script, ...input });
    console.log(
      JSON.stringify({
        version: browser.version(),
        initialRss,
        peakRss,
        playbackRss,
        samples,
        ...result,
      })
    );
  } finally {
    clearInterval(timer);
  }
} finally {
  await browser.close();
}
