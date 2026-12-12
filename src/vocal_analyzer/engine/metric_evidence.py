"""Per-metric evidence: the confidence level and reason codes of each metric family.

The reason codes encode the recording conditions that
:mod:`vocal_analyzer.engine.measurement_warnings` describes in prose, as short
tokens the interfaces map to their own text.
"""

from __future__ import annotations

from typing import Final

from vocal_analyzer.engine.analysis_types import SibilantAnalysisMethod
from vocal_analyzer.engine.constants import LOW_SAMPLE_RATE_SKIP_HZ, NARROWBAND_MAX_HZ
from vocal_analyzer.engine.quality import CLIPPING_WARNING_FRACTION, SNR_WARNING_THRESHOLD_DB
from vocal_analyzer.engine.sibilant_stage import WordGatedReason
from vocal_analyzer.engine.voice_quality_correction import HarmonicSkipReason
from vocal_analyzer.models.acoustics import HIGH_F0_SUPPRESSION_HZ
from vocal_analyzer.models.results import (
    AnalysisResult,
    ConfidenceLevel,
    F0TiltCoherence,
    MetricEvidence,
)

_CONFIDENCE_ORDER: Final[tuple[ConfidenceLevel, ...]] = (
    "unavailable",
    "low",
    "moderate",
    "high",
)


def flag_low_bandwidth(result: AnalysisResult) -> bool:
    """A low-pass channel can bias both formant spacing and spectral scale."""
    if result.audio_info.sample_rate < LOW_SAMPLE_RATE_SKIP_HZ:
        return False
    bandwidth = result.audio_info.effective_bandwidth_hz
    if bandwidth is None or bandwidth > NARROWBAND_MAX_HZ:
        return False
    for key in ("resonance", "resonance_scale"):
        evidence = result.metric_evidence.get(key, MetricEvidence(confidence="high"))
        result.metric_evidence[key] = MetricEvidence(
            confidence="unavailable" if evidence.confidence == "unavailable" else "low",
            reasons=(*evidence.reasons, "low_effective_bandwidth"),
        )
    return True


def _downgrade(confidence: ConfidenceLevel) -> ConfidenceLevel:
    """Shift ``confidence`` one step toward 'unavailable' (clamped)."""
    idx = _CONFIDENCE_ORDER.index(confidence)
    return _CONFIDENCE_ORDER[max(0, idx - 1)]


def _build_pitch_evidence() -> MetricEvidence:
    """Pitch evidence, always 'high' at this point in the pipeline.

    ``analyze_sound`` only reaches metric-evidence construction when at
    least one voiced frame exists (the no-voiced-audio case raises
    ``UnusableAudioError`` earlier), so 'unavailable' is unreachable here.
    """
    return MetricEvidence(confidence="high")


def _build_resonance_evidence(
    *,
    pitch_median_hz: float,
    f1_median_hz: float | None,
    low_sample_rate: bool,
    low_snr: bool,
    clipped: bool,
    has_formant_dispersion: bool,
) -> MetricEvidence:
    """Resonance confidence: 'unavailable' below the 16 kHz skip threshold or
    when whole-recording formant dispersion is missing (including per-vowel-only
    analysis), otherwise 'high' downgraded once per
    stacked caveat via ``_downgrade``."""
    resonance_reasons: list[str] = []
    resonance_confidence: ConfidenceLevel
    if low_sample_rate:
        resonance_confidence = "unavailable"
        resonance_reasons.append("sample_rate_below_16khz")
    elif not has_formant_dispersion:
        resonance_confidence = "unavailable"
        resonance_reasons.append("insufficient_usable_formants")
    else:
        resonance_confidence = "high"
        if pitch_median_hz > 200.0:
            resonance_confidence = _downgrade(resonance_confidence)
            resonance_reasons.append("high_f0_burg_instability")
        if f1_median_hz is not None and f1_median_hz > 0 and pitch_median_hz > (0.8 * f1_median_hz):
            resonance_confidence = _downgrade(resonance_confidence)
            resonance_reasons.append("source_filter_coupling")
        if low_snr:
            resonance_confidence = _downgrade(resonance_confidence)
            resonance_reasons.append("low_snr")
        if clipped:
            resonance_confidence = _downgrade(resonance_confidence)
            resonance_reasons.append("clipping_detected")
    return MetricEvidence(
        confidence=resonance_confidence,
        reasons=tuple(resonance_reasons),
    )


