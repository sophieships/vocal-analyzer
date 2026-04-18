"""Tests for F0/spectral-tilt coherence computation."""

from __future__ import annotations

from typing import ClassVar

import pytest

from vocal_analyzer.engine import coherence as coherence_module
from vocal_analyzer.engine.coherence import compute_f0_tilt_coherence
from vocal_analyzer.models.profiles import (
    ANDROGYNOUS_REFERENCE,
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


def test_raw_fallback_matches_corrected_only_input():
    """Corrected and raw should yield the same score when the other is absent;
    proves the fallback actually fed raw into the percentile math."""
    raw_only = VoiceQualityResult(raw_h1_h2_db=5.0, corrected_h1_h2_db=None)
    corrected_only = VoiceQualityResult(raw_h1_h2_db=None, corrected_h1_h2_db=5.0)
    raw_score = compute_f0_tilt_coherence(_pitch(), raw_only, FEMININE_REFERENCE).score
    corrected_score = compute_f0_tilt_coherence(
        _pitch(), corrected_only, FEMININE_REFERENCE
    ).score
    assert raw_score == pytest.approx(corrected_score)


def test_corrected_wins_over_raw_when_both_present():
    """When both fields have values, the corrected path drives the score."""
    both_equal_corrected = VoiceQualityResult(raw_h1_h2_db=5.0, corrected_h1_h2_db=5.0)
    corrected_differs = VoiceQualityResult(raw_h1_h2_db=5.0, corrected_h1_h2_db=8.0)
    equal_score = compute_f0_tilt_coherence(
        _pitch(), both_equal_corrected, FEMININE_REFERENCE
    ).score
    differs_score = compute_f0_tilt_coherence(
        _pitch(), corrected_differs, FEMININE_REFERENCE
    ).score
    assert equal_score != pytest.approx(differs_score)


def test_raw_suppressed_at_high_f0_skips_fallback():
    """When the extractor flagged raw as unreliable at high F0 and
    corrected is missing, coherence should return None rather than
    silently consuming the suppressed raw value."""
    vq = VoiceQualityResult(
        raw_h1_h2_db=5.0,
        corrected_h1_h2_db=None,
        raw_h1_h2_suppressed_at_high_f0=True,
    )
    assert compute_f0_tilt_coherence(_pitch(), vq, FEMININE_REFERENCE) is None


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


def test_coherence_score_is_identical_across_built_in_profiles_today():
    """All four built-ins share the same _BANDS mapping today, so the
    same inputs produce the same score. If a future profile legitimately
    diverges its tilt band, this test becomes a pointer to the call sites
    that should start asserting difference rather than identity."""
    inputs = (_pitch(median=200.0), _voice_quality(corrected=4.5))
    scores = {
        profile.key: compute_f0_tilt_coherence(*inputs, profile).score
        for profile in (
            FEMININE_REFERENCE,
            MASCULINE_REFERENCE,
            ANDROGYNOUS_REFERENCE,
            CUSTOM_TRACKING_ONLY,
        )
    }
    reference = scores["feminine_reference"]
    for score in scores.values():
        assert score == pytest.approx(reference)


def test_matched_threshold_is_inclusive_at_exact_boundary(monkeypatch):
    """Score exactly at _MATCHED_THRESHOLD (0.7) classifies as matched.
    Exercising the inclusive boundary guards the `>=` comparison from
    being accidentally changed to `>` by a future refactor."""
    monkeypatch.setattr(coherence_module, "_MATCHED_THRESHOLD", 0.7)
    monkeypatch.setattr(coherence_module, "_DIVERGENT_THRESHOLD", 0.3)

    class _FixedRanges:
        def position(self, value: float) -> float:
            return value

    class _FixedProfile:
        metric_targets: ClassVar[dict] = {
            "pitch": _FixedRanges(),
            "spectral_tilt": _FixedRanges(),
        }

    # pitch_pos = 0.5, tilt_pos = 0.8 -> score = 1 - 0.3 = 0.7 (exact boundary)
    pitch = _pitch(median=0.5)
    vq = _voice_quality(corrected=0.8)
    coherence = compute_f0_tilt_coherence(pitch, vq, _FixedProfile())
    assert coherence.score == pytest.approx(0.7)
    assert coherence.classification == "matched"


def test_divergent_threshold_is_inclusive_at_exact_boundary(monkeypatch):
    """Score exactly at _DIVERGENT_THRESHOLD (0.3) classifies as divergent."""
    monkeypatch.setattr(coherence_module, "_MATCHED_THRESHOLD", 0.7)
    monkeypatch.setattr(coherence_module, "_DIVERGENT_THRESHOLD", 0.3)

    class _FixedRanges:
        def position(self, value: float) -> float:
            return value

    class _FixedProfile:
        metric_targets: ClassVar[dict] = {
            "pitch": _FixedRanges(),
            "spectral_tilt": _FixedRanges(),
        }

    # pitch_pos = 0.1, tilt_pos = 0.8 -> score = 1 - 0.7 = 0.3 (exact boundary)
    pitch = _pitch(median=0.1)
    vq = _voice_quality(corrected=0.8)
    coherence = compute_f0_tilt_coherence(pitch, vq, _FixedProfile())
    assert coherence.score == pytest.approx(0.3)
    assert coherence.classification == "divergent"


def test_returns_none_when_profile_missing_tilt_band():
    """A profile whose metric_targets lacks spectral_tilt should short-
    circuit to None. No built-in omits it today; this guards the
    defensive branch in compute_f0_tilt_coherence."""

    class _FixedRanges:
        def position(self, value: float) -> float:
            return 0.5

    class _NoTiltProfile:
        metric_targets: ClassVar[dict] = {"pitch": _FixedRanges()}

    assert (
        compute_f0_tilt_coherence(_pitch(), _voice_quality(), _NoTiltProfile())
        is None
    )
