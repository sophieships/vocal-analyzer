"""Tests for VoiceGoalProfile and the four built-in profiles."""

from __future__ import annotations

import pytest

from vocal_analyzer.models.profiles import (
    ANDROGYNOUS_REFERENCE,
    BUILTIN_PROFILES,
    CUSTOM_TRACKING_ONLY,
    DEFAULT_PROFILE_KEY,
    FEMININE_REFERENCE,
    MASCULINE_REFERENCE,
    PITCH_METRIC,
    RESONANCE_METRIC,
    SPECTRAL_TILT_METRIC,
    VoiceGoalProfile,
    get_profile,
)
from vocal_analyzer.models.ranges import (
    FORMANT_DISPERSION_RANGES,
    PITCH_RANGES,
    SPECTRAL_TILT_RANGES,
)


def test_builtin_profiles_resolve_by_key() -> None:
    assert get_profile("feminine_reference") is FEMININE_REFERENCE
    assert get_profile("masculine_reference") is MASCULINE_REFERENCE
    assert get_profile("androgynous_reference") is ANDROGYNOUS_REFERENCE
    assert get_profile("custom_tracking_only") is CUSTOM_TRACKING_ONLY


def test_default_profile_is_feminine_reference() -> None:
    assert FEMININE_REFERENCE.key == DEFAULT_PROFILE_KEY


def test_unknown_profile_raises_with_valid_list() -> None:
    with pytest.raises(ValueError, match="Unknown voice goal profile 'bogus'"):
        get_profile("bogus")


def test_builtin_profiles_registry_contains_all_four() -> None:
    assert set(BUILTIN_PROFILES) == {
        "feminine_reference",
        "masculine_reference",
        "androgynous_reference",
        "custom_tracking_only",
    }


def test_feminine_reference_matches_legacy_classification() -> None:
    """Regression guard: the feminine_reference profile must produce
    classifications identical to today's hardcoded ranges, so the
    default render matches the descriptive-framing release."""
    pitch_band = FEMININE_REFERENCE.metric_targets[PITCH_METRIC]
    resonance_band = FEMININE_REFERENCE.metric_targets[RESONANCE_METRIC]
    assert pitch_band is PITCH_RANGES
    assert resonance_band is FORMANT_DISPERSION_RANGES
    assert pitch_band.classify(120.0) == "masculine"
    assert pitch_band.classify(200.0) == "feminine"
    assert resonance_band.classify(1000.0) == "masculine"
    assert resonance_band.classify(1200.0) == "feminine"


def test_reference_profiles_target_their_named_band() -> None:
    assert FEMININE_REFERENCE.target_labels[PITCH_METRIC] == "feminine"
    assert FEMININE_REFERENCE.target_labels[RESONANCE_METRIC] == "feminine"
    assert MASCULINE_REFERENCE.target_labels[PITCH_METRIC] == "masculine"
    assert MASCULINE_REFERENCE.target_labels[RESONANCE_METRIC] == "masculine"
    assert ANDROGYNOUS_REFERENCE.target_labels[PITCH_METRIC] == "androgynous"
    assert ANDROGYNOUS_REFERENCE.target_labels[RESONANCE_METRIC] == "androgynous"


def test_reference_profiles_classify_pitch_and_resonance() -> None:
    for profile in (FEMININE_REFERENCE, MASCULINE_REFERENCE, ANDROGYNOUS_REFERENCE):
        assert profile.classify_metrics == frozenset({PITCH_METRIC, RESONANCE_METRIC})


def test_tracking_only_has_no_targets_and_no_classify_metrics() -> None:
    assert dict(CUSTOM_TRACKING_ONLY.target_labels) == {}
    assert CUSTOM_TRACKING_ONLY.classify_metrics == frozenset()


def test_tracking_only_still_carries_band_data_for_position_rendering() -> None:
    """Even tracking-only profiles expose the underlying band data so
    renderers can draw the gauge backdrop; they just skip the
    'in feminine band' label."""
    assert CUSTOM_TRACKING_ONLY.metric_targets[PITCH_METRIC] is PITCH_RANGES


def test_metric_targets_is_immutable_view() -> None:
    """Frozen dataclass + MappingProxyType prevents accidental
    mutation through the public view."""
    with pytest.raises(TypeError):
        FEMININE_REFERENCE.metric_targets["bogus"] = PITCH_RANGES  # type: ignore[index]


def test_target_labels_is_immutable_view() -> None:
    with pytest.raises(TypeError):
        FEMININE_REFERENCE.target_labels[PITCH_METRIC] = "bogus"  # type: ignore[index]


def test_profile_field_reassignment_is_blocked_by_frozen_dataclass() -> None:
    with pytest.raises((AttributeError, TypeError)):
        FEMININE_REFERENCE.key = "renamed"  # type: ignore[misc]


def test_voice_goal_profile_coerces_loose_inputs_to_immutable_types() -> None:
    """Construction from raw dict / set inputs should still produce
    immutable internal storage."""
    profile = VoiceGoalProfile(
        key="custom_test",
        display_name="Custom test profile",
        description="for tests",
        metric_targets={PITCH_METRIC: PITCH_RANGES},
        target_labels={PITCH_METRIC: "feminine"},
        classify_metrics={PITCH_METRIC},
    )

    with pytest.raises(TypeError):
        profile.metric_targets["x"] = PITCH_RANGES  # type: ignore[index]
    with pytest.raises(TypeError):
        profile.target_labels["x"] = "y"  # type: ignore[index]
    assert isinstance(profile.classify_metrics, frozenset)


def test_all_builtins_expose_spectral_tilt_band() -> None:
    """F0/spectral-tilt coherence (#101) needs the band data on every profile,
    including custom_tracking_only — coherence is descriptive percentile math,
    not classification."""
    for profile in BUILTIN_PROFILES.values():
        assert profile.metric_targets[SPECTRAL_TILT_METRIC] is SPECTRAL_TILT_RANGES


def test_spectral_tilt_is_not_added_to_classify_metrics() -> None:
    """C1 only exposes the band; no profile promotes spectral_tilt to a
    classified primary metric tile. Coherence consumes the band directly."""
    for profile in BUILTIN_PROFILES.values():
        assert SPECTRAL_TILT_METRIC not in profile.classify_metrics


def test_classify_metrics_must_be_subset_of_metric_targets() -> None:
    """A name in classify_metrics without a matching target band would
    blow up later in the renderer; reject at construction."""
    with pytest.raises(ValueError, match="classify_metrics references metrics"):
        VoiceGoalProfile(
            key="bad_classify",
            display_name="Bad classify",
            description="for tests",
            metric_targets={PITCH_METRIC: PITCH_RANGES},
            target_labels={PITCH_METRIC: "feminine"},
            classify_metrics={PITCH_METRIC, "voice_quality"},
        )


def test_target_labels_must_be_subset_of_metric_targets() -> None:
    """A target_labels entry without a matching band is meaningless."""
    with pytest.raises(ValueError, match="target_labels references metrics"):
        VoiceGoalProfile(
            key="bad_labels",
            display_name="Bad labels",
            description="for tests",
            metric_targets={PITCH_METRIC: PITCH_RANGES},
            target_labels={PITCH_METRIC: "feminine", "spectral_tilt": "feminine"},
            classify_metrics={PITCH_METRIC},
        )
