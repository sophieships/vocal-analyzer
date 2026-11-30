// Runs live sessions in the WebAssembly core, loaded through web/vocal-core/vocal-core.ts
// as the browser loads it, for test_wasm_bit_identity.py.
//
// Usage: node wasm_analyzer.ts <mode> <vocal_core_wasm.wasm> <input> <output.json>
//
// sessions: the input is {"clock", "sessions"}. Each session gives a configuration JSON, a
// file of PCM frames concatenated and each frame's byte length and metadata JSON. The
// output gives, per session, its normalized configuration or creation error and each
// frame's packets JSON or error, as {"ok": text} or {"error": message}. The clock is
// "fixed" (0 ms), "real" (the loader's default performance.now()), "squares" (the nth
// reading of a session is n * n ms) or "failing" (the nth reading of a session is 100 + n
// ms, a frame's "throws" lists the readings of its call that throw Error("clock-<k>")
// instead, k counted from 0 in that call, and each frame's outcome adds its "reads").
//
// The other modes take a configuration JSON as input:
// memory: 300 s of a voiced 48 kHz signal in 20 ms frames through one session, with the
//   module's size, memory and live allocations between two successful calls at 60 and 300 s.
// cycles: the live allocations before the first session, and after one and after 100
//   sessions created and freed.
// clock-errors: 3,000 frames with a clock that throws, one with a working clock, and one
//   with a clock that reads NaN.
// reentry: a clock that frees its own session, and one that feeds it again.
// clock-identity: a clock that throws "first" and then "second" in one call, and a clock
//   whose call throws "outer" and then runs a second session's call, whose clock throws
//   "inner"; then a call on each session with a working clock.
import { readFileSync, writeFileSync } from 'node:fs';

import {
  loadVocalCore,
  type LiveSession,
  type VocalCore,
} from '../../web/vocal-core/vocal-core.ts';

interface Session {
  config: string;
  pcm: string;
  frames: { bytes: number; meta: string; throws?: number[] }[];
}

type Outcome = { ok: string } | { error: string };

function outcome(call: () => string): Outcome {
  try {
    return { ok: call() };
  } catch (error) {
    return { error: (error as Error).message };
  }
}

/** A clock the runner can script: `next` gives each reading. */
const clock = { next: (): number => 0 };

function runSessions(core: VocalCore, sessions: Session[], kind: string): unknown[] {
  return sessions.map((entry) => {
    let reads = 0;
    let callReads = 0;
    let throws: number[] = [];
    if (kind === 'squares') {
      clock.next = () => {
        const n = reads;
        reads += 1;
        return n * n;
      };
    }
    if (kind === 'failing') {
      clock.next = () => {
        const [n, k] = [reads, callReads];
        reads += 1;
        callReads += 1;
        if (throws.includes(k)) {
          throw new Error(`clock-${k}`);
        }
        return 100 + n;
      };
    }
    let session: LiveSession;
    try {
      session = core.createLiveSession(entry.config);
    } catch (error) {
      return { config: { error: (error as Error).message }, frames: [] };
    }
    const pcm = new Uint8Array(readFileSync(entry.pcm));
    let start = 0;
    const frames = entry.frames.map(({ bytes, meta, throws: failing = [] }) => {
      const frame = pcm.subarray(start, start + bytes);
      start += bytes;
      callReads = 0;
      throws = failing;
      const result = outcome(() => session.acceptPcmJson(frame, meta));
      return kind === 'failing' ? { ...result, reads: callReads } : result;
    });
    session.free();
    return { config: { ok: session.config }, frames };
  });
}

const RATE_HZ = 48_000;
const FRAME = 960;
const CHECKPOINTS_S = [60, 300];

/** Uniform noise of RMS 5.6e-4 (-65 dBFS), a hash of the sample index. */
function roomNoise(sample: number): number {
  let hash = Math.imul(sample ^ 0x9e3779b9, 0x85ebca6b);
  hash = Math.imul(hash ^ (hash >>> 13), 0xc2b2ae35);
  hash ^= hash >>> 16;
  return ((hash >>> 0) / 2 ** 32 - 0.5) * 1.94e-3;
}

