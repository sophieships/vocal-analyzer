import type { VocalCore } from '../../vocal-core/vocal-core';
import { ApplicationError, type AnalysisSettings } from '../application/contracts';
import type * as Wire from '../application/generated';
import type { WorkerRequest } from '../application/worker-protocol';
import { roundLikePython as round } from '../application/round';
import { saved, display } from '../application/catalog.json';
import { isRecord } from '../application/is-record';
import { empty, sample, type Batch, type Tracks } from './saved-tracks';

export type Request = Extract<WorkerRequest, { type: 'analyze' }>;

// What each second-stage result must hold before this module uses it. The finished report is
// checked against its whole contract when the worker sends it.
type Guard<T> = (value: unknown) => value is T;
const orNull =
  <T>(accepts: Guard<T>): Guard<T | null> =>
  (value): value is T | null =>
    value === null || accepts(value);
const isNumber: Guard<number> = (value): value is number => Number.isFinite(value);
const isText: Guard<string> = (value): value is string => typeof value === 'string';
const isFlag: Guard<boolean> = (value): value is boolean => typeof value === 'boolean';
const isTexts: Guard<string[]> = (value): value is string[] =>
  Array.isArray(value) && value.every(isText);
const isQuality: Guard<Wire.VoiceQualityResult> = (value): value is Wire.VoiceQualityResult =>
  isRecord(value) &&
  [value.raw_h1_h2_db, value.corrected_h1_h2_db].every((db) => db == null || isNumber(db)) &&
  (value.raw_h1_h2_suppressed_at_high_f0 == null || isFlag(value.raw_h1_h2_suppressed_at_high_f0));
const isCoherence: Guard<Wire.F0TiltCoherence> = (value): value is Wire.F0TiltCoherence =>
  isRecord(value) && isNumber(value.score) && isText(value.classification);
type SibilantMethod = 'word_gated' | 'energy' | 'transcript_unavailable';
const isMethod: Guard<SibilantMethod> = (value): value is SibilantMethod =>
  value === 'word_gated' || value === 'energy' || value === 'transcript_unavailable';
const isEvidence: Guard<Wire.MetricEvidence1> = (value): value is Wire.MetricEvidence1 =>
  isRecord(value) && isText(value.confidence) && isTexts(value.reasons);
const isEvidenceMap: Guard<Wire.MetricEvidence> = (value): value is Wire.MetricEvidence =>
  isRecord(value) && Object.values(value).every(isEvidence);
type Perception = Wire.MetricEvidence1 | Wire.VoiceQualityPerceptionResult;
const isPerception: Guard<Perception> = (value): value is Perception =>
  isEvidence(value) ||
  (isRecord(value) &&
    [value.breathiness, value.roughness, value.severity, value.strain].every(isNumber));
interface PerceptionContract {
  artifact: { validation_boundary: string };
}
const isPerceptionContract: Guard<PerceptionContract> = (value): value is PerceptionContract =>
  isRecord(value) && isRecord(value.artifact) && isText(value.artifact.validation_boundary);
const isTimeline: Guard<Wire.TimelineData> = (value): value is Wire.TimelineData =>
  isRecord(value) &&
  isNumber(value.duration) &&
  isNumber(value.waveform_sample_rate) &&
  [
    value.pitch_contour,
    value.intensity_contour,
    value.formant_tracks,
    value.waveform_samples,
  ].every(Array.isArray);

function speaker(req: Request, s: AnalysisSettings, rate: number) {
  const { speakerEmbedding: a, referenceEmbedding: b } = req;
  const reference_name = s.speaker_reference;
  if (s.speaker_similarity_method !== 'cosine') return 'speaker_similarity_disabled';
  if (!reference_name) return 'no_reference';
  if (rate < 16000) return 'sample_rate_below_16khz';
  if (!a) return req.speakerUnavailableReason ?? 'model_not_installed';
  if (!b) return 'enrollment_not_found';
  const [, embedding_model_name, embedding_model_version] = a;
  if (
    embedding_model_name !== 'wespeaker_voxceleb_resnet34' ||
    embedding_model_version !== 'LM' ||
    b[1] !== a[1] ||
    b[2] !== a[2]
  )
    return 'embedding_model_mismatch';
  const x = Float32Array.from(a[0]),
    y = Float32Array.from(b[0]);
  const dot = (u: Float32Array, v: Float32Array) => u.reduce((sum, z, i) => sum + z * v[i], 0);
  const score = dot(x, y) / (Math.sqrt(dot(x, x)) * Math.sqrt(dot(y, y)));
  if (!Number.isFinite(score)) return 'embedding_unusable';
  return {
    cosine_similarity: round(Math.min(1, Math.max(-1, score)), 6),
    reference_name,
    embedding_model_name,
    embedding_model_version,
    reference_model_name: b[1],
    reference_model_version: b[2],
  };
}

