"""Main analysis orchestrator."""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final, TypeAlias

import numpy as np
import parselmouth

# These names live in stdlib-only leaf modules so the CLI can import them
# (typer option annotations, render placeholders) without dragging this
# parselmouth-backed module; re-exported here for existing importers.
from vocal_analyzer.engine.analysis_types import (
    DEFAULT_FORMANT_MODE,
    DEFAULT_SIBILANT_METHOD,
)
from vocal_analyzer.engine.analysis_types import (
    SibilantAnalysisMethod as SibilantAnalysisMethod,
)
from vocal_analyzer.engine.analysis_types import (
    SpeakerSimilarityMethod as SpeakerSimilarityMethod,
)
from vocal_analyzer.engine.audio import (
    UnusableAudioError,
    load_audio,
    preprocess_audio,
    validate_audio,
)
from vocal_analyzer.engine.coherence import compute_f0_tilt_coherence
from vocal_analyzer.engine.constants import (
    DEFAULT_PITCH_CEILING_HZ,
    DEFAULT_PITCH_FLOOR_HZ,
    validate_pitch_bounds,
)
from vocal_analyzer.engine.constants import (
    LOW_SAMPLE_RATE_SKIP_HZ as LOW_SAMPLE_RATE_SKIP_HZ,
)
from vocal_analyzer.engine.formant_analysis import (
    PreparedFormantAnalysis,
    prepare_formant_analysis,
)
from vocal_analyzer.engine.formants import FormantAnalysisMode, extract_formants
from vocal_analyzer.engine.harmonicity import extract_hnr
from vocal_analyzer.engine.intensity import extract_intensity
from vocal_analyzer.engine.measurement_warnings import build_measurement_warnings
from vocal_analyzer.engine.metric_evidence import build_metric_evidence
from vocal_analyzer.engine.pitch import (
    PitchFrameTrack,
    VoicedFrameInfo,
    extract_pitch_frame_track,
    summarize_pitch_frame_track,
)
from vocal_analyzer.engine.quality import (
    estimate_clipping_fraction,
    estimate_snr_db,
)
from vocal_analyzer.engine.sibilants import (
    WordGatedReason,
    extract_sibilant_moments,
    extract_sibilant_moments_phone_gated,
    extract_sibilant_moments_word_gated,
)
from vocal_analyzer.engine.voice_quality import (
    extract_corrected_voice_quality,
    extract_cpps,
    extract_ltas_measures,
    extract_perturbation_measures,
)
from vocal_analyzer.engine.voice_quality_correction import (
    HarmonicSkipReason,
    harmonic_skip_reason,
)
from vocal_analyzer.models.profiles import (
    DEFAULT_PROFILE_KEY,
    get_profile,
    validate_profile_key,
)
from vocal_analyzer.models.results import (
    AnalysisResult,
    AudioInfo,
    FormantResult,
    MetricEvidence,
    PitchResult,
    SpeakerSimilarityResult,
    VoiceQualityResult,
)
from vocal_analyzer.models.speaker import sanitize_name
from vocal_analyzer.models.timeline import AlignedVowelSegment, PhoneSegment
from vocal_analyzer.models.transcription import TranscriptSegment
from vocal_analyzer.perception.pvqd_voice_quality import (
    PVQDArtifactError,
    predict_pvqd_voice_quality,
)

logger = logging.getLogger(__name__)

# Sample-rate skip threshold lives in the leaf ``engine.constants`` module and
# is re-exported at the top of this file so lightweight CLI renderers can read
# it without dragging the acoustics stack. See engine/constants.py.

# Stable, user-facing warning appended to ``measurement_warnings`` whenever the
# PVQD voice-quality perception step fails at runtime (a corrupt/unreadable
# artifact or a domain prediction failure). The detailed reason code still lives
# in ``metric_evidence["voice_quality_perception"]``; this string makes the
# failure visible to CLI/web surfaces that render ``measurement_warnings`` so it
# is no longer a silent gap. Benign cases (no artifact installed, perception
# disabled) intentionally do NOT add this warning.
VOICE_QUALITY_PERCEPTION_FAILED_WARNING: Final[str] = (
    "Voice-quality perception was unsuccessful for this recording."
)
VALID_SIBILANT_ANALYSIS_METHODS: Final[tuple[SibilantAnalysisMethod, ...]] = (
    "off",
    "energy",
    "word_gated",
)
VALID_SPEAKER_SIMILARITY_METHODS: Final[tuple[SpeakerSimilarityMethod, ...]] = (
    "off",
    "cosine",
)

