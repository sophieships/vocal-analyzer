/**
 * TypeScript bindings for the module built by `make rust-wasm`. Allocations can grow
 * linear memory and detach typed arrays. Create views after allocating and copy
 * results before the next allocation.
 *
 * The only import, `vocal_core.now_ms()`, supplies monotonic milliseconds for live
 * latency. Throwing through WASM skips Rust cleanup, so the loader substitutes 0
 * and rethrows the first clock error after the call. As in Python, a failed end
 * reading produces negative latency and stops the call. During a clock callback,
 * the active session rejects `free` and recursive `acceptPcmJson`.
 */

import { EXPORTED_FUNCTIONS, encoder, lastError, optional, read, write } from './abi.ts';
import type { CoreExports, Measurement } from './abi.ts';
import {
  WasmDecimator,
  WasmLiveSession,
  WasmProbPitchSmoother,
  WasmSnapshotSession,
} from './sessions.ts';
import type { ClockFailure } from './sessions.ts';

/** Streaming anti-alias decimator; see `rust/crates/vocal-core/src/resampling.rs`. */
export interface Decimator {
  readonly outputRateHz: number;
  /** Decimate one chunk, continuing from the previous one. */
  process(samples: Float32Array | Float64Array): Float32Array;
  /** Release the decimator's memory; later calls throw. */
  free(): void;
}

/** A live analysis session; see `rust/crates/vocal-core/src/session.rs`. */
export interface LiveSession {
  /** The normalized configuration, `json.dumps(RealtimeConfig.to_dict())`. */
  readonly config: string;
  /**
   * `accept_pcm_json`: interleaved little-endian float32 PCM and its metadata JSON in,
   * the packets' JSON array out. Throws an `Error` with the core's message.
   */
  acceptPcmJson(pcm: Uint8Array, metaJson: string): string;
  /** Release the session's memory; later calls throw. */
  free(): void;
}

/** A personal vowel snapshot session; see `rust/crates/vocal-core/src/resonance_snapshot.rs`. */
export interface SnapshotSession {
  startCalibration(): void;
  finishCalibration(): string;
  clear(): void;
  resetInput(): void;
  acceptSamples(samples: Float32Array): string;
  free(): void;
}

/** Streaming fixed-lag probabilistic pitch smoother; see `rust/crates/vocal-core/src/prob_pitch_stream.rs`. */
interface ProbPitchSmoother {
  pushSamples(samples: Float64Array | Float32Array): string;
  flush(): string;
  reset(): void;
  free(): void;
}

type Mono = Float32Array | Float64Array;

interface SavedScale {
  scale: number;
  interval_low: number;
  interval_high: number;
  voiced_s: number;
  fit_rms_db: number;
  template_variety: number;
}

interface SibilantBand {
  center_of_gravity_hz: number;
  spread_hz: number;
  skewness: number;
  kurtosis: number;
  peak_freq_hz: number;
  frame_count: number;
  segment_count: number;
  total_duration_s: number;
}