export function acoustics(core: VocalCore, t: Tracks, batch: Batch, req: Request) {
  const { x, rate, source, sourceRate: sample_rate, s, progress } = batch;
  const run = <T>(action: string, accepts: Guard<T>, data: object, pcm?: Float64Array): T => {
    const result: unknown = JSON.parse(
      core.savedStage2Json(JSON.stringify({ action, ...data }), pcm)
    );
    if (!accepts(result))
      throw new ApplicationError('CONTRACT_INVALID', `Invalid analysis result: ${action}.`);
    return result;
  };
  const { pitch, formants, rows, times, f0, clipping, snr, noise, level } = t;
  const voiced = times.filter((_, i) => f0[i] > 0);
  const duration = x.length / rate,
    floor = pitch.effective_floor_hz;
  const hz = pitch.median;
  progress('Measuring voice quality');
  // Allocate the power-of-two CPPS workspace first so later measurements can reuse it.
  const cpps_db = core.extractCpps(x, rate);
  const skip = run('skip', orNull(isText), { pitch: hz, rate });
  const columns = (k: number) =>
    [k, k + 1, k + 2].map((col) => Array.from(voiced, (time) => sample(rows, time, col)));
  const harmonic =
    rows.length && !skip
      ? run(
          'harmonics',
          orNull(isQuality),
          { pitch: hz, rate, formants: columns(1), bandwidths: columns(6) },
          x
        )
      : null;
  const ltas = core.ltas(x, rate);
  const bandwidth = ltas && run('bandwidth', orNull(isNumber), { rate, duration }, ltas.bandPower);
  const perturbation = core.perturbation(x, rate, f0, times[0], times[1] - times[0]);
  const quality = run('complements', orNull(isQuality), {
    harmonic,
    perturbation,
    cpps: { cpps_db },
    ltas: ltas && {
      alpha_ratio_db: ltas.alphaRatioDb,
      hammarberg_index_db: ltas.hammarbergIndexDb,
      spectral_slope_db_per_oct: ltas.spectralSlopeDbPerOct,
    },
  });
  const raw = quality?.raw_h1_h2_db,
    corrected = quality?.corrected_h1_h2_db;
  const suppressed = quality?.raw_h1_h2_suppressed_at_high_f0;
  const clamp = (n: number) => Math.max(0, Math.min(1, n));
  const tilt = (n?: number | null) => (n == null ? null : clamp((n + 6) / 16));
  const coherence = run('coherence', orNull(isCoherence), {
    pitch: clamp((hz - 90) / 165),
    raw: tilt(raw),
    corrected: tilt(corrected),
    suppressed,
  });
  const similarity = speaker(req, s, sample_rate);
  const words = req.editedTranscript?.words;
  const method = run('sibilants', orNull(isMethod), {
    rate: sample_rate,
    method: s.sibilant_method,
    transcript: !!words,
  });
  const windows =
    method === 'word_gated'
      ? words?.flatMap((w) =>
          w.end > w.start && run('candidate', isFlag, { label: w.text }) ? [w.start, w.end] : []
        )
      : undefined;
  const mono = rate > 16000 ? core.preprocessSavedAudio(x, rate, true) : x;
  let sibilants: Wire.SibilantResult | undefined;
  if ((method === 'energy' || method === 'word_gated') && windows?.length !== 0) {
    const { standard, wide } = core.sibilantBatch(
      mono,
      voiced,
      sample_rate >= 22050 ? source : empty,
      sample_rate,
      new Float64Array(windows ?? [])
    );
    const moments = ({
      center_of_gravity_hz,
      spread_hz,
      skewness,
      kurtosis,
    }: NonNullable<typeof standard>) => ({ center_of_gravity_hz, spread_hz, skewness, kurtosis });
    if (standard)
      sibilants = {
        ...moments(standard),
        method,
        total_duration_s: standard.total_duration_s,
        segment_count: standard.segment_count,
        ...(wide && { wide_band: { ...moments(wide), band_low_hz: 1000, band_high_hz: 11000 } }),
      };
  }
  const mean_hnr_db = core.hnrDb(x, rate, floor);
  const intensity = core.intensity(x, rate, floor);
  const base = {
    pitch_median_hz: hz,
    f1_median_hz: formants.f1_median,
    has_voice_quality: !!harmonic,
    sample_rate_hz: sample_rate,
    estimated_snr_db: snr,
    clipping_fraction: clipping,
    voice_quality_skip_reason: skip,
  };
  const warnings = run('warnings', isTexts, base).concat(
    run('failures', isTexts, { ...base, intensity_measured: intensity.meanDb != null })
  );
  const evidence = run('evidence', isEvidenceMap, {
    ...base,
    coherence,
    has_formant_dispersion: !!formants.formant_dispersion_hz,
    voice_quality_ltas_unavailable:
      !!quality &&
      ltas?.alphaRatioDb == null &&
      ltas?.hammarbergIndexDb == null &&
      ltas?.spectralSlopeDbPerOct == null,
    voice_quality_perturbation_unavailable:
      !!quality &&
      perturbation.jitter_local_percent == null &&
      perturbation.shimmer_local_percent == null,
    sibilant_method: s.sibilant_method,
    has_sibilants: !!sibilants,
    sibilant_segment_count: sibilants?.segment_count,
    sibilant_result_method: sibilants?.method,
    sibilant_word_gated_reason: windows
      ? windows.length
        ? sibilants
          ? 'ok'
          : 'no_frames_detected'
        : 'no_sibilant_words'
      : method === 'transcript_unavailable'
        ? method
        : null,
    has_speaker_similarity: typeof similarity !== 'string',
    speaker_similarity_reason: typeof similarity === 'string' ? similarity : null,
  });
  evidence.harmonicity = run('harmonicity', isEvidence, { mean_hnr_db });
  progress('Measuring resonance');
  const scale =
    run('scale_skip', orNull(isText), { rate }) ?? core.resonanceScaleBatch(mono, 16000, times, f0);
  if (typeof scale === 'string')
    evidence.resonance_scale = { confidence: 'unavailable', reasons: [scale] };
  const channel = run('channel', orNull(isEvidenceMap), {
    sample_rate_hz: sample_rate,
    bandwidth,
    resonance: evidence.resonance,
    resonance_scale: evidence.resonance_scale,
  });
  if (channel) {
    Object.assign(evidence, channel);
    warnings.push(
      display.warning_openings.low_effective_bandwidth +
        ', which can make resonance measurements less reliable.'
    );
  }
  const analysis_method_version =
    saved.versions[
      Number(s.optimize_formant_ceiling && s.max_formant_hz == null) * 2 +
        Number(s.formant_mode === 'per_vowel')
    ];
  const analysis: Wire.AnalysisResultWire = {
    timestamp: new Date().toISOString(),
    analysis_method_version,
    pitch,
    formants,
    harmonicity: { mean_hnr_db },
    metric_evidence: evidence,
    audio_info: {
      duration_seconds: round(source.length / sample_rate, 2),
      sample_rate,
      num_channels: 1,
      file_path: '<unknown>',
      recording_date: null,
      estimated_snr_db: snr ?? undefined,
      noise_floor_dbfs: noise ?? undefined,
      spl_stability_db: level ?? undefined,
      effective_bandwidth_hz: bandwidth ?? undefined,
      setup_fingerprint: req.settings.setup_fingerprint ?? undefined,
    },
    intensity: { mean_db: intensity.meanDb ?? undefined },
    measurement_warnings: warnings.length ? warnings : undefined,
    goal_profile:
      s.goal_profile === 'feminine_reference' ? undefined : (s.goal_profile ?? undefined),
    voice_quality: quality
      ? Object.fromEntries(Object.entries(quality).filter(([, v]) => v != null && v !== false))
      : undefined,
    spectral_tilt: suppressed ? undefined : (raw ?? undefined),
    f0_tilt_coherence: coherence ?? undefined,
    sibilants,
    speaker_similarity: typeof similarity === 'string' ? undefined : similarity,
    resonance_scale: typeof scale === 'string' ? undefined : scale,
  };
  const perception = run('perception', isPerception, {
    analysis,
  });
  if ('confidence' in perception) evidence.voice_quality_perception = perception;
  else
    analysis.voice_quality_perception = Object.assign(perception, {
      validation_boundary: run('pvqd_contract', isPerceptionContract, {}).artifact
        .validation_boundary,
    });
  progress('Building timeline');
  const timeline = run(
    'timeline',
    isTimeline,
    {
      rate,
      duration,
      pitch: Array.from(times, (time, i) => [time, f0[i]]),
      formants: Array.from({ length: rows.length / 11 }, (_, i) => [
        rows[i * 11],
        ...Array.from(rows.subarray(i * 11 + 1, i * 11 + 4), (v) => v || null),
      ]),
      first: intensity.firstTimeS,
      step: intensity.stepS,
      intensity: Array.from(intensity.valuesDb),
    },
    x
  );
  return { analysis, timeline, analysis_method_version, voiced };
}
