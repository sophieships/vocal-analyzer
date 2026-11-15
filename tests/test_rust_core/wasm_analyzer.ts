// Runs live sessions in the WebAssembly core, loaded through web/vocal-core/vocal-core.ts
// as the browser loads it, for test_wasm_bit_identity.py.
//
// Usage:
//   node wasm_analyzer.ts sessions <vocal_core_wasm.wasm> <manifest.json> <output.json> [real-clock]
//   node wasm_analyzer.ts memory <vocal_core_wasm.wasm> <config.json> <output.json>
//
// sessions: each manifest entry gives a configuration JSON, a file of PCM frames
// concatenated and each frame's byte length and metadata JSON. The output gives, per
// entry, the session's normalized configuration or creation error and each frame's
// packets JSON or error, as {"ok": text} or {"error": message}. The clock reads 0 ms
// unless real-clock is given, which keeps the loader's default performance.now().
//
// memory: 600 s of a voiced 48 kHz signal in 20 ms frames through one session, and the
// module's size and memory at the first packet and at 60, 300 and 600 s.
import { readFileSync, writeFileSync } from 'node:fs';

import { loadVocalCore, type VocalCore } from '../../web/vocal-core/vocal-core.ts';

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

function runSessions(core: VocalCore, sessions: Session[]): unknown[] {
  return sessions.map((entry) => {
    let session;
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

const [mode, wasmPath, inputPath, outputPath, clock] = process.argv.slice(2);
if (wasmPath === undefined || inputPath === undefined || outputPath === undefined) {
  throw new Error('usage: node wasm_analyzer.ts sessions|memory <wasm> <input.json> <output.json> [real-clock]');
}
const wasm = readFileSync(wasmPath);
const module = new WebAssembly.Module(wasm);
const core = await loadVocalCore(module, clock === 'real-clock' ? {} : { nowMs: () => 0 });
const input = readFileSync(inputPath, 'utf8');
const result =
  mode === 'memory' ? runMemory(core, wasm.length, input) : runSessions(core, JSON.parse(input) as Session[]);
writeFileSync(outputPath, JSON.stringify(result));
