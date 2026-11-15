// Runs live sessions in the WebAssembly core, loaded through web/vocal-core/vocal-core.ts
// as the browser loads it, for test_wasm_bit_identity.py.
//
// Usage: node wasm_analyzer.ts <mode> <vocal_core_wasm.wasm> <input> <output.json>
//
// sessions: the input is {"clock", "sessions"}. Each session gives a configuration JSON, a
// file of PCM frames concatenated and each frame's byte length and metadata JSON. The
// output gives, per session, its normalized configuration or creation error and each
// frame's packets JSON or error, as {"ok": text} or {"error": message}. The clock is
// "fixed" (0 ms) or "real" (the loader's default performance.now()).
//
// The other modes take a configuration JSON as input:
// memory: 600 s of a voiced 48 kHz signal in 20 ms frames through one session, with the
//   module's size and memory at the first packet and at 60, 300 and 600 s.
// clock-errors: 3,000 frames with a clock that throws, one with a working clock, and one
//   with a clock that reads NaN.
// reentry: a clock that frees its own session, and one that feeds it again.
import { readFileSync, writeFileSync } from 'node:fs';

import { loadVocalCore, type LiveSession, type VocalCore } from '../../web/vocal-core/vocal-core.ts';

interface Session {
  config: string;
  pcm: string;
  frames: { bytes: number; meta: string }[];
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

function runSessions(core: VocalCore, sessions: Session[]): unknown[] {
  return sessions.map((entry) => {
    let session: LiveSession;
    try {
      session = core.createLiveSession(entry.config);
    } catch (error) {
      return { config: { error: (error as Error).message }, frames: [] };
    }
    const pcm = new Uint8Array(readFileSync(entry.pcm));
    let start = 0;
    const frames = entry.frames.map(({ bytes, meta }) => {
      const frame = pcm.subarray(start, start + bytes);
      start += bytes;
      return outcome(() => session.acceptPcmJson(frame, meta));
    });
    session.free();
    return { config: { ok: session.config }, frames };
  });
}

const RATE_HZ = 48_000;
const FRAME = 960;
const CHECKPOINTS_S = [60, 300, 600];

/** A 220 Hz tone with eight harmonics, a 0.5 Hz vibrato of 30 cents, and 1 s pauses every 4 s. */
function voicedFrame(index: number): Uint8Array {
  const samples = new Float32Array(FRAME);
  for (let n = 0; n < FRAME; n += 1) {
    const t = (index * FRAME + n) / RATE_HZ;
    if (t % 4 >= 3) {
      continue;
    }
    // Phase of 220 Hz * 2^(0.025 sin(2 pi 0.5 t)), integrated to first order.
    const phase = 2 * Math.PI * 220 * t + 0.025 * Math.LN2 * 220 * (1 - Math.cos(Math.PI * t)) / 0.5;
    let value = 0;
    for (let k = 1; k <= 8; k += 1) {
      value += (0.3 / k) * Math.sin(k * phase);
    }
    samples[n] = value;
  }
  return new Uint8Array(samples.buffer);
}

function runMemory(core: VocalCore, wasmBytes: number, config: string): unknown {
  const session = core.createLiveSession(config);
  const report: Record<string, number> = { module_bytes: wasmBytes };
  const started = performance.now();
  let packets = 0;
  for (let index = 0; index < (CHECKPOINTS_S.at(-1)! * RATE_HZ) / FRAME; index += 1) {
    const meta = JSON.stringify({ timestamp_s: (index * FRAME) / RATE_HZ });
    const count = (JSON.parse(session.acceptPcmJson(voicedFrame(index), meta)) as unknown[]).length;
    if (packets === 0 && count > 0) {
      report.first_packet = core.memoryBytes();
    }
    packets += count;
    const seconds = ((index + 1) * FRAME) / RATE_HZ;
    if (CHECKPOINTS_S.includes(seconds)) {
      report[`after_${seconds}_s`] = core.memoryBytes();
    }
  }
  session.free();
  report.packets = packets;
  report.elapsed_ms = performance.now() - started;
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
    const result = outcome(() => session.acceptPcmJson(silence, JSON.stringify({ timestamp_s: index * 0.02 })));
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

const [mode, wasmPath, inputPath, outputPath] = process.argv.slice(2);
if (wasmPath === undefined || inputPath === undefined || outputPath === undefined) {
  throw new Error('usage: node wasm_analyzer.ts <mode> <wasm> <input> <output.json>');
}
const wasm = readFileSync(wasmPath);
const input = readFileSync(inputPath, 'utf8');
const sessions = mode === 'sessions' ? (JSON.parse(input) as { clock: string; sessions: Session[] }) : undefined;
const options = sessions?.clock === 'real' ? {} : { nowMs: () => clock.next() };
const core = await loadVocalCore(new WebAssembly.Module(wasm), options);
const runs: Record<string, () => unknown> = {
  sessions: () => runSessions(core, sessions!.sessions),
  memory: () => runMemory(core, wasm.length, input),
  'clock-errors': () => runClockErrors(core, input),
  reentry: () => runReentry(core, input),
};
const run = runs[mode ?? ''];
if (run === undefined) {
  throw new Error(`unknown mode ${mode}`);
}
writeFileSync(outputPath, JSON.stringify(run()));