/**
 * A 220 Hz tone with eight harmonics and a 0.5 Hz vibrato of 30 cents, with a 1 s pause of
 * room noise at -65 dBFS every 4 s. The voicing gate keeps the levels of the last 500
 * unvoiced packets, however old; each pause adds 50, so that history is full by 40 s.
 */
function voicedFrame(index: number): Uint8Array {
  const samples = new Float32Array(FRAME);
  for (let n = 0; n < FRAME; n += 1) {
    const sample = index * FRAME + n;
    const t = sample / RATE_HZ;
    if (t % 4 >= 3) {
      samples[n] = roomNoise(sample);
      continue;
    }
    // Phase of 220 Hz * 2^(0.025 sin(2 pi 0.5 t)), integrated to first order.
    const phase =
      2 * Math.PI * 220 * t + (0.025 * Math.LN2 * 220 * (1 - Math.cos(Math.PI * t))) / 0.5;
    let value = 0;
    for (let k = 1; k <= 8; k += 1) {
      value += (0.3 / k) * Math.sin(k * phase);
    }
    samples[n] = value;
  }
  return new Uint8Array(samples.buffer);
}

/**
 * A checkpoint frame goes in as two successful calls, its first two samples, which start
 * its packet, and then the rest, which completes none; the reading follows the second. At
 * every reading the session's wire buffers therefore hold the same: the PCM buffer at the
 * 3,840-byte capacity a full frame gave it, the metadata JSON padded to 48 bytes and the
 * output "[]". No call of the run is rejected, so no error path runs before a reading.
 */
const HEAD_BYTES = 2 * 4;

function reading(core: VocalCore): Record<string, number> {
  const { count, bytes } = core.liveAllocations();
  return { memory: core.memoryBytes(), allocations: count, allocated_bytes: bytes };
}

function paddedMeta(timestampS: number): string {
  return JSON.stringify({ timestamp_s: timestampS }).padEnd(48);
}

function runMemory(core: VocalCore, wasmBytes: number, config: string): unknown {
  const session = core.createLiveSession(config);
  const report: Record<string, unknown> = { module_bytes: wasmBytes };
  const started = performance.now();
  let packets = 0;
  const accept = (pcm: Uint8Array, timestampS: number): number => {
    const count = (JSON.parse(session.acceptPcmJson(pcm, paddedMeta(timestampS))) as unknown[])
      .length;
    packets += count;
    return count;
  };
  for (let index = 0; index < (CHECKPOINTS_S.at(-1)! * RATE_HZ) / FRAME; index += 1) {
    const timestampS = (index * FRAME) / RATE_HZ;
    const frame = voicedFrame(index);
    const seconds = ((index + 1) * FRAME) / RATE_HZ;
    if (!CHECKPOINTS_S.includes(seconds)) {
      accept(frame, timestampS);
      continue;
    }
    accept(frame.subarray(0, HEAD_BYTES), timestampS);
    if (accept(frame.subarray(HEAD_BYTES), timestampS + HEAD_BYTES / 4 / RATE_HZ) !== 0) {
      throw new Error(`The end of the frame at ${seconds} s gave a packet.`);
    }
    report[`after_${seconds}_s`] = reading(core);
  }
  session.free();
  report.packets = packets;
  report.elapsed_ms = performance.now() - started;
  return report;
}

function runCycles(core: VocalCore, config: string): unknown {
  const report: Record<string, unknown> = { before: reading(core) };
  for (let cycle = 1; cycle <= 100; cycle += 1) {
    const session = core.createLiveSession(config);
    session.acceptPcmJson(new Uint8Array(FRAME * 4), '{"timestamp_s": 0}');
    session.free();
    if (cycle === 1 || cycle === 100) {
      report[`after_${cycle}`] = reading(core);
    }
  }
  return report;
}

