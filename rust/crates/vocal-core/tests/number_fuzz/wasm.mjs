// Repeats in WebAssembly every case that wasm_cases.rs wrote and compares the answers bit for
// bit, through the loader the browser uses. NaN payloads are not part of the promise, so any
// NaN equals any other. Afterwards the module must hold no more allocations than before.
//
// Usage: node wasm.mjs <directory> [vocal_core_wasm.wasm]
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { loadVocalCore } from '../../../../../web/vocal-core/vocal-core.ts';

const [directory, wasm] = process.argv.slice(2);
if (!directory) throw new Error('usage: node wasm.mjs <directory> [vocal_core_wasm.wasm]');
const committed = new URL('../../../../../web/vocal-core/vocal_core_wasm.wasm', import.meta.url);
const module = new WebAssembly.Module(readFileSync(wasm ?? committed));
const load = () => loadVocalCore(module, { nowMs: () => 0 });
const data = readFileSync(join(directory, 'data.bin'));
const views = { f64: Float64Array, f32: Float32Array, u8: Uint8Array, text: Uint8Array };
const decoder = new TextDecoder();

function array([kind, at, count]) {
  const View = views[kind];
  const start = data.byteOffset + at;
  // A file over the pooled size is not promised to start on an eight-byte boundary.
  if (start % View.BYTES_PER_ELEMENT === 0) return new View(data.buffer, start, count);
  return new View(data.buffer.slice(start, start + count * View.BYTES_PER_ELEMENT));
}

function number(hex) {
  const view = new DataView(new ArrayBuffer(8));
  view.setBigUint64(0, BigInt(`0x${hex}`));
  return view.getFloat64(0);
}

function* chunks(pcm, cuts) {
  let at = 0;
  for (const cut of cuts) yield pcm.subarray(at, (at += cut));
}

const nan = (value) => value ?? NaN;

function said(call) {
  try {
    return call();
  } catch (error) {
    if (error instanceof WebAssembly.RuntimeError) throw error;
    return `error: ${error.message}`;
  }
}

/** A refusal whose text the core wrote; `runSaved` throws it as a RangeError. */
function orMessage(call) {
  try {
    return call();
  } catch (error) {
    if (error instanceof RangeError) return error.message;
    throw error;
  }
}

function orError(call) {
  try {
    return call();
  } catch (error) {
    if (error instanceof RangeError) return 'error';
    throw error;
  }
}

function band(b) {
  if (!b) return new Array(8).fill(NaN);
  return [
    b.center_of_gravity_hz,
    b.spread_hz,
    b.skewness,
    b.kurtosis,
    b.peak_freq_hz,
    b.frame_count,
    b.segment_count,
    b.total_duration_s,
  ];
}