export interface VocalCore {
  /** Empty output means the validated source can be reused at its original rate. */
  preprocessSavedAudio(pcm: Mono, rate: number, enabled: boolean, min?: number): Float64Array;
  scoreCeiling(
    samples: Mono,
    rate: number,
    ceiling: number,
    count: number,
    times: Float64Array
  ): Float64Array;
  savedMeasure(name: Measurement, x: Mono, y: Mono, args: Mono): Float64Array;
  /** Packed rows of time_s, F1–F5 and BW1–BW5 in Hz. Missing pairs are zero. */
  burgFormants(
    samples: Mono,
    sampleRate: number,
    maxFormantHz?: number,
    maxNumFormants?: number
  ): Float64Array;
  /** Use a 10 ms pitch track including unvoiced frames. A string is a withholding reason. */
  resonanceScaleBatch(
    samples: Mono,
    sampleRate: number,
    pitchTimesS: Float64Array,
    pitchF0Hz: Float64Array
  ): SavedScale | string;
  // Run whole-recording batches in a disposable WASM instance separate from the
  // live Practice worker. Linear memory retains its peak size after batch_free.
  pitchTrack(
    this: void,
    pcm: Float64Array,
    rate: number,
    floor: number,
    ceiling: number,
    hop: number,
    window: number
  ): Float64Array;
  decodeMp3(bytes: Uint8Array): { samples: Float32Array; sampleRate: number } | null;
  /** Regular F0 contour in Hz with zeros for unvoiced frames. */
  perturbation(
    pcm: Float64Array,
    rate: number,
    f0: Float64Array,
    firstS: number,
    hopS: number
  ): {
    jitter_local_percent: number | null;
    shimmer_local_percent: number | null;
  };
  /** Aligned mono inputs and sorted voiced times in seconds. */
  sibilantBatch(
    pcm16kHz: Float64Array,
    voiced: Float64Array,
    source: Mono,
    sourceRate: number,
    windows?: Float64Array
  ): {
    standard: SibilantBand | null;
    wide: SibilantBand | null;
  };
  exerciseLibraryJson(this: void, request: string): string;
  exerciseTargetProfileJson(this: void, request: string): string;
  /** Smoothed cepstral peak prominence in dB, or null for an undefined measurement. */
  extractCpps(samples: Mono, sampleRateHz: number): number | null;
  goalProfileJson(this: void, request: string): string;
  savedStage2Json(this: void, request: string, samples?: Mono): string;
  presentationJson(this: void, request: string): string;
  hnrDb(samples: Mono, rate: number, minPitch?: number): number | null;
  intensity(
    samples: Mono,
    rate: number,
    minPitch?: number
  ): {
    meanDb: number | null;
    firstTimeS: number;
    stepS: number;
    valuesDb: Float64Array;
  };
  ltas(
    samples: Mono,
    rate: number
  ): {
    alphaRatioDb: number | null;
    hammarbergIndexDb: number | null;
    spectralSlopeDbPerOct: number | null;
    /** Mean square in successive 100 Hz bands from DC. */
    bandPower: Float64Array;
  } | null;
  /** Throws a `RangeError` with the core's message for an invalid configuration. */
  createDecimator(sourceRateHz: number, targetRateHz: number, numTaps: number): Decimator;
  /** Throws an `Error` with the core's message for an invalid configuration. */
  createLiveSession(configJson: string): LiveSession;
  /** Throws a `RangeError` with the core's message when sample rate is below 16 kHz. */
  createSnapshotSession(sourceRateHz: number): SnapshotSession;
  /** Throws a `RangeError` with the core's message for invalid rate/lag parameters. */
  createProbPitchSmoother(sampleRateHz: number, lagFrames?: number): ProbPitchSmoother;
  /** The module's linear memory in bytes, which only grows. */
  memoryBytes(): number;
  /** The heap allocations not yet freed: their number and their bytes. */
  liveAllocations(): { count: number; bytes: number };
}

export interface VocalCoreOptions {
  /** The live analyzer's latency clock in milliseconds; defaults to `performance.now()`. */
  nowMs?: () => number;
  onProfileTrap?: () => void;
}