function runClockErrors(core: VocalCore, config: string): unknown {
  const session = core.createLiveSession(config);
  const silence = new Uint8Array(FRAME * 4);
  clock.next = () => {
    throw new Error('clock stopped');
  };
  const errors: Record<string, number> = {};
  for (let index = 0; index < 3000; index += 1) {
    const result = outcome(() =>
      session.acceptPcmJson(silence, JSON.stringify({ timestamp_s: index * 0.02 }))
    );
    const key = 'ok' in result ? 'returned' : result.error;
    errors[key] = (errors[key] ?? 0) + 1;
  }
  clock.next = () => 0;
  const recovered = outcome(() => session.acceptPcmJson(silence, '{"timestamp_s": 60}'));
  clock.next = () => Number.NaN;
  const nan = outcome(() => session.acceptPcmJson(silence, '{"timestamp_s": 60.02}'));
  session.free();
  return { errors, recovered, nan };
}

function runReentry(core: VocalCore, config: string): unknown {
  const silence = new Uint8Array(FRAME * 4);
  const report: Record<string, unknown> = {};
  for (const nested of ['free', 'accept'] as const) {
    const session = core.createLiveSession(config);
    let inner: Outcome | undefined;
    clock.next = () => {
      inner ??= outcome(() => {
        if (nested === 'free') {
          session.free();
          return 'freed';
        }
        return session.acceptPcmJson(silence, '{"timestamp_s": 0.02}');
      });
      return 0;
    };
    const outer = outcome(() => session.acceptPcmJson(silence, '{"timestamp_s": 0}'));
    clock.next = () => 0;
    const next = outcome(() => session.acceptPcmJson(silence, '{"timestamp_s": 0.02}'));
    const freed = outcome(() => {
      session.free();
      return 'freed';
    });
    report[nested] = { inner, outer, next, freed };
  }
  return report;
}

function runClockIdentity(core: VocalCore, config: string): unknown {
  const silence = new Uint8Array(FRAME * 4);
  const session = core.createLiveSession(config);
  let reads = 0;
  clock.next = () => {
    reads += 1;
    throw new Error(reads === 1 ? 'first' : 'second');
  };
  const first = outcome(() => session.acceptPcmJson(silence, '{"timestamp_s": 0}'));
  session.free();
  const sessions = [core.createLiveSession(config), core.createLiveSession(config)] as const;
  let outerReads = 0;
  let nested = false;
  let inner: Outcome | undefined;
  clock.next = () => {
    if (nested) {
      throw new Error('inner');
    }
    outerReads += 1;
    if (outerReads === 1) {
      throw new Error('outer');
    }
    if (outerReads === 2) {
      nested = true;
      inner = outcome(() => sessions[1].acceptPcmJson(silence, '{"timestamp_s": 0}'));
      nested = false;
    }
    return 0;
  };
  const outer = outcome(() => sessions[0].acceptPcmJson(silence, '{"timestamp_s": 0}'));
  clock.next = () => 0;
  const next = sessions.map((entry) =>
    outcome(() => entry.acceptPcmJson(silence, '{"timestamp_s": 0.02}'))
  );
  for (const entry of sessions) {
    entry.free();
  }
  return { first, nested: { inner, outer, next } };
}

const [mode, wasmPath, inputPath, outputPath] = process.argv.slice(2);
if (wasmPath === undefined || inputPath === undefined || outputPath === undefined) {
  throw new Error('usage: node wasm_analyzer.ts <mode> <wasm> <input> <output.json>');
}
const wasm = readFileSync(wasmPath);
const input = readFileSync(inputPath, 'utf8');
const sessions =
  mode === 'sessions' ? (JSON.parse(input) as { clock: string; sessions: Session[] }) : undefined;
const options = sessions?.clock === 'real' ? {} : { nowMs: () => clock.next() };
const core = await loadVocalCore(new WebAssembly.Module(wasm), options);
const runs: Record<string, () => unknown> = {
  sessions: () => runSessions(core, sessions!.sessions, sessions!.clock),
  memory: () => runMemory(core, wasm.length, input),
  cycles: () => runCycles(core, input),
  'clock-errors': () => runClockErrors(core, input),
  reentry: () => runReentry(core, input),
  'clock-identity': () => runClockIdentity(core, input),
};
const run = runs[mode ?? ''];
if (run === undefined) {
  throw new Error(`unknown mode ${mode}`);
}
writeFileSync(outputPath, JSON.stringify(run()));
