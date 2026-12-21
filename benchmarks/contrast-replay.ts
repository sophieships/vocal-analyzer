/** Read the native trials one at a time. Only identical native and WebAssembly results can
 * contribute to the summary. The input PCM and per-frame readings never leave this process pair. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createInterface } from 'node:readline';
import type { Contracts } from '../web/app/application/contracts';
import type { SnapshotMatchReading } from '../web/app/application/vowel-snapshot';
import { loadVocalCore, type VocalCore } from '../web/vocal-core/vocal-core';
import { alignFrames, compareVowels } from './contrast-vowels';

type Frame = Contracts['RealtimePacket']['frame'];
type Trial = {
  config: { sample_rate_hz: number };
  hop: number;
  blocks: [string, string, string];
  native:
    | { error: string }
    | { calibration: unknown; frames: [Frame, SnapshotMatchReading | null][] };
};

function replay(core: VocalCore, { config, hop, blocks, native }: Trial) {
  const rate = config.sample_rate_hz;
  const [glide, a, b] = blocks.map(
    (value) => new Float32Array(Uint8Array.from(Buffer.from(value, 'base64')).buffer)
  );
  const snapshot = core.createSnapshotSession(rate);
  const live = core.createLiveSession(JSON.stringify(config));
  try {
    snapshot.startCalibration();
    for (let i = 0; i < glide.length; i += hop) snapshot.acceptSamples(glide.subarray(i, i + hop));
    if ('error' in native) {
      assert.throws(() => snapshot.finishCalibration(), { message: native.error });
      return { reason: 'calibration', shiftPct: null };
    }
    assert.deepEqual(JSON.parse(snapshot.finishCalibration()), native.calibration);
    const matches: (SnapshotMatchReading | null)[] = [];
    for (const samples of [a, b]) {
      for (let i = 0; i < samples.length; i += hop) {
        const chunk = samples.subarray(i, i + hop);
        const stamp = (matches.length * hop) / rate;
        const pcm = new Uint8Array(chunk.buffer, chunk.byteOffset, chunk.byteLength);
        const json = live.acceptPcmJson(pcm, JSON.stringify({ timestamp_s: stamp }));
        const packets: Contracts['RealtimePacket'][] = JSON.parse(json);
        assert.equal(packets.length, 1);
        const frame = packets[0].frame;
        const match: SnapshotMatchReading | null = JSON.parse(snapshot.acceptSamples(chunk)).match;
        assert.deepEqual([frame, match], native.frames[matches.length]);
        matches.push(match);
      }
    }
    assert.equal(matches.length, native.frames.length);
    const aligned = alignFrames(
      native.frames.map(([frame]) => frame),
      matches,
      false,
      hop / rate
    );
    return compareVowels(aligned.slice(0, a.length / hop), aligned.slice(a.length / hop));
  } finally {
    snapshot.free();
    live.free();
  }
}

async function main() {
  const bytes = readFileSync('web/vocal-core/vocal_core_wasm.wasm');
  const core = await loadVocalCore(await WebAssembly.compile(bytes), { nowMs: () => 0 });
  for await (const line of createInterface({ input: process.stdin })) {
    const result = replay(core, JSON.parse(line));
    assert.deepEqual(core.liveAllocations(), { count: 0, bytes: 0 });
    process.stdout.write(JSON.stringify(result) + '\n');
  }
}

void main();