export async function loadVocalCore(
  module: WebAssembly.Module,
  { nowMs = () => performance.now(), onProfileTrap }: VocalCoreOptions = {}
): Promise<VocalCore> {
  const clock: ClockFailure = {};
  const now_ms = (): number => {
    try {
      return nowMs();
    } catch (error) {
      clock.thrown ??= { error };
      return 0;
    }
  };
  const instance = await WebAssembly.instantiate(module, { vocal_core: { now_ms } });
  const exports = instance.exports;
  for (const name of EXPORTED_FUNCTIONS) {
    if (typeof exports[name] !== 'function') {
      throw new TypeError(
        `The vocal-core module does not export ${name}; rebuild it with make rust-wasm.`
      );
    }
  }
  if (!(exports.memory instanceof WebAssembly.Memory)) {
    throw new TypeError('The vocal-core module does not export its memory.');
  }
  // eslint-disable-next-line no-restricted-syntax -- WebAssembly exports validated above
  const core = exports as unknown as CoreExports;
  function profileJson(request: string, run: () => number): string {
    try {
      write(core, (length) => core.profile_input(length), encoder.encode(request));
      const pointer = run();
      if (!pointer) throw new RangeError(lastError(core));
      return read(core, pointer, core.profile_len());
    } catch (error) {
      if (error instanceof WebAssembly.RuntimeError) onProfileTrap?.();
      throw error;
    } finally {
      core.profile_free();
    }
  }
  function saved(samples: Mono, begin: (h: number) => number) {
    const h = core.saved_new();
    try {
      return runSaved(core, h, samples, begin(h));
    } finally {
      core.saved_free(h);
    }
  }
  return {
    savedMeasure(name, x, y, args) {
      return batch(core, [x, y, args], core.batch_pitch_len, core[`saved_${name}`]);
    },
    preprocessSavedAudio(pcm, rate, enabled, min = 1) {
      return saved(pcm, (h) => core.audio_begin(h, pcm.length, rate, enabled, min));
    },
    scoreCeiling(pcm, rate, ceiling, count, times) {
      return saved(pcm, (h) => {
        savedInput(core, h, times.length).set(times);
        return core.score_begin(h, pcm.length, rate, ceiling, count);
      });
    },
    burgFormants(pcm, rate, ceiling = 5500, count = 5) {
      return saved(pcm, (h) => core.burg_begin(h, pcm.length, rate, ceiling, count));
    },
    resonanceScaleBatch(samples, sampleRate, pitchTimesS, pitchF0Hz) {
      const n = pitchTimesS.length;
      if (pitchF0Hz.length !== n) throw new RangeError('Pitch arrays must have equal length');
      const h = core.saved_new();
      try {
        const input = savedInput(core, h, 2 * n);
        input.set(pitchTimesS);
        input.set(pitchF0Hz, n);
        const values = runSaved(core, h, samples, core.scale_begin(h, samples.length, sampleRate));
        if (!values.length) return savedMessage(core, h);
        const [scale, interval_low, interval_high, voiced_s, fit_rms_db, template_variety] = values;
        return { scale, interval_low, interval_high, voiced_s, fit_rms_db, template_variety };
      } finally {
        core.saved_free(h);
      }
    },
    pitchTrack(pcm, rate, floor, ceiling, hop, window) {
      return batch(core, [pcm], core.batch_pitch_len, (handle) =>
        core.batch_pitch(handle, rate, floor, ceiling, hop, window)
      );
    },
    decodeMp3(bytes) {
      const handle = core.mp3_new(bytes.length) >>> 0;
      if (!handle) throw new RangeError('Cannot allocate MP3 input.');
      try {
        const input = core.mp3_input(handle) >>> 0;
        new Uint8Array(core.memory.buffer, input, bytes.length).set(bytes);
        const length = core.mp3_decode(handle);
        if (length < 0) throw new RangeError('Cannot allocate decoded MP3.');
        if (!length) return null;
        const output = core.mp3_output(handle) >>> 0;
        const samples = new Float32Array(core.memory.buffer, output, length).slice();
        return { samples, sampleRate: core.mp3_rate(handle) };
      } finally {
        core.mp3_free(handle);
      }
    },
    perturbation(pcm, rate, f0, firstS, hopS) {
      const [jitter, shimmer] = batch(core, [pcm, f0], 2, (handle) =>
        core.batch_perturbation(handle, rate, firstS, hopS)
      );
      return { jitter_local_percent: optional(jitter), shimmer_local_percent: optional(shimmer) };
    },
    sibilantBatch(pcm, voiced, source, rate, windows = new Float64Array()) {
      const out = batch(core, [pcm, voiced, new Float64Array(), windows], 16, (handle) => {
        const step = 1 << 18;
        for (let start = 0; ; start += step) {
          const block = source.subarray(start, start + step + Math.ceil(rate * 0.025));
          const last = start + block.length === source.length;
          const ptr = core.batch_input(handle, 2, block.length) >>> 0;
          if (!ptr) throw new RangeError('Cannot allocate sibilant input.');
          new Float64Array(core.memory.buffer, ptr, block.length).set(block);
          const result = core.batch_sibilants(handle, rate, start, last ? 0 : start + step);
          if (last) return result;
        }
      });
      const band = (i: number) =>
        Number.isNaN(out[i])
          ? null
          : {
              center_of_gravity_hz: out[i],
              spread_hz: out[i + 1],
              skewness: out[i + 2],
              kurtosis: out[i + 3],
              peak_freq_hz: out[i + 4],
              frame_count: out[i + 5],
              segment_count: out[i + 6],
              total_duration_s: out[i + 7],
            };
      return { standard: band(0), wide: band(8) };
    },
    savedStage2Json: (request, samples = new Float64Array()) =>
      profileJson(request, () => recording(core, samples, 0, (h) => core.saved_stage2_run(h))),
    presentationJson: (request) => profileJson(request, () => core.presentation_run()),
    goalProfileJson: (request) => profileJson(request, () => core.goal_profile_run()),
    exerciseLibraryJson: (request) => profileJson(request, () => core.exercise_library_run()),
    extractCpps(samples, sampleRateHz) {
      if (!Number.isInteger(sampleRateHz) || sampleRateHz < 0 || sampleRateHz > 0xffffffff) {
        throw new RangeError('Expected an unsigned integer sample rate.');
      }
      const pointer = core.cpps_input(samples.length) >>> 0;
      if (!pointer) throw new RangeError('Cannot allocate CPPS input.');
      try {
        new Float64Array(core.memory.buffer, pointer, samples.length).set(samples);
        const db = core.extract_cpps(sampleRateHz);
        return optional(db);
      } finally {
        core.cpps_free();
      }
    },
    exerciseTargetProfileJson: (request) =>
      profileJson(request, () => core.exercise_target_profile_run()),
    hnrDb(samples, rate, minPitch = 75) {
      return recording(core, samples, rate, (h) => optional(core.recording_hnr(h, rate, minPitch)));
    },
    intensity(samples, rate, minPitch = 75) {
      return recording(core, samples, rate, (h) => {
        const result = output(core, h, core.recording_intensity(h, rate, minPitch));
        return {
          meanDb: optional(result[0]),
          firstTimeS: result[1],
          stepS: result[2],
          valuesDb: result.slice(3),
        };
      });
    },
    ltas(samples, rate) {
      return recording(core, samples, rate, (h) => {
        const length = core.recording_ltas(h, rate);
        if (length === 0) return null;
        const result = output(core, h, length);
        return {
          alphaRatioDb: optional(result[0]),
          hammarbergIndexDb: optional(result[1]),
          spectralSlopeDbPerOct: optional(result[2]),
          bandPower: result.slice(3),
        };
      });
    },
    createDecimator(sourceRateHz, targetRateHz, numTaps) {
      const handle = core.decimator_new(sourceRateHz, targetRateHz, numTaps) >>> 0;
      if (handle === 0) {
        throw new RangeError(lastError(core));
      }
      return new WasmDecimator(core, handle);
    },
    createLiveSession(configJson) {
      write(core, (length) => core.analyzer_config_input(length), encoder.encode(configJson));
      const handle = core.analyzer_new() >>> 0;
      if (handle === 0) {
        throw new Error(lastError(core));
      }
      return new WasmLiveSession(core, handle, clock);
    },
    createSnapshotSession(sourceRateHz) {
      const handle = core.snapshot_new(sourceRateHz) >>> 0;
      if (handle === 0) {
        throw new RangeError(lastError(core));
      }
      return new WasmSnapshotSession(core, handle);
    },
    createProbPitchSmoother(sampleRateHz, lagFrames = 10) {
      const handle = core.prob_pitch_new(sampleRateHz, lagFrames) >>> 0;
      if (handle === 0) {
        throw new RangeError(lastError(core));
      }
      return new WasmProbPitchSmoother(core, handle);
    },
    memoryBytes() {
      return core.memory.buffer.byteLength;
    },
    liveAllocations() {
      return {
        count: core.live_allocation_count() >>> 0,
        bytes: core.live_allocation_bytes() >>> 0,
      };
    },
  };
}