# Process-local inference result reused by web persistence and optional
# reference similarity. Raw vectors never belong in AnalysisResult.
SpeakerEmbeddingData: TypeAlias = tuple[np.ndarray, str, str]


@dataclass
class AnalysisConfig:
    """Configuration for analysis parameters."""

    pitch_floor: float = DEFAULT_PITCH_FLOOR_HZ
    pitch_ceiling: float = DEFAULT_PITCH_CEILING_HZ
    max_formant: float | None = None
    formant_mode: FormantAnalysisMode = DEFAULT_FORMANT_MODE
    adaptive_pitch: bool = True
    optimize_formant_ceiling: bool = True
    preprocess: bool = True
    # Goal profile selects which reference bands the renderer overlays
    # on the measurements. Acoustic extraction is unaffected. See
    # `vocal_analyzer.models.profiles`.
    goal_profile: str = DEFAULT_PROFILE_KEY
    sibilant_method: SibilantAnalysisMethod = DEFAULT_SIBILANT_METHOD
    # Default "off" because the similarity metric needs both a user-supplied
    # ONNX model and a named enrollment to produce output; shipping "cosine"
    # as the default would render as `unavailable` for every fresh install
    # until the user explicitly enrolls a reference. See
    # docs/neural/wespeaker.md for the enrollment workflow.
    speaker_similarity_method: SpeakerSimilarityMethod = "off"
    speaker_reference_name: str | None = None
    enable_voice_quality_perception: bool = True

    def __post_init__(self) -> None:
        validate_pitch_bounds(self.pitch_floor, self.pitch_ceiling)
        validate_profile_key(self.goal_profile)
        if self.sibilant_method not in VALID_SIBILANT_ANALYSIS_METHODS:
            raise ValueError(
                "sibilant_method must be one of "
                + ", ".join(repr(m) for m in VALID_SIBILANT_ANALYSIS_METHODS)
            )
        if self.speaker_similarity_method not in VALID_SPEAKER_SIMILARITY_METHODS:
            raise ValueError(
                "speaker_similarity_method must be one of "
                + ", ".join(repr(m) for m in VALID_SPEAKER_SIMILARITY_METHODS)
            )
        if self.speaker_reference_name is not None:
            if not self.speaker_reference_name:
                raise ValueError("speaker_reference_name must be a non-empty string or None")
            # Reject unsanitisable names at config time so a typo on the
            # CLI fails before the pipeline starts rather than crashing
            # mid-analysis inside load_enrollment.
            try:
                sanitize_name(self.speaker_reference_name)
            except ValueError as exc:
                raise ValueError(f"speaker_reference_name invalid: {exc}") from exc


@dataclass(frozen=True)
class AnalysisWorkspace:
    """Prepared acoustic state for one recording analysis.

    Parselmouth objects stay here as process-local working state and are never
    serialized into ``AnalysisResult``.
    """

    original_sound: parselmouth.Sound
    sound: parselmouth.Sound
    audio_info: AudioInfo
    clipping_fraction: float
    pitch_result: PitchResult
    pitch_frame_track: PitchFrameTrack
    voiced_info: VoicedFrameInfo
    formant_analysis: PreparedFormantAnalysis | None
    effective_pitch_floor_hz: float
    effective_pitch_ceiling_hz: float
    selected_formant_ceiling_hz: float | None


