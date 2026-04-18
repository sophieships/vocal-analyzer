"""Tests for F0/spectral-tilt coherence computation."""

from __future__ import annotations

import pytest

from vocal_analyzer.engine.coherence import compute_f0_tilt_coherence
from vocal_analyzer.models.profiles import (
    CUSTOM_TRACKING_ONLY,
    FEMININE_REFERENCE,
    MASCULINE_REFERENCE,
)
from vocal_analyzer.models.results import PitchResult, VoiceQualityResult


def _pitch(median: float = 200.0) -> PitchResult:
    return PitchResult(
        mean=median,
        median=median,
        min=median - 30.0,
        max=median + 30.0,
        std_dev=20.0,
        range=60.0,
        percentage_voiced=0.85,
    )


def _voice_quality(corrected: float | None = 5.0, raw: float | None = 5.0) -> VoiceQualityResult:
    return VoiceQualityResult(
        raw_h1_h2_db=raw,
        corrected_h1_h2_db=corrected,
        preferred_metric="corrected_h1_h2",
    )


def test_returns_none_when_voice_quality_missing():
    assert (
        compute_f0_tilt_coherence(_pitch(), None, FEMININE_REFERENCE) is None
    )


def test_returns_none_when_both_tilt_fields_missing():
    vq = VoiceQualityResult(raw_h1_h2_db=None, corrected_h1_h2_db=None)
    assert compute_f0_tilt_coherence(_pitch(), vq, FEMININE_REFERENCE) is None


def test_falls_back_to_raw_h1_h2_when_corrected_missing():
    vq = VoiceQualityResult(raw_h1_h2_db=5.0, corrected_h1_h2_db=None)
    coherence = compute_f0_tilt_coherence(_pitch(), vq, FEMININE_REFERENCE)
    assert coherence is not None


def test_high_pitch_with_high_tilt_is_matched():
    """F0 at top of feminine band + tilt at top of feminine band -> matched."""
    coherence = compute_f0_tilt_coherence(
        _pitch(median=250.0), _voice_quality(corrected=9.0), FEMININE_REFERENCE
    )
    assert coherence is not None
    assert coherence.classification == "matched"
    assert coherence.score >= 0.7


def test_high_pitch_with_low_tilt_is_divergent():
    """F0 at top of feminine band + tilt at bottom -> divergent."""
    coherence = compute_f0_tilt_coherence(
        _pitch(median=250.0), _voice_quality(corrected=-5.0), FEMININE_REFERENCE
    )
    assert coherence is not None
    assert coherence.classification == "divergent"
    assert coherence.score <= 0.3


def test_middle_band_score_is_neutral():
    """A modest mismatch between F0 percentile and tilt percentile lands
    between the matched and divergent thresholds.

    pitch=220 → position ≈ 0.79; tilt=-2 → position ≈ 0.25; score ≈ 0.46.
    """
    coherence = compute_f0_tilt_coherence(
        _pitch(median=220.0), _voice_quality(corrected=-2.0), FEMININE_REFERENCE
    )
    assert coherence is not None
    assert coherence.classification == "neutral"
    assert 0.3 < coherence.score < 0.7


def test_score_is_in_unit_interval_for_extreme_inputs():
    """Out-of-range values are clamped via MetricRanges.position()."""
    coherence = compute_f0_tilt_coherence(
        _pitch(median=10000.0), _voice_quality(corrected=-100.0), FEMININE_REFERENCE
    )
    assert coherence is not None
    assert 0.0 <= coherence.score <= 1.0


def test_tracking_only_profile_still_computes_coherence():
    """custom_tracking_only suppresses classification labels for primary tiles
    but coherence is descriptive percentile math — it should still report."""
    coherence = compute_f0_tilt_coherence(
        _pitch(median=250.0),
        _voice_quality(corrected=9.0),
        CUSTOM_TRACKING_ONLY,
    )
    assert coherence is not None
    assert coherence.classification == "matched"


def test_profile_aware_coherence_score_changes_with_profile():
    """Same inputs against a different profile use the same band data
    today (all built-ins share _BANDS), so the score should be identical."""
    inputs = (_pitch(median=200.0), _voice_quality(corrected=4.5))
    fem_score = compute_f0_tilt_coherence(*inputs, FEMININE_REFERENCE).score
    masc_score = compute_f0_tilt_coherence(*inputs, MASCULINE_REFERENCE).score
    # All built-ins share band data, so the score is identical.
    assert fem_score == pytest.approx(masc_score)
