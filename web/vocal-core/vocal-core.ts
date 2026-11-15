/**
 * The live estimators compiled to WebAssembly (`rust/crates/vocal-core-wasm`), wrapped
 * for TypeScript. `make rust-wasm` builds the module; the caller compiles it and passes
 * the `WebAssembly.Module` here.
 *
 * The module exports a C ABI over its linear memory. A call that allocates can grow that
 * memory, which detaches every view of it, so each view is made after the last call that
 * can allocate and is copied out before the next one.
 */

interface CoreExports {
  readonly memory: WebAssembly.Memory;
  last_error_ptr(): number;
  last_error_len(): number;
  decimator_new(sourceRateHz: number, targetRateHz: number, numTaps: number): number;
  decimator_free(handle: number): void;
  decimator_output_rate_hz(handle: number): number;
  decimator_input(handle: number, length: number): number;
  decimator_process(handle: number): number;
  decimator_output(handle: number): number;
}

const EXPORTED_FUNCTIONS = [
  'last_error_ptr',
  'last_error_len',
  'decimator_new',
  'decimator_free',
  'decimator_output_rate_hz',
  'decimator_input',
  'decimator_process',
  'decimator_output',
] as const;

/** Streaming anti-alias decimator; see `vocal_analyzer.realtime.resampling`. */
export interface Decimator {
  readonly outputRateHz: number;
  /** Decimate one chunk, continuing from the previous one. */
  process(samples: Float32Array | Float64Array): Float32Array;
  /** Release the decimator's memory; later calls throw. */
  free(): void;
}

export interface VocalCore {
  /** Throws a `RangeError` with the core's message for an invalid configuration. */
  createDecimator(sourceRateHz: number, targetRateHz: number, numTaps: number): Decimator;
}

export async function loadVocalCore(module: WebAssembly.Module): Promise<VocalCore> {
  const instance = await WebAssembly.instantiate(module, {});
  const exports = instance.exports;
  for (const name of EXPORTED_FUNCTIONS) {
    if (typeof exports[name] !== 'function') {
      throw new TypeError(`The vocal-core module does not export ${name}; rebuild it with make rust-wasm.`);
    }
  }
  if (!(exports.memory instanceof WebAssembly.Memory)) {
    throw new TypeError('The vocal-core module does not export its memory.');
  }
  const core = exports as unknown as CoreExports;
  return {
    createDecimator(sourceRateHz, targetRateHz, numTaps) {
      const handle = core.decimator_new(sourceRateHz, targetRateHz, numTaps) >>> 0;
      if (handle === 0) {
        throw new RangeError(lastError(core));
      }
      return new WasmDecimator(core, handle);
    },
  };
}

function lastError(core: CoreExports): string {
  const bytes = new Uint8Array(core.memory.buffer, core.last_error_ptr() >>> 0, core.last_error_len() >>> 0);
  return new TextDecoder().decode(bytes);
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