function recording<T>(
  core: CoreExports,
  samples: Mono,
  rate: number,
  measure: (handle: number) => T
): T {
  if (!Number.isInteger(rate) || rate < 0 || rate > 0xffffffff) {
    throw new RangeError('Sample rate must be an unsigned 32-bit integer.');
  }
  const handle = core.recording_new(samples.length);
  try {
    const pointer = core.recording_input(handle) >>> 0;
    new Float64Array(core.memory.buffer, pointer, samples.length).set(samples);
    return measure(handle);
  } finally {
    core.recording_free(handle);
  }
}

function output(core: CoreExports, handle: number, length: number): Float64Array {
  return new Float64Array(core.memory.buffer, core.recording_output(handle) >>> 0, length);
}

function batch(
  core: CoreExports,
  inputs: Mono[],
  size: number | ((handle: number) => number),
  run: (handle: number) => number
): Float64Array {
  const handle = core.batch_new() >>> 0;
  if (!handle) throw new RangeError('Cannot allocate batch handle.');
  try {
    inputs.forEach((input, slot) => {
      const ptr = core.batch_input(handle, slot, input.length) >>> 0;
      if (!ptr) throw new RangeError('Cannot allocate batch input.');
      new Float64Array(core.memory.buffer, ptr, input.length).set(input);
    });
    const ptr = run(handle) >>> 0;
    if (!ptr) throw new RangeError('Invalid batch input.');
    const length = typeof size === 'number' ? size : size(handle);
    return new Float64Array(core.memory.buffer, ptr, length).slice();
  } finally {
    core.batch_free(handle);
  }
}

function savedMessage(core: CoreExports, h: number): string {
  return read(core, core.saved_message(h), core.saved_message_len(h));
}

function savedInput(core: CoreExports, h: number, length: number): Float64Array {
  const ptr = core.saved_input(h, length) >>> 0;
  if (!ptr) throw new RangeError('Insufficient memory for saved analysis');
  return new Float64Array(core.memory.buffer, ptr, length);
}

function runSaved(core: CoreExports, h: number, samples: Mono, ok: number): Float64Array {
  while (ok) {
    const length = core.saved_range(h, 1);
    if (!length) {
      const size = core.saved_finish(h);
      if (size < 0) break;
      return new Float64Array(core.memory.buffer, core.saved_output(h) >>> 0, size).slice();
    }
    const start = core.saved_range(h, 0) >>> 0;
    savedInput(core, h, length).set(samples.subarray(start, start + length));
    ok = core.saved_append(h);
  }
  throw new RangeError(savedMessage(core, h));
}