def _build_voice_quality_evidence(
    *,
    pitch_median_hz: float,
    low_sample_rate: bool,
    low_snr: bool,
    clipped: bool,
    has_voice_quality: bool,
    voice_quality_skip_reason: HarmonicSkipReason | None,
    voice_quality_correction_failed: bool,
    voice_quality_ltas_unavailable: bool,
    voice_quality_perturbation_unavailable: bool,
) -> MetricEvidence:
    """Voice-quality confidence: 'unavailable' below the skip threshold or when
    H1-H2 was skipped or failed, otherwise a flat high -> low ladder where any caveat pins
    'low' while ``ltas_unavailable`` / ``perturbation_unavailable`` add reasons
    without degrading confidence."""
    voice_quality_reasons: list[str] = []
    voice_quality_confidence: ConfidenceLevel
    if low_sample_rate:
        voice_quality_confidence = "unavailable"
        voice_quality_reasons.append("sample_rate_below_16khz")
    elif not has_voice_quality:
        voice_quality_confidence = "unavailable"
        voice_quality_reasons.append(voice_quality_skip_reason or "voice_quality_extraction_failed")
    else:
        voice_quality_confidence = "high"
        if pitch_median_hz > HIGH_F0_SUPPRESSION_HZ:
            voice_quality_confidence = "low"
            voice_quality_reasons.append("high_f0_suppression")
        if low_snr:
            voice_quality_confidence = "low"
            voice_quality_reasons.append("low_snr")
        if clipped:
            voice_quality_confidence = "low"
            voice_quality_reasons.append("clipping_detected")
        if voice_quality_correction_failed:
            voice_quality_confidence = "low"
            voice_quality_reasons.append("correction_failed")
        if voice_quality_ltas_unavailable:
            voice_quality_reasons.append("ltas_unavailable")
        if voice_quality_perturbation_unavailable:
            voice_quality_reasons.append("perturbation_unavailable")
    return MetricEvidence(
        confidence=voice_quality_confidence,
        reasons=tuple(voice_quality_reasons),
    )


def _build_coherence_evidence(
    *,
    pitch_evidence: MetricEvidence,
    voice_quality_evidence: MetricEvidence,
    coherence: F0TiltCoherence | None,
) -> MetricEvidence:
    """F0-tilt coherence evidence derived from pitch and voice_quality.

    When the coherence record exists, confidence is the worse of
    pitch/voice_quality (both inputs feed the score). When coherence
    is None, confidence is ``unavailable`` and we still merge upstream
    reasons (after ``insufficient_data``) so the UI can cite why tilt
    or pitch was unusable.
    """
    merged_reasons: list[str] = []
    seen: set[str] = set()
    upstream_reasons: tuple[str, ...] = (
        *pitch_evidence.reasons,
        *voice_quality_evidence.reasons,
    )
    if coherence is None:
        upstream_reasons = ("insufficient_data", *upstream_reasons)
    for reason in upstream_reasons:
        if reason not in seen:
            seen.add(reason)
            merged_reasons.append(reason)

    coherence_confidence: ConfidenceLevel
    if coherence is None:
        coherence_confidence = "unavailable"
    else:
        pitch_idx = _CONFIDENCE_ORDER.index(pitch_evidence.confidence)
        vq_idx = _CONFIDENCE_ORDER.index(voice_quality_evidence.confidence)
        coherence_confidence = _CONFIDENCE_ORDER[min(pitch_idx, vq_idx)]
    return MetricEvidence(
        confidence=coherence_confidence,
        reasons=tuple(merged_reasons),
    )


def _build_sibilant_evidence(
    *,
    low_sample_rate: bool,
    low_snr: bool,
    clipped: bool,
    sibilant_method: SibilantAnalysisMethod,
    has_sibilants: bool,
    sibilant_segment_count: int | None,
    sibilant_result_method: str | None,
    sibilant_word_gated_reason: WordGatedReason | None,
) -> MetricEvidence:
    """Sibilant confidence: heuristic detector tops out at 'moderate';
    word/phone-gated agreement unlocks 'high'; low SNR or sparse coverage
    lowers to 'low'; the various gate failures map to 'unavailable' reasons."""
    sibilant_reasons: list[str] = []
    sibilant_confidence: ConfidenceLevel
    if sibilant_method == "off":
        sibilant_confidence = "unavailable"
        sibilant_reasons.append("sibilant_analysis_disabled")
    elif low_sample_rate:
        sibilant_confidence = "unavailable"
        sibilant_reasons.append("sample_rate_below_16khz")
    elif sibilant_method == "word_gated" and sibilant_word_gated_reason == (
        "transcript_unavailable"
    ):
        sibilant_confidence = "unavailable"
        sibilant_reasons.append("transcript_unavailable")
    elif sibilant_method == "word_gated" and sibilant_word_gated_reason == ("no_sibilant_words"):
        sibilant_confidence = "unavailable"
        sibilant_reasons.append("no_sibilant_words_in_transcript")
    elif sibilant_method == "word_gated" and sibilant_word_gated_reason == ("no_frames_detected"):
        sibilant_confidence = "unavailable"
        sibilant_reasons.append("no_sibilant_frames_in_words")
    elif sibilant_method == "word_gated" and sibilant_word_gated_reason == ("no_sibilant_phones"):
        sibilant_confidence = "unavailable"
        sibilant_reasons.append("no_sibilant_phones_in_alignment")
    elif sibilant_method == "word_gated" and sibilant_word_gated_reason == (
        "no_sibilant_frames_in_phones"
    ):
        sibilant_confidence = "unavailable"
        sibilant_reasons.append("no_sibilant_frames_in_phones")
    elif not has_sibilants:
        sibilant_confidence = "unavailable"
        sibilant_reasons.append("no_sibilant_detected")
    else:
        if sibilant_method == "word_gated":
            sibilant_confidence = "high"
            sibilant_reasons.append(
                "phone_gated" if sibilant_result_method == "phone_gated" else "word_gated"
            )
        else:
            sibilant_confidence = "moderate"
            sibilant_reasons.append("heuristic_detector")
        if low_snr:
            sibilant_confidence = "low"
            sibilant_reasons.append("low_snr")
        if clipped:
            sibilant_confidence = "low"
            sibilant_reasons.append("clipping_detected")
        if sibilant_segment_count is not None and sibilant_segment_count < 3:
            sibilant_confidence = "low"
            sibilant_reasons.append("sibilant_low_coverage")
    return MetricEvidence(
        confidence=sibilant_confidence,
        reasons=tuple(sibilant_reasons),
    )


