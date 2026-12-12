/**
 * The live estimators compiled to WebAssembly (`rust/crates/vocal-core-wasm`), wrapped
 * for TypeScript. `make rust-wasm` builds the module; the caller compiles it and passes
 * the `WebAssembly.Module` here.
 *
 * The module exports a C ABI over its linear memory. A call that allocates can grow that
 * memory, which detaches every view of it, so each view is made after the last call that
 * can allocate and is copied out before the next one.
 *
 * It imports one function, `vocal_core.now_ms()`: a monotonic clock in milliseconds that
 * the live analyzer reads for each packet's `analysis_latency_ms`. An exception thrown
 * across WebAssembly frames skips Rust's cleanup and corrupts the module, so the loader
 * catches the clock's exception, hands Rust 0 ms for that reading, lets the call finish and
 * then rethrows the call's first such exception, as the native binding does with a failing
 * `clock`. A failed end reading thus gives its packet a negative latency, which ends the
 * call there on both hosts. The clock runs inside a session's
 * call, so the session refuses `free` and another `acceptPcmJson` until that call returns.
 */

interface CoreExports {
  readonly memory: WebAssembly.Memory;
  profile_input(length: number): number;
  goal_profile_run(): number;
  exercise_target_profile_run(): number;
  profile_len(): number;
  profile_free(): void;
  last_error_ptr(): number;
  last_error_len(): number;
  live_allocation_bytes(): number;
  live_allocation_count(): number;
  recording_new(length: number): number;
  recording_free(handle: number): void;
  recording_input(handle: number): number;
  recording_output(handle: number): number;
  recording_hnr(handle: number, rate: number, minPitch: number): number;
  recording_intensity(handle: number, rate: number, minPitch: number): number;
  recording_ltas(handle: number, rate: number): number;
  decimator_new(sourceRateHz: number, targetRateHz: number, numTaps: number): number;
  decimator_free(handle: number): void;
  decimator_output_rate_hz(handle: number): number;
  decimator_input(handle: number, length: number): number;
  decimator_process(handle: number): number;
  decimator_output(handle: number): number;
  analyzer_config_input(length: number): number;
  analyzer_new(): number;
  analyzer_free(handle: number): void;
  analyzer_config_ptr(handle: number): number;
  analyzer_config_len(handle: number): number;
  analyzer_pcm_input(handle: number, length: number): number;
  analyzer_meta_input(handle: number, length: number): number;
  analyzer_accept_pcm_json(handle: number): number;
  analyzer_output_ptr(handle: number): number;
  analyzer_output_len(handle: number): number;
  snapshot_new(sourceRateHz: number): number;
  snapshot_free(handle: number): void;
  snapshot_start_calibration(handle: number): void;
  snapshot_finish_calibration(handle: number): number;
  snapshot_clear(handle: number): void;
  snapshot_pcm_input(handle: number, length: number): number;
  snapshot_accept_samples(handle: number): number;
  snapshot_output_ptr(handle: number): number;
  snapshot_output_len(handle: number): number;
  prob_pitch_new(sampleRateHz: number, lagFrames: number): number;
  prob_pitch_free(handle: number): void;
  prob_pitch_pcm_input(handle: number, length: number): number;
  prob_pitch_push(handle: number): number;
  prob_pitch_flush(handle: number): number;
  prob_pitch_reset(handle: number): void;
  prob_pitch_output_ptr(handle: number): number;
  prob_pitch_output_len(handle: number): number;
}