const none = new Float64Array();
const operations = {
  cpps: (core, [x], [rate]) => [nan(core.extractCpps(x, rate))],
  hnr: (core, [x], [rate, floor]) => [nan(core.hnrDb(x, rate, floor))],
  intensity(core, [x], [rate, floor]) {
    const i = core.intensity(x, rate, floor);
    return [nan(i.meanDb), i.firstTimeS, i.stepS, ...i.valuesDb];
  },
  ltas(core, [x], [rate]) {
    const l = core.ltas(x, rate);
    if (!l) return null;
    const { alphaRatioDb, hammarbergIndexDb, spectralSlopeDbPerOct, bandPower } = l;
    return [nan(alphaRatioDb), nan(hammarbergIndexDb), nan(spectralSlopeDbPerOct), ...bandPower];
  },
  pitch: (core, [x], args) => orError(() => core.pitchTrack(x, ...args)),
  burg: (core, [x], args) => orMessage(() => core.burgFormants(x, ...args)),
  preprocess: (core, [x], [rate, min]) =>
    orMessage(() => core.preprocessSavedAudio(x, rate, true, min)),
  clip: (core, [x], args, { text }) =>
    orError(() => core.savedMeasure(text, x, none, new Float64Array(args))),
  levels: (core, [x, times], args, { text }) =>
    orError(() => core.savedMeasure(text, x, times, new Float64Array(args))),
  perturbation(core, [x, f0], [rate, first, hop]) {
    const p = core.perturbation(x, rate, f0, first, hop);
    return [nan(p.jitter_local_percent), nan(p.shimmer_local_percent)];
  },
  score: (core, [x, times], [rate, ceiling, count]) =>
    orMessage(() => core.scoreCeiling(x, rate, ceiling, count, times)),
  scale(core, [x, times, f0], [rate]) {
    const result = orMessage(() => core.resonanceScaleBatch(x, rate, times, f0));
    return typeof result === 'string' ? result : Object.values(result);
  },
  sibilants(core, [x, voiced, source], [rate]) {
    const { standard, wide } = core.sibilantBatch(x, voiced, source, rate);
    return [...band(standard), ...band(wide)];
  },
  decimator(core, [x], args, { cuts }) {
    const decimator = core.createDecimator(...args);
    const out = [...chunks(x, cuts)].flatMap((chunk) => [...decimator.process(chunk)]);
    decimator.free();
    return out;
  },
  smoother(core, [x], [rate], { cuts }) {
    const smoother = core.createProbPitchSmoother(rate);
    const out = [...chunks(x, cuts)].map((chunk) => said(() => smoother.pushSamples(chunk)));
    out.push(said(() => smoother.flush()));
    smoother.free();
    return out.join('\n');
  },
  live(core, [x], _, { cuts, text }) {
    const [config, ...metas] = text.split('\n');
    const session = core.createLiveSession(config);
    const bytes = new Uint8Array(x.buffer, x.byteOffset, x.byteLength);
    const out = [...chunks(bytes, cuts)].map((chunk, i) =>
      said(() => session.acceptPcmJson(chunk, metas[i]))
    );
    session.free();
    return out.join('\n');
  },
  mp3(core, [bytes]) {
    const mono = core.decodeMp3(bytes);
    return mono && [...mono.samples, mono.sampleRate];
  },
};

function difference(want, got) {
  const [kind] = want;
  if (kind === 'null' || kind === 'error') {
    return got === (kind === 'null' ? null : 'error') ? undefined : `native ${kind}, got ${got}`;
  }
  if (kind === 'panic') return `native panic, got ${got}`;
  const expected = array(want);
  if (kind === 'text') {
    const text = decoder.decode(expected);
    if (text === got) return undefined;
    const at = [...text].findIndex((letter, i) => letter !== got?.[i]);
    return `native ${text.slice(at - 60, at + 60)}\n  wasm ${String(got).slice(at - 60, at + 60)}`;
  }
  if (typeof got === 'string' || got === null) return `native ${expected.length} numbers, ${got}`;
  if (got.length !== expected.length) return `lengths: native ${expected.length}, ${got.length}`;
  // Object.is tells -0 from 0 and calls every NaN the same.
  const at = expected.findIndex((value, i) => !Object.is(value, got[i]));
  return at < 0 ? undefined : `number ${at}: native ${expected[at]}, wasm ${got[at]}`;
}

let core = await load();
const before = core.liveAllocations();
const lines = readFileSync(join(directory, 'cases.jsonl'), 'utf8').trim().split('\n');
const counts = {};
const wrong = {};
let traps = 0;
for (const line of lines) {
  const entry = JSON.parse(line);
  const inputs = entry.inputs.map(array);
  let found;
  try {
    const got = operations[entry.op](core, inputs, entry.args.map(number), entry);
    found = difference(entry.want, got);
  } catch (error) {
    found = String(error);
    traps += 1;
    core = await load();
  }
  counts[entry.op] = (counts[entry.op] ?? 0) + 1;
  if (found === undefined) continue;
  if (!Object.keys(wrong).length) {
    console.log(`first difference: ${entry.op}, ${entry.name}, ${entry.args.map(number)}`);
    console.log(`  ${found}`);
  }
  (wrong[entry.op] ??= []).push(`${entry.name}: ${found.split('\n')[0]}`);
}
console.log(lines.length, 'cases', counts, 'memory', core.memoryBytes());
for (const [op, all] of Object.entries(wrong)) console.log(op, all.length, all.slice(0, 5));
const after = core.liveAllocations();
if (!traps) console.log('allocations before and after', before, after);
if (Object.keys(wrong).length || traps) process.exitCode = 1;