def prepare_analysis_workspace(
    sound: parselmouth.Sound,
    config: AnalysisConfig | None = None,
    file_path: str = "<unknown>",
) -> AnalysisWorkspace:
    """Prepare reusable acoustic state for a single recording.

    The following ``config`` fields are consumed here and *frozen* into
    the returned workspace: ``preprocess``, ``adaptive_pitch``,
    ``pitch_floor``, ``pitch_ceiling``, ``optimize_formant_ceiling``,
    and ``max_formant``. Callers that pass a different ``config`` to
    :func:`analyze_workspace` will silently keep these baked-in values
    while picking up changes only to the fields that ``analyze_workspace``
    re-reads (``formant_mode``, ``sibilant_method``, speaker similarity
    knobs, ``goal_profile``). Reuse the same ``AnalysisConfig`` for both
    calls unless that split is intentional.
    """
    config = config or AnalysisConfig()

    audio_info = validate_audio(sound, Path(file_path))
    clipping_fraction = estimate_clipping_fraction(sound)
    original_sound = sound
    if config.preprocess:
        sound = preprocess_audio(sound)
    pitch_frame_track = extract_pitch_frame_track(
        sound,
        pitch_floor=config.pitch_floor,
        pitch_ceiling=config.pitch_ceiling,
        adaptive=config.adaptive_pitch,
    )
    pitch_result, voiced_info = summarize_pitch_frame_track(pitch_frame_track)
    if len(voiced_info.voiced_times) == 0:
        raise UnusableAudioError(
            "Recording contains no voiced audio and cannot be analyzed reliably."
        )
    # SNR estimation depends on the pitch tracker's voiced/unvoiced
    # decision (see quality.py docstring), so it must run after the
    # pitch frame track is summarized — and after the no-voiced-audio
    # guard above, since the estimator needs at least some voiced
    # frames to anchor against.
    audio_info.estimated_snr_db = estimate_snr_db(sound, voiced_info.voiced_times)
    formant_analysis = None
    selected_formant_ceiling = None
    if audio_info.sample_rate >= LOW_SAMPLE_RATE_SKIP_HZ:
        formant_analysis = prepare_formant_analysis(
            sound,
            pitch_median_hz=pitch_result.median,
            max_formant=config.max_formant,
            optimize_ceiling=config.optimize_formant_ceiling,
            voiced_times=voiced_info.voiced_times,
        )
        selected_formant_ceiling = formant_analysis.formant_ceiling_hz

    return AnalysisWorkspace(
        original_sound=original_sound,
        sound=sound,
        audio_info=audio_info,
        clipping_fraction=clipping_fraction,
        pitch_result=pitch_result,
        pitch_frame_track=pitch_frame_track,
        voiced_info=voiced_info,
        formant_analysis=formant_analysis,
        effective_pitch_floor_hz=pitch_frame_track.effective_floor_hz,
        effective_pitch_ceiling_hz=pitch_frame_track.effective_ceiling_hz,
        selected_formant_ceiling_hz=selected_formant_ceiling,
    )