const EXPORTED_FUNCTIONS = [
  'profile_input',
  'goal_profile_run',
  'exercise_target_profile_run',
  'profile_len',
  'profile_free',
  'last_error_ptr',
  'last_error_len',
  'live_allocation_bytes',
  'live_allocation_count',
  'recording_new',
  'recording_free',
  'recording_input',
  'recording_output',
  'recording_hnr',
  'recording_intensity',
  'recording_ltas',
  'decimator_new',
  'decimator_free',
  'decimator_output_rate_hz',
  'decimator_input',
  'decimator_process',
  'decimator_output',
  'analyzer_config_input',
  'analyzer_new',
  'analyzer_free',
  'analyzer_config_ptr',
  'analyzer_config_len',
  'analyzer_pcm_input',
  'analyzer_meta_input',
  'analyzer_accept_pcm_json',
  'analyzer_output_ptr',
  'analyzer_output_len',
  'snapshot_new',
  'snapshot_free',
  'snapshot_start_calibration',
  'snapshot_finish_calibration',
  'snapshot_clear',
  'snapshot_pcm_input',
  'snapshot_accept_samples',
  'snapshot_output_ptr',
  'snapshot_output_len',
  'prob_pitch_new',
  'prob_pitch_free',
  'prob_pitch_pcm_input',
  'prob_pitch_push',
  'prob_pitch_flush',
  'prob_pitch_reset',
  'prob_pitch_output_ptr',
  'prob_pitch_output_len',
] as const;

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

export interface VocalCore {
  exerciseTargetProfileJson(this: void, request: string): string;
  goalProfileJson(this: void, request: string): string;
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
}

/** The first exception the clock threw during the current `acceptPcmJson`. */
interface ClockFailure {
  thrown?: { error: unknown };
}

