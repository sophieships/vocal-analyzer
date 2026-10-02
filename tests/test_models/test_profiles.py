"""Tests for VoiceGoalProfile and the four built-in profiles."""

from __future__ import annotations

import pytest

from vocal_analyzer.models.profiles import (
    ANDROGYNOUS_REFERENCE,
    BUILTIN_PROFILES,
    CUSTOM_TRACKING_ONLY,
    EXPRESSIVENESS_METRIC,
    FEMININE_REFERENCE,
    MASCULINE_REFERENCE,
    PITCH_METRIC,
    RESONANCE_METRIC,
    BandOverride,
    VoiceGoalProfile,
    get_profile,
    resolve_effective_profile,
)
from vocal_analyzer.models.ranges import (
    EXPRESSIVENESS_RANGES,
    PITCH_RANGES,
)


def test_unknown_profile_raises_with_valid_list() -> None:
    with pytest.raises(ValueError, match="Unknown voice goal profile 'bogus'"):
        get_profile("bogus")


def test_reference_profiles_share_nonclassified_expressiveness_target() -> None:
    for profile in (FEMININE_REFERENCE, MASCULINE_REFERENCE, ANDROGYNOUS_REFERENCE):
        label = profile.target_labels[EXPRESSIVENESS_METRIC]
        band = getattr(profile.metric_targets[EXPRESSIVENESS_METRIC], label)
        assert band.low == 3.0
        assert band.high == 6.0
        assert profile.metric_targets[EXPRESSIVENESS_METRIC] is EXPRESSIVENESS_RANGES
        assert EXPRESSIVENESS_METRIC not in profile.classify_metrics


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


# --- resolve_effective_profile ----------------------------------------------


def test_resolve_show_classification_off_empties_classify_metrics() -> None:
    """Gender coding off mirrors CUSTOM_TRACKING_ONLY, but keeps target bands."""
    resolved = resolve_effective_profile(FEMININE_REFERENCE, {}, show_classification=False)
    assert resolved.classify_metrics == frozenset()
    # Target labels + bands are retained so meters/timeline still know the band.
    assert dict(resolved.target_labels) == dict(FEMININE_REFERENCE.target_labels)
    assert resolved.metric_targets[PITCH_METRIC] is FEMININE_REFERENCE.metric_targets[PITCH_METRIC]


def test_resolve_override_reshapes_target_band() -> None:
    resolved = resolve_effective_profile(
        FEMININE_REFERENCE,
        {RESONANCE_METRIC: BandOverride(low=1200.0, high=1400.0)},
    )
    feminine_band = resolved.target_bands[RESONANCE_METRIC]
    assert feminine_band.low == 1200.0
    assert feminine_band.high == 1400.0
    # The base profile is untouched (pure function).
    assert FEMININE_REFERENCE.metric_targets[RESONANCE_METRIC].feminine.low == 1175


def test_resolve_override_reshapes_expressiveness_target_band() -> None:
    resolved = resolve_effective_profile(
        FEMININE_REFERENCE,
        {EXPRESSIVENESS_METRIC: BandOverride(low=2.5, high=5.0)},
    )

    target = resolved.target_bands[EXPRESSIVENESS_METRIC]
    assert target.low == 2.5
    assert target.high == 5.0
    assert FEMININE_REFERENCE.metric_targets[EXPRESSIVENESS_METRIC] is EXPRESSIVENESS_RANGES


def test_resolve_partial_override_keeps_base_edge() -> None:
    resolved = resolve_effective_profile(
        FEMININE_REFERENCE, {PITCH_METRIC: BandOverride(low=150.0)}
    )
    band = resolved.target_bands[PITCH_METRIC]
    assert band.low == 150.0
    assert band.high == FEMININE_REFERENCE.metric_targets[PITCH_METRIC].feminine.high


def test_resolve_targets_the_profiles_named_band() -> None:
    """For masculine_reference the target band is masculine, not feminine."""
    resolved = resolve_effective_profile(
        MASCULINE_REFERENCE, {PITCH_METRIC: BandOverride(low=80.0, high=140.0)}
    )
    assert resolved.target_bands[PITCH_METRIC].low == 80.0
    assert resolved.target_bands[PITCH_METRIC].high == 140.0
    # Feminine band untouched.
    assert (
        resolved.metric_targets[PITCH_METRIC].feminine
        == MASCULINE_REFERENCE.metric_targets[PITCH_METRIC].feminine
    )


def test_resolve_ignores_inverted_override() -> None:
    resolved = resolve_effective_profile(
        FEMININE_REFERENCE, {PITCH_METRIC: BandOverride(low=300.0, high=100.0)}
    )
    # Degenerate band is ignored — base band preserved.
    assert (
        resolved.target_bands[PITCH_METRIC]
        == FEMININE_REFERENCE.metric_targets[PITCH_METRIC].feminine
    )


def test_resolve_ignores_unknown_metric_override() -> None:
    resolved = resolve_effective_profile(
        FEMININE_REFERENCE, {"not_a_metric": BandOverride(low=1.0, high=2.0)}
    )
    assert dict(resolved.metric_targets) == dict(FEMININE_REFERENCE.metric_targets)


def test_resolve_high_only_override_keeps_base_low_edge() -> None:
    """The high-only branch must move high and keep the base low (mirror of low-only)."""
    resolved = resolve_effective_profile(
        FEMININE_REFERENCE, {RESONANCE_METRIC: BandOverride(high=1400.0)}
    )
    band = resolved.target_bands[RESONANCE_METRIC]
    assert band.high == 1400.0
    assert band.low == FEMININE_REFERENCE.metric_targets[RESONANCE_METRIC].feminine.low


def test_resolve_override_on_untargeted_profile_is_noop() -> None:
    """custom_tracking_only names no target band, so an override is a no-op
    (it must not silently reshape an arbitrary band)."""
    resolved = resolve_effective_profile(
        CUSTOM_TRACKING_ONLY, {RESONANCE_METRIC: BandOverride(low=1200.0, high=1400.0)}
    )
    assert (
        resolved.metric_targets[RESONANCE_METRIC]
        is CUSTOM_TRACKING_ONLY.metric_targets[RESONANCE_METRIC]
    )


@pytest.mark.parametrize("key", BUILTIN_PROFILES)
@pytest.mark.parametrize("coding", [True, False])
@pytest.mark.parametrize("custom", [True, False])
def test_presentation_policy_matrix(key, coding, custom):
    base = get_profile(key)
    profile = resolve_effective_profile(
        base,
        {PITCH_METRIC: BandOverride(150, 220)} if custom else {},
        show_classification=coding,
    )
    assert profile.metric_targets[PITCH_METRIC] is PITCH_RANGES
    band = profile.target_bands.get(PITCH_METRIC)
    assert profile.target_state(PITCH_METRIC, None) is None
    if band is None:
        assert profile.target_state(PITCH_METRIC, 152) is None
        assert PITCH_METRIC not in profile.target_directions
    else:
        for value, expected in [
            (band.low - 0.01, "below"),
            (band.low, "in"),
            (band.high, "in"),
            (band.high + 0.01, "above"),
        ]:
            assert profile.target_state(PITCH_METRIC, value) == expected
            assert profile.metric_targets[PITCH_METRIC].classify(value) == PITCH_RANGES.classify(
                value
            )
    assert bool(profile.classify_metrics) == (coding and key != "custom_tracking_only")
    assert profile.metric_targets[PITCH_METRIC].classify(152) == "masculine"
    if custom and band:
        assert profile.target_state(PITCH_METRIC, 152) == "in"