def analyze_workspace(
    workspace: AnalysisWorkspace,
    config: AnalysisConfig | None = None,
    *,
    transcript_segments: list[TranscriptSegment] | None = None,
    aligned_phone_segments: list[PhoneSegment] | None = None,
    aligned_vowel_segments: list[AlignedVowelSegment] | None = None,
    speaker_embedding: SpeakerEmbeddingData | None = None,
    speaker_similarity_outcome: tuple[SpeakerSimilarityResult | None, str | None] | None = None,
) -> AnalysisResult:
    """Build an ``AnalysisResult`` from a prepared acoustic workspace.

    Re-reads ``config`` fields that drive non-acoustic-prep decisions
    (``formant_mode``, ``sibilant_method``, speaker similarity knobs,
    ``goal_profile``); pitch / preprocess / formant bounds are taken
    from the workspace. ``config.max_formant`` and
    ``config.optimize_formant_ceiling`` are also forwarded to
    :func:`extract_formants`, but are inert there because
    ``analysis=workspace.formant_analysis`` short-circuits the path
    that reads them — they are kept on the call so a future
    ``extract_formants`` change cannot quietly drift from the workspace
    bounds. See :func:`prepare_analysis_workspace` for the full split.
    """
    config = config or AnalysisConfig()
    sound = workspace.sound
    audio_info = workspace.audio_info
    clipping_fraction = workspace.clipping_fraction
    pitch_result = workspace.pitch_result
    voiced_info = workspace.voiced_info

    voice_quality_skip_reason: HarmonicSkipReason | None = None
    if audio_info.sample_rate < LOW_SAMPLE_RATE_SKIP_HZ:
        formant_result = FormantResult()
        voice_quality = None
    else:
        if workspace.formant_analysis is None:
            raise RuntimeError(
                "AnalysisWorkspace is missing formant analysis for sample rate "
                f"{audio_info.sample_rate} Hz."
            )
        formant_result = extract_formants(
            sound,
            voiced_info=voiced_info,
            pitch_median_hz=pitch_result.median,
            max_formant=config.max_formant,
            mode=config.formant_mode,
            optimize_ceiling=config.optimize_formant_ceiling,
            analysis=workspace.formant_analysis,
            aligned_vowel_segments=aligned_vowel_segments,
        )
        # The spectrum comes from the preprocessed sound, so its rate sets Nyquist.
        voice_quality_skip_reason = harmonic_skip_reason(
            pitch_result.median, sound.sampling_frequency
        )
        voice_quality = extract_corrected_voice_quality(
            sound,
            pitch_median_hz=pitch_result.median,
            formant=workspace.formant_analysis.formant,
            voiced_times=voiced_info.voiced_times,
        )
    has_harmonic_quality = voice_quality is not None
    # Complement extractors validate their own inputs independently of H1-H2.
    voice_quality = voice_quality or VoiceQualityResult()
    cpps_db = extract_cpps(sound)
    if cpps_db is not None:
        voice_quality = replace(voice_quality, cpps_db=cpps_db)
    ltas_measures = extract_ltas_measures(sound)
    if ltas_measures is not None:
        voice_quality = replace(
            voice_quality,
            alpha_ratio_db=ltas_measures.alpha_ratio_db,
            hammarberg_index_db=ltas_measures.hammarberg_index_db,
            spectral_slope_db_per_oct=ltas_measures.spectral_slope_db_per_oct,
        )
    perturbation_measures = extract_perturbation_measures(
        sound,
        pitch_floor_hz=workspace.effective_pitch_floor_hz,
        pitch_ceiling_hz=workspace.effective_pitch_ceiling_hz,
    )
    if perturbation_measures is not None:
        voice_quality = replace(
            voice_quality,
            jitter_local_percent=perturbation_measures.jitter_local_percent,
            shimmer_local_percent=perturbation_measures.shimmer_local_percent,
        )
    if not has_harmonic_quality and all(
        value is None
        for value in (
            voice_quality.cpps_db,
            voice_quality.alpha_ratio_db,
            voice_quality.hammarberg_index_db,
            voice_quality.spectral_slope_db_per_oct,
            voice_quality.jitter_local_percent,
            voice_quality.shimmer_local_percent,
        )
    ):
        voice_quality = None
    sibilants = None
    sibilant_word_gated_reason: WordGatedReason | None = None
    if audio_info.sample_rate >= LOW_SAMPLE_RATE_SKIP_HZ:
        if config.sibilant_method == "energy":
            sibilants = extract_sibilant_moments(sound, voiced_info)
        elif config.sibilant_method == "word_gated":
            if aligned_phone_segments:
                outcome = extract_sibilant_moments_phone_gated(
                    sound,
                    voiced_info,
                    aligned_phone_segments,
                )
                sibilants = outcome.result
                sibilant_word_gated_reason = outcome.reason
            elif transcript_segments is None:
                sibilant_word_gated_reason = "transcript_unavailable"
            else:
                outcome = extract_sibilant_moments_word_gated(
                    sound,
                    voiced_info,
                    transcript_segments,
                )
                sibilants = outcome.result
                sibilant_word_gated_reason = outcome.reason
    if speaker_similarity_outcome is None:
        # native_inference loads enrollments and ONNX models, so it is left out
        # of the browser bundle; browser callers always pass an outcome.
        from vocal_analyzer.engine.native_inference import try_compute_speaker_similarity

        speaker_similarity_outcome = try_compute_speaker_similarity(
            sound, audio_info.sample_rate, config, speaker_embedding=speaker_embedding,
        )
    speaker_similarity, speaker_similarity_reason = speaker_similarity_outcome
    effective_pitch_floor = workspace.effective_pitch_floor_hz
    hnr_result = extract_hnr(sound, min_pitch=effective_pitch_floor)
    intensity_result = extract_intensity(sound, min_pitch=effective_pitch_floor)
    primary_formants = formant_result.primary_aggregate()
    measurement_warnings = build_measurement_warnings(
        pitch_median_hz=pitch_result.median,
        f1_median_hz=primary_formants.f1_median if primary_formants is not None else None,
        has_voice_quality=has_harmonic_quality,
        sample_rate_hz=audio_info.sample_rate,
        estimated_snr_db=audio_info.estimated_snr_db,
        clipping_fraction=clipping_fraction,
    )
    f0_tilt_coherence = compute_f0_tilt_coherence(
        pitch_result, voice_quality, get_profile(config.goal_profile)
    )
    metric_evidence = build_metric_evidence(
        pitch_median_hz=pitch_result.median,
        f1_median_hz=primary_formants.f1_median if primary_formants is not None else None,
        sample_rate_hz=audio_info.sample_rate,
        estimated_snr_db=audio_info.estimated_snr_db,
        clipping_fraction=clipping_fraction,
        has_voice_quality=has_harmonic_quality,
        has_formant_dispersion=(formant_result.formant_dispersion_hz is not None),
        voice_quality_correction_failed=(
            voice_quality is not None and voice_quality.correction_failed
        ),
        voice_quality_skip_reason=voice_quality_skip_reason,
        voice_quality_ltas_unavailable=(
            voice_quality is not None
            and voice_quality.alpha_ratio_db is None
            and voice_quality.hammarberg_index_db is None
            and voice_quality.spectral_slope_db_per_oct is None
        ),
        voice_quality_perturbation_unavailable=(
            voice_quality is not None
            and voice_quality.jitter_local_percent is None
            and voice_quality.shimmer_local_percent is None
        ),
        sibilant_method=config.sibilant_method,
        has_sibilants=sibilants is not None,
        sibilant_segment_count=(sibilants.segment_count if sibilants is not None else None),
        sibilant_result_method=sibilants.method if sibilants is not None else None,
        sibilant_word_gated_reason=sibilant_word_gated_reason,
        coherence=f0_tilt_coherence,
        has_speaker_similarity=speaker_similarity is not None,
        speaker_similarity_reason=speaker_similarity_reason,
    )
    if not has_harmonic_quality and audio_info.sample_rate >= LOW_SAMPLE_RATE_SKIP_HZ:
        if voice_quality_skip_reason == "harmonics_above_nyquist":
            measurement_warnings.append(
                "Harmonic voice-quality measures were not taken: twice the median pitch "
                "is above the highest frequency the analysis keeps."
            )
        elif voice_quality_skip_reason is None:
            measurement_warnings.append(
                "Harmonic voice-quality extraction was unsuccessful for this recording."
            )
    if intensity_result.mean_db is None:
        measurement_warnings.append("Intensity measurement was unsuccessful for this recording.")

    from vocal_analyzer.engine.method_versions import ANALYSIS_METHOD_VERSIONS

    method_versions = dict(ANALYSIS_METHOD_VERSIONS)
    # The ceiling search's plausibility floor and identity cost (#484) change
    # formants measured at a searched ceiling only; a fixed max_formant or the
    # pitch heuristic keeps method 1. Below the formant sample-rate floor there
    # is no formant analysis, so the stamp follows the config.
    ceiling_search_ran = (
        workspace.formant_analysis.ceiling_search_ran
        if workspace.formant_analysis is not None
        else config.optimize_formant_ceiling
    )
    if ceiling_search_ran:
        method_versions.update({
            "formants.formant_dispersion_hz": "2",
            "formants.vtl_cm": "2",
            **{f"formants.f{i}_median": "3" for i in (1, 2, 3)},
        })
    if formant_result.whole_recording is None and formant_result.per_vowel is not None:
        method_versions.update({f"formants.f{i}_median": "4" for i in (1, 2, 3)})
    result = AnalysisResult(
        analysis_method_version=method_versions,
        audio_info=audio_info,
        pitch=pitch_result,
        formants=formant_result,
        harmonicity=hnr_result,
        intensity=intensity_result,
        voice_quality=voice_quality,
        sibilants=sibilants,
        speaker_similarity=speaker_similarity,
        measurement_warnings=measurement_warnings,
        metric_evidence=metric_evidence,
        goal_profile=config.goal_profile,
        f0_tilt_coherence=f0_tilt_coherence,
        spectral_tilt=(
            voice_quality.raw_h1_h2_db
            if voice_quality is not None and not voice_quality.raw_h1_h2_suppressed_at_high_f0
            else None
        ),
        voiced_times=voiced_info.voiced_times,
    )
    result.metric_evidence["harmonicity"] = MetricEvidence(
        confidence="high" if hnr_result.mean_hnr_db is not None else "unavailable",
        reasons=() if hnr_result.mean_hnr_db is not None else ("no_valid_harmonicity_frames",),
    )
    _attach_voice_quality_perception(result, config, audio_info.file_path)
    return result


