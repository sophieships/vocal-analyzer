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

interface CoreExports {
  readonly memory: WebAssembly.Memory;
  batch_new(): number;
  batch_input(handle: number, slot: number, length: number): number;
  batch_pitch(
    handle: number,
    rate: number,
    floor: number,
    ceiling: number,
    hop: number,
    window: number
  ): number;
  batch_pitch_len(this: void, handle: number): number;
  batch_free(handle: number): void;
  batch_perturbation(handle: number, rate: number, firstS: number, hopS: number): number;
  batch_harmonics(handle: number, rate: number, f0: number): number;
  batch_sibilants(handle: number, sourceRate: number): number;
  profile_input(length: number): number;
  goal_profile_run(): number;
  exercise_target_profile_run(): number;
  profile_len(): number;
  profile_free(): void;
  last_error_ptr(): number;
  last_error_len(): number;
  live_allocation_bytes(): number;
  live_allocation_count(): number;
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
  'batch_new',
  'batch_input',
  'batch_free',
  'batch_pitch',
  'batch_pitch_len',
  'batch_perturbation',
  'batch_harmonics',
  'batch_sibilants',
  'profile_input',
  'goal_profile_run',
  'exercise_target_profile_run',
  'profile_len',
  'profile_free',
  'last_error_ptr',
  'last_error_len',
  'live_allocation_bytes',
  'live_allocation_count',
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
  /** Preprocessed 16 kHz PCM with F0, F1–F3 and B1–B3 in Hz. */
  harmonics(
    pcm: Float64Array,
    rate: number,
    f0: number,
    formants: Float64Array,
    bandwidths: Float64Array
  ): {
    raw_h1_h2_db: number | null;
    corrected_h1_h2_db: number | null;
    h1_a3_db: number | null;
    raw_h1_h2_suppressed_at_high_f0: boolean;
  };
  /** Aligned mono inputs and sorted voiced times in seconds. */
  sibilantBatch(
    pcm16kHz: Float64Array,
    voiced: Float64Array,
    source: Float64Array,
    sourceRate: number
  ): {
    standard: SibilantBand | null;
    wide: SibilantBand | null;
  };
  exerciseTargetProfileJson(this: void, request: string): string;
  goalProfileJson(this: void, request: string): string;
  createDecimator(sourceRateHz: number, targetRateHz: number, numTaps: number): Decimator;
  createLiveSession(configJson: string): LiveSession;
  createSnapshotSession(sourceRateHz: number): SnapshotSession;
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
    pitchTrack(pcm, rate, floor, ceiling, hop, window) {
      return batch(core, [pcm], core.batch_pitch_len, (handle) =>
        core.batch_pitch(handle, rate, floor, ceiling, hop, window)
      );
    },
    perturbation(pcm, rate, f0, firstS, hopS) {
      const [jitter, shimmer] = batch(core, [pcm, f0], 2, (handle) =>
        core.batch_perturbation(handle, rate, firstS, hopS)
      );
      return { jitter_local_percent: optional(jitter), shimmer_local_percent: optional(shimmer) };
    },
    harmonics(pcm, rate, f0, formants, bandwidths) {
      const [raw, corrected, a3, suppressed] = batch(
        core,
        [pcm, formants, bandwidths],
        4,
        (handle) => core.batch_harmonics(handle, rate, f0)
      );
      return {
        raw_h1_h2_db: optional(raw),
        corrected_h1_h2_db: optional(corrected),
        h1_a3_db: optional(a3),
        raw_h1_h2_suppressed_at_high_f0: suppressed === 1,
      };
    },
    sibilantBatch(pcm, voiced, source, rate) {
      const out = batch(core, [pcm, voiced, source], 16, (handle) =>
        core.batch_sibilants(handle, rate)
      );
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
    goalProfileJson: (request) => profileJson(request, () => core.goal_profile_run()),
    exerciseTargetProfileJson: (request) =>
      profileJson(request, () => core.exercise_target_profile_run()),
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

function optional(value: number): number | null {
  return Number.isNaN(value) ? null : value;
}

function batch(
  core: CoreExports,
  inputs: Float64Array[],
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
    return this.#result(handle, this.#core.prob_pitch_push(handle));
  }

  flush(): string {
    const handle = this.#live();
    return this.#result(handle, this.#core.prob_pitch_flush(handle));
  }

  #result(handle: number, failed: number): string {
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