export async function loadVocalCore(
  module: WebAssembly.Module,
  { nowMs = () => performance.now() }: VocalCoreOptions = {}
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
    } finally {
      core.profile_free();
    }
  }
  return {
    goalProfileJson: (request) => profileJson(request, () => core.goal_profile_run()),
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

function optional(value: number): number | null {
  return Number.isNaN(value) ? null : value;
}

const encoder = new TextEncoder();
const decoder = new TextDecoder();

/** Copy `bytes` into the buffer `input(length)` returns, viewing it after that call. */
function write(core: CoreExports, input: (length: number) => number, bytes: Uint8Array): void {
  const pointer = input(bytes.length) >>> 0;
  new Uint8Array(core.memory.buffer, pointer, bytes.length).set(bytes);
}

function read(core: CoreExports, pointer: number, length: number): string {
  return decoder.decode(new Uint8Array(core.memory.buffer, pointer >>> 0, length >>> 0));
}

function lastError(core: CoreExports): string {
  return read(core, core.last_error_ptr(), core.last_error_len());
}

class WasmDecimator implements Decimator {
  readonly outputRateHz: number;
  readonly #core: CoreExports;
  #handle: number;

  constructor(core: CoreExports, handle: number) {
    this.#core = core;
    this.#handle = handle;
    this.outputRateHz = core.decimator_output_rate_hz(handle) >>> 0;
  }

  process(samples: Float32Array | Float64Array): Float32Array {
    const handle = this.#live();
    const input = this.#core.decimator_input(handle, samples.length) >>> 0;
    new Float64Array(this.#core.memory.buffer, input, samples.length).set(samples);
    const length = this.#core.decimator_process(handle) >>> 0;
    const output = this.#core.decimator_output(handle) >>> 0;
    return new Float32Array(this.#core.memory.buffer, output, length).slice();
  }

  free(): void {
    this.#core.decimator_free(this.#live());
    this.#handle = 0;
  }

  #live(): number {
    if (this.#handle === 0) {
      throw new Error('This decimator was freed.');
    }
    return this.#handle;
  }
}

class WasmLiveSession implements LiveSession {
  readonly config: string;
  readonly #core: CoreExports;
  readonly #clock: ClockFailure;
  #handle: number;
  #active = false;

  constructor(core: CoreExports, handle: number, clock: ClockFailure) {
    this.#core = core;
    this.#clock = clock;
    this.#handle = handle;
    this.config = read(core, core.analyzer_config_ptr(handle), core.analyzer_config_len(handle));
  }

  acceptPcmJson(pcm: Uint8Array, metaJson: string): string {
    const handle = this.#idle('call acceptPcmJson again');
    const core = this.#core;
    // The clock may run another session's call, so each call keeps its own failure.
    const outer = this.#clock.thrown;
    this.#clock.thrown = undefined;
    this.#active = true;
    try {
      write(core, (length) => core.analyzer_pcm_input(handle, length), pcm);
      write(core, (length) => core.analyzer_meta_input(handle, length), encoder.encode(metaJson));
      const failed = core.analyzer_accept_pcm_json(handle) !== 0;
      // The clock set it during the call, which TypeScript's narrowing cannot see.
      const thrown = this.#clock.thrown as ClockFailure['thrown'];
      if (thrown !== undefined) {
        throw thrown.error;
      }
      const output = read(core, core.analyzer_output_ptr(handle), core.analyzer_output_len(handle));
      if (failed) {
        throw new Error(output);
      }
      return output;
    } finally {
      this.#active = false;
      this.#clock.thrown = outer;
    }
  }

  free(): void {
    this.#core.analyzer_free(this.#idle('free it'));
    this.#handle = 0;
  }

  /** The handle, unless the session was freed or `what` would reenter an active call. */
  #idle(what: string): number {
    if (this.#handle === 0) {
      throw new Error('This live session was freed.');
    }
    if (this.#active) {
      throw new Error(
        `This live session is inside acceptPcmJson; ${what} after that call returns.`
      );
    }
    return this.#handle;
  }
}

class WasmSnapshotSession implements SnapshotSession {
  readonly #core: CoreExports;
  #handle: number;

  constructor(core: CoreExports, handle: number) {
    this.#core = core;
    this.#handle = handle;
  }

  startCalibration(): void {
    this.#core.snapshot_start_calibration(this.#live());
  }

  finishCalibration(): string {
    const handle = this.#live();
    const failed = this.#core.snapshot_finish_calibration(handle) !== 0;
    const output = read(
      this.#core,
      this.#core.snapshot_output_ptr(handle),
      this.#core.snapshot_output_len(handle)
    );
    if (failed) {
      throw new Error(output);
    }
    return output;
  }

  clear(): void {
    this.#core.snapshot_clear(this.#live());
  }

  acceptSamples(samples: Float32Array): string {
    const handle = this.#live();
    const input = this.#core.snapshot_pcm_input(handle, samples.length) >>> 0;
    new Float32Array(this.#core.memory.buffer, input, samples.length).set(samples);
    const failed = this.#core.snapshot_accept_samples(handle) !== 0;
    const output = read(
      this.#core,
      this.#core.snapshot_output_ptr(handle),
      this.#core.snapshot_output_len(handle)
    );
    if (failed) {
      throw new Error(output);
    }
    return output;
  }

  free(): void {
    this.#core.snapshot_free(this.#live());
    this.#handle = 0;
  }

  #live(): number {
    if (this.#handle === 0) {
      throw new Error('This snapshot session was freed.');
    }
    return this.#handle;
  }
}

class WasmProbPitchSmoother implements ProbPitchSmoother {
  readonly #core: CoreExports;
  #handle: number;

  constructor(core: CoreExports, handle: number) {
    this.#core = core;
    this.#handle = handle;
  }

  pushSamples(samples: Float64Array | Float32Array): string {
    const handle = this.#live();
    const input = this.#core.prob_pitch_pcm_input(handle, samples.length) >>> 0;
    new Float64Array(this.#core.memory.buffer, input, samples.length).set(samples);
    const failed = this.#core.prob_pitch_push(handle) !== 0;
    const output = read(
      this.#core,
      this.#core.prob_pitch_output_ptr(handle),
      this.#core.prob_pitch_output_len(handle)
    );
    if (failed) {
      throw new Error(output);
    }
    return output;
  }

  flush(): string {
    const handle = this.#live();
    const failed = this.#core.prob_pitch_flush(handle) !== 0;
    const output = read(
      this.#core,
      this.#core.prob_pitch_output_ptr(handle),
      this.#core.prob_pitch_output_len(handle)
    );
    if (failed) {
      throw new Error(output);
    }
    return output;
  }

  reset(): void {
    this.#core.prob_pitch_reset(this.#live());
  }

  free(): void {
    this.#core.prob_pitch_free(this.#live());
    this.#handle = 0;
  }

  #live(): number {
    if (this.#handle === 0) {
      throw new Error('This probabilistic pitch smoother was freed.');
    }
    return this.#handle;
  }
}