def _attach_voice_quality_perception(
    result: AnalysisResult,
    config: AnalysisConfig,
    file_path: str,
) -> None:
    """Attach the PVQD perception prediction, or a structured unavailable signal.

    Runtime perception failures must never crash analysis, but degrading every
    failure to ``voice_quality_perception=None`` hides *why* it is missing from
    UI/API clients. This records a ``metric_evidence["voice_quality_perception"]``
    reason code so clients can distinguish a disabled model, a missing artifact,
    a corrupt/schema-drifted artifact, and a runtime prediction failure. The
    successful path leaves no evidence entry: the prediction itself carries its
    metadata, and an absent entry means "available".
    """
    if not config.enable_voice_quality_perception:
        result.metric_evidence["voice_quality_perception"] = MetricEvidence(
            confidence="unavailable",
            reasons=("perception_disabled",),
        )
        return
    try:
        prediction = predict_pvqd_voice_quality(result)
    except PVQDArtifactError:
        # Present-but-corrupt artifact: an environment defect, not a benign
        # missing model. Surface it distinctly from a domain prediction failure.
        logger.exception(
            "PVQD voice-quality perception artifact is invalid for %s; continuing without it.",
            file_path,
        )
        result.metric_evidence["voice_quality_perception"] = MetricEvidence(
            confidence="unavailable",
            reasons=("perception_artifact_invalid",),
        )
        result.measurement_warnings.append(VOICE_QUALITY_PERCEPTION_FAILED_WARNING)
        return
    except Exception:
        # Domain prediction failure (e.g. feature schema mismatch, model
        # arithmetic). Isolated so analysis still returns, but flagged.
        logger.exception(
            "PVQD voice-quality perception prediction failed for %s; continuing without it.",
            file_path,
        )
        result.metric_evidence["voice_quality_perception"] = MetricEvidence(
            confidence="unavailable",
            reasons=("perception_prediction_failed",),
        )
        result.measurement_warnings.append(VOICE_QUALITY_PERCEPTION_FAILED_WARNING)
        return
    if prediction is None:
        # Preserve specific eligibility refusals from the predictor.
        result.metric_evidence.setdefault(
            "voice_quality_perception",
            MetricEvidence(
                confidence="unavailable",
                reasons=("perception_artifact_missing",),
            ),
        )
        return
    result.voice_quality_perception = prediction


