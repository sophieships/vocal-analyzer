/**
 * Low-level WebAssembly export table and linear-memory helpers for `vocal-core`.
 * Allocations can grow linear memory and detach typed arrays; create views after
 * allocating and copy results before the next allocation.
 */

const measurements = [
  'pitch_summary',
  'quartiles',
  'clipping',
  'levels',
  'ceilings',
  'corridor',
  'medians',
  'dispersion',
  'vtl',
  'nuclei',
  'stable',
  'merge',
  'classify',
  'aggregate',
  'score',
] as const;
export type Measurement = (typeof measurements)[number];
type Measurements = Record<`saved_${Measurement}`, (handle: number) => number>;
export interface CoreExports extends Measurements {
  audio_begin(h: number, total: number, rate: number, enabled: boolean, min: number): number;
  score_begin(handle: number, total: number, rate: number, ceiling: number, count: number): number;
  readonly memory: WebAssembly.Memory;
  saved_new(): number;
  saved_input(handle: number, len: number): number;
  saved_output(handle: number): number;
  saved_message(handle: number): number;
  saved_message_len(handle: number): number;
  saved_free(handle: number): void;
  burg_begin(handle: number, total: number, rate: number, ceiling: number, count: number): number;
  scale_begin(handle: number, total: number, rate: number): number;
  saved_range(handle: number, length: number): number;
  saved_append(handle: number): number;
  saved_finish(handle: number): number;
  mp3_new(length: number): number;
  mp3_input(handle: number): number;
  mp3_decode(handle: number): number;
  mp3_output(handle: number): number;
  mp3_rate(handle: number): number;
  mp3_free(handle: number): void;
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
  batch_sibilants(handle: number, sourceRate: number, offset: number, end: number): number;
  profile_input(length: number): number;
  saved_stage2_run(recording: number): number;
  presentation_run(): number;
  goal_profile_run(): number;
  exercise_library_run(): number;
  exercise_target_profile_run(): number;
  profile_len(): number;
  profile_free(): void;
  last_error_ptr(): number;
  last_error_len(): number;
  live_allocation_bytes(): number;
  live_allocation_count(): number;
  cpps_input(length: number): number;
  extract_cpps(sampleRateHz: number): number;
  cpps_free(): void;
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
  snapshot_reset_input(handle: number): void;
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

export const EXPORTED_FUNCTIONS = [
  ...measurements.map((name) => `saved_${name}` as const),
  'audio_begin',
  'score_begin',
  'saved_new',
  'saved_input',
  'saved_output',
  'saved_message',
  'saved_message_len',
  'saved_free',
  'burg_begin',
  'scale_begin',
  'saved_range',
  'saved_append',
  'saved_finish',
  'mp3_new',
  'mp3_input',
  'mp3_decode',
  'mp3_output',
  'mp3_rate',
  'mp3_free',
  'batch_new',
  'batch_input',
  'batch_free',
  'batch_pitch',
  'batch_pitch_len',
  'batch_perturbation',
  'batch_sibilants',
  'profile_input',
  'saved_stage2_run',
  'presentation_run',
  'goal_profile_run',
  'exercise_library_run',
  'exercise_target_profile_run',
  'profile_len',
  'profile_free',
  'last_error_ptr',
  'last_error_len',
  'live_allocation_bytes',
  'live_allocation_count',
  'cpps_input',
  'extract_cpps',
  'cpps_free',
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
  'snapshot_reset_input',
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

export const encoder = new TextEncoder();
const decoder = new TextDecoder();

export function optional(value: number): number | null {
  return Number.isNaN(value) ? null : value;
}

/** Copy `bytes` into the buffer `input(length)` returns, viewing it after that call. */
export function write(
  core: CoreExports,
  input: (length: number) => number,
  bytes: Uint8Array
): void {
  const pointer = input(bytes.length) >>> 0;
  if (!pointer) throw new RangeError(lastError(core));
  new Uint8Array(core.memory.buffer, pointer, bytes.length).set(bytes);
}

export function read(core: CoreExports, pointer: number, length: number): string {
  return decoder.decode(new Uint8Array(core.memory.buffer, pointer >>> 0, length >>> 0));
}

export function lastError(core: CoreExports): string {
  return read(core, core.last_error_ptr(), core.last_error_len());
}
