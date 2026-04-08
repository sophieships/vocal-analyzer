"""Tests for gender perception range classification."""

import pytest

from vocal_analyzer.models.ranges import (
    FORMANT_DISPERSION_RANGES,
    PITCH_RANGES,
    Range,
)


def test_pitch_classification_masculine():
    assert PITCH_RANGES.classify(120.0) == "masculine"


def test_pitch_classification_androgynous():
    assert PITCH_RANGES.classify(160.0) == "androgynous"


def test_pitch_classification_feminine():
    assert PITCH_RANGES.classify(200.0) == "feminine"


def test_pitch_classification_boundary_masculine_androgynous():
    # 155 Hz is the start of androgynous
    assert PITCH_RANGES.classify(155.0) == "androgynous"
    assert PITCH_RANGES.classify(154.9) == "masculine"


def test_pitch_classification_boundary_androgynous_feminine():
    # 165 Hz is the start of feminine
    assert PITCH_RANGES.classify(165.0) == "feminine"
    assert PITCH_RANGES.classify(164.9) == "androgynous"


def test_pitch_classification_below_range():
    assert PITCH_RANGES.classify(50.0) == "masculine"


def test_pitch_classification_above_range():
    assert PITCH_RANGES.classify(300.0) == "feminine"


def test_position_at_boundaries():
    assert PITCH_RANGES.position(90.0) == 0.0  # bottom of masculine
    assert PITCH_RANGES.position(255.0) == 1.0  # top of feminine
    pos_mid = PITCH_RANGES.position(160.0)  # middle-ish
    assert 0.0 < pos_mid < 1.0


def test_position_clamped():
    assert PITCH_RANGES.position(0.0) == 0.0
    assert PITCH_RANGES.position(1000.0) == 1.0


def test_dispersion_position_uses_updated_low_floor():
    assert FORMANT_DISPERSION_RANGES.position(990.0) == 0.0
    assert FORMANT_DISPERSION_RANGES.position(950.0) == 0.0


def test_dispersion_classification_unchanged_by_display_floor_raise():
    """The 950 → 990 Hz display floor change must not move the class boundary."""
    # Anything below 1050 Hz still classifies masculine, including the new
    # display floor at 990 Hz and the legacy 950 Hz.
    assert FORMANT_DISPERSION_RANGES.classify(990.0) == "masculine"
    assert FORMANT_DISPERSION_RANGES.classify(989.9) == "masculine"
    assert FORMANT_DISPERSION_RANGES.classify(950.0) == "masculine"


def test_dispersion_classification_boundary_masculine_androgynous():
    # 1050 Hz is the start of androgynous
    assert FORMANT_DISPERSION_RANGES.classify(1050.0) == "androgynous"
    assert FORMANT_DISPERSION_RANGES.classify(1049.9) == "masculine"


def test_dispersion_classification_boundary_androgynous_feminine():
    # 1150 Hz is the start of feminine
    assert FORMANT_DISPERSION_RANGES.classify(1150.0) == "feminine"
    assert FORMANT_DISPERSION_RANGES.classify(1149.9) == "androgynous"


def test_range_contains():
    r = Range("test", 100, 200)
    assert r.contains(150)
    assert r.contains(100)  # inclusive low
    assert not r.contains(200)  # exclusive high
    assert not r.contains(99)


def test_classify_rejects_none_with_explicit_typeerror():
    """Per #53: classify() now raises a TypeError with a clear message
    when called with None, instead of letting the comparison operator
    surface a bare 'unsupported operand type' error. Callers must
    decide upstream what to render for missing data."""
    with pytest.raises(TypeError, match="requires a numeric value, not None"):
        PITCH_RANGES.classify(None)
    with pytest.raises(TypeError, match="requires a numeric value, not None"):
        FORMANT_DISPERSION_RANGES.classify(None)