def analyze_sound(
    sound: parselmouth.Sound,
    config: AnalysisConfig | None = None,
    file_path: str = "<unknown>",
    *,
    transcript_segments: list[TranscriptSegment] | None = None,
    aligned_phone_segments: list[PhoneSegment] | None = None,
    aligned_vowel_segments: list[AlignedVowelSegment] | None = None,
) -> AnalysisResult:
    """Run full analysis on an already-loaded Sound object.

    This is the core analysis function — no file I/O, just computation.
    Useful for testing and programmatic use.

    ``transcript_segments`` and ``aligned_phone_segments`` are consumed
    only when ``config.sibilant_method == "word_gated"``; other methods
    ignore them. Non-empty phone intervals take precedence over
    transcript segments. When ``"word_gated"`` is selected without either
    source, the sibilant result is unavailable with a
    ``transcript_unavailable`` reason.
    ``aligned_vowel_segments`` are consumed only by the additive
    per-vowel formant path; whole-recording formants remain the primary
    continuity baseline when both modes are available.
    """
    config = config or AnalysisConfig()
    workspace = prepare_analysis_workspace(sound, config=config, file_path=file_path)
    return analyze_workspace(
        workspace,
        config=config,
        transcript_segments=transcript_segments,
        aligned_phone_segments=aligned_phone_segments,
        aligned_vowel_segments=aligned_vowel_segments,
    )


def analyze_file(
    file_path: Path,
    config: AnalysisConfig | None = None,
) -> AnalysisResult:
    """Load an audio file and run full analysis.

    This is the main entry point for file-based analysis.
    """
    sound = load_audio(file_path)
    return analyze_sound(sound, config=config, file_path=str(file_path))