def _build_similarity_evidence(
    *,
    has_speaker_similarity: bool,
    speaker_similarity_reason: str | None,
) -> MetricEvidence:
    """Speaker-similarity confidence: present values top out at 'moderate' with a
    ``descriptive_cue`` reason; missing values are 'unavailable' tagged with the
    gate reason code."""
    speaker_similarity_reasons: list[str] = []
    speaker_similarity_confidence: ConfidenceLevel
    if has_speaker_similarity:
        speaker_similarity_confidence = "moderate"
        # Single reason token the UI can map to a non-judgmental caption
        # ("descriptive tracking cue, not speaker verification"). The cap
        # is deliberate: even a perfect cosine doesn't license higher
        # confidence when the reference is a user's own recording.
        speaker_similarity_reasons.append("descriptive_cue")
    else:
        speaker_similarity_confidence = "unavailable"
        speaker_similarity_reasons.append(
            speaker_similarity_reason or "speaker_similarity_disabled"
        )
    return MetricEvidence(
        confidence=speaker_similarity_confidence,
        reasons=tuple(speaker_similarity_reasons),
    )


def build_metric_evidence(
    *,
    pitch_median_hz: float,
    f1_median_hz: float | None,
    sample_rate_hz: int,
    estimated_snr_db: float | None,
    clipping_fraction: float = 0.0,
    has_voice_quality: bool,
    has_formant_dispersion: bool,
    voice_quality_correction_failed: bool,
    voice_quality_skip_reason: HarmonicSkipReason | None = None,
    voice_quality_ltas_unavailable: bool = False,
    voice_quality_perturbation_unavailable: bool = False,
    sibilant_method: SibilantAnalysisMethod = "energy",
    has_sibilants: bool = False,
    sibilant_segment_count: int | None = None,
    sibilant_result_method: str | None = None,
    sibilant_word_gated_reason: WordGatedReason | None = None,
    coherence: F0TiltCoherence | None = None,
    has_speaker_similarity: bool = False,
    speaker_similarity_reason: str | None = None,
) -> dict[str, MetricEvidence]:
    """Return structured per-metric confidence parallel to measurement warnings.

    Encodes the same measurement caveats as ``build_measurement_warnings``
    into short token reason codes the UI can map to display strings, rather
    than the human-readable prose emitted for ``measurement_warnings``.
    Policy:
      - pitch: always 'high' here; ``analyze_sound`` only reaches this
        point when at least one voiced frame exists (the no-voiced-audio
        case raises ``UnusableAudioError`` earlier, so 'unavailable' is
        unreachable — keeping the slot reserved for future downgrades).
      - resonance: 'unavailable' below the 16 kHz skip threshold or when
        formant dispersion could not be computed; otherwise downgrades
        once per caveat via ``_downgrade`` (high F0 > 200 Hz,
        source-filter coupling F0 > 0.8·F1, low SNR < 30 dB), so all
        three caveats stacked land on 'unavailable'.
      - voice_quality: 'unavailable' below the skip threshold or when
        H1-H2 is missing. The reason is ``voice_quality_skip_reason``
        (``harmonics_invalid_pitch`` or ``harmonics_above_nyquist``) when the
        median pitch ruled H1-H2 out, else ``voice_quality_extraction_failed``.
        When available, uses a flat
        high → low ladder rather than the graduated downgrade resonance
        gets: any of ``high_f0_suppression`` (F0 > 175 Hz, i.e. the
        ``HIGH_F0_SUPPRESSION_HZ`` constant from models/acoustics.py),
        ``low_snr``, or ``correction_failed`` pins confidence at 'low'.
        Stacking multiple caveats still yields 'low' (not 'unavailable'),
        because a value exists and the UI wants to show it flagged.
        ``voice_quality_ltas_unavailable`` adds an ``ltas_unavailable``
        reason without degrading confidence — LTAS is a complement,
        not a gate on the primary H1-H2 / CPPS verdict.
        ``voice_quality_perturbation_unavailable`` behaves the same way
        for local jitter/shimmer.
      - sibilants: the energy detector is descriptive and heuristic, so
        available values top out at 'moderate' with a
        ``heuristic_detector`` reason. The optional word_gated detector
        runs the same spectral pipeline inside transcript words whose
        orthography suggests /s/ or /z/. When aligned /s z/ phones are
        supplied, the same path can gate by phone windows instead and
        reports ``phone_gated``. Agreement of both signals unlocks
        'high'. Low SNR or fewer than 3 segments lowers either path to
        'low'. Missing values are
        unavailable with a reason distinguishing
        ``sibilant_analysis_disabled`` (method off),
        ``sample_rate_below_16khz`` (gated), ``no_sibilant_detected``
        (ran but nothing found), ``transcript_unavailable`` (word_gated
        selected without a transcript),
        ``no_sibilant_words_in_transcript`` (transcript present but no
        qualifying words), or ``no_sibilant_frames_in_words``
        (qualifying words present but the spectral detector rejected
        every frame inside them), plus phone-alignment equivalents
        ``no_sibilant_phones_in_alignment`` and
        ``no_sibilant_frames_in_phones``.
      - speaker_similarity: present values top out at 'moderate' with a
        ``descriptive_cue`` reason so the UI cannot mis-frame a
        user-reference cosine as speaker verification. Missing values
        are ``unavailable`` with a reason identifying which gate
        blocked the pipeline: ``speaker_similarity_disabled``,
        ``no_reference``, ``sample_rate_below_16khz``,
        ``onnxruntime_not_available``, ``model_not_downloaded``,
        ``model_not_installed`` (browser version, whose speaker model is
        not installed), ``enrollment_not_found``, ``enrollment_malformed``,
        ``embedding_model_mismatch``, ``model_integrity_mismatch``,
        ``audio_too_short``, ``embedding_unusable``, ``inference_failed``,
        or ``native_inference_not_loaded`` (an engine call without a
        native outcome). See
        :func:`~vocal_analyzer.engine.neural.speaker_similarity.resolve_speaker_similarity`
        for the gate order.
    """
    low_sample_rate = sample_rate_hz < LOW_SAMPLE_RATE_SKIP_HZ
    low_snr = estimated_snr_db is not None and estimated_snr_db < SNR_WARNING_THRESHOLD_DB
    clipped = clipping_fraction >= CLIPPING_WARNING_FRACTION

    pitch_evidence = _build_pitch_evidence()
    voice_quality_evidence = _build_voice_quality_evidence(
        pitch_median_hz=pitch_median_hz,
        low_sample_rate=low_sample_rate,
        low_snr=low_snr,
        clipped=clipped,
        has_voice_quality=has_voice_quality,
        voice_quality_skip_reason=voice_quality_skip_reason,
        voice_quality_correction_failed=voice_quality_correction_failed,
        voice_quality_ltas_unavailable=voice_quality_ltas_unavailable,
        voice_quality_perturbation_unavailable=voice_quality_perturbation_unavailable,
    )
    return {
        "pitch": pitch_evidence,
        "resonance": _build_resonance_evidence(
            pitch_median_hz=pitch_median_hz,
            f1_median_hz=f1_median_hz,
            low_sample_rate=low_sample_rate,
            low_snr=low_snr,
            clipped=clipped,
            has_formant_dispersion=has_formant_dispersion,
        ),
        "voice_quality": voice_quality_evidence,
        "f0_tilt_coherence": _build_coherence_evidence(
            pitch_evidence=pitch_evidence,
            voice_quality_evidence=voice_quality_evidence,
            coherence=coherence,
        ),
        "sibilants": _build_sibilant_evidence(
            low_sample_rate=low_sample_rate,
            low_snr=low_snr,
            clipped=clipped,
            sibilant_method=sibilant_method,
            has_sibilants=has_sibilants,
            sibilant_segment_count=sibilant_segment_count,
            sibilant_result_method=sibilant_result_method,
            sibilant_word_gated_reason=sibilant_word_gated_reason,
        ),
        "speaker_similarity": _build_similarity_evidence(
            has_speaker_similarity=has_speaker_similarity,
            speaker_similarity_reason=speaker_similarity_reason,
        ),
    }
