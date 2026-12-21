/**
 * Stateful WebAssembly session wrappers backed by Rust heap handles.
 * Each handle is released explicitly via `free()`, after which further calls throw.
 */

import { encoder, read, write } from './abi.ts';
import type { CoreExports } from './abi.ts';

/** The first exception the clock threw during the current `acceptPcmJson`. */
export interface ClockFailure {
  thrown?: { error: unknown };
}

export class WasmDecimator {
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

export class WasmLiveSession {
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

export class WasmSnapshotSession {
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

  resetInput(): void {
    this.#core.snapshot_reset_input(this.#live());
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

export class WasmProbPitchSmoother {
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
