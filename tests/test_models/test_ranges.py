"""Tests for gender perception range classification."""

import pytest

from vocal_analyzer.models.ranges import (
    FORMANT_DISPERSION_RANGES,
    PITCH_RANGES,
    Range,
)


def test_pitch_classification_boundary_masculine_androgynous():
    # 145 Hz is the start of androgynous
    assert PITCH_RANGES.classify(145.0) == "androgynous"
    assert PITCH_RANGES.classify(144.9) == "masculine"


def test_pitch_classification_boundary_androgynous_feminine():
    # 175 Hz is the start of feminine
    assert PITCH_RANGES.classify(175.0) == "feminine"
    assert PITCH_RANGES.classify(174.9) == "androgynous"


def test_pitch_overlap_reads_androgynous():
    # The androgynous range overlaps the masculine and feminine production
    # ranges; a value inside it reads androgynous, not the outer band.
    assert PITCH_RANGES.classify(150.0) == "androgynous"
    assert PITCH_RANGES.classify(170.0) == "androgynous"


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


def test_dispersion_classification_below_floor_is_masculine():
    """Anything below 1100 Hz classifies masculine after the #75 recenter."""
    assert FORMANT_DISPERSION_RANGES.classify(990.0) == "masculine"
    assert FORMANT_DISPERSION_RANGES.classify(950.0) == "masculine"
    assert FORMANT_DISPERSION_RANGES.classify(1050.0) == "masculine"


def test_dispersion_classification_boundary_masculine_androgynous():
    """Per #75 the masculine→androgynous boundary moved from 1050 to 1100 Hz."""
    assert FORMANT_DISPERSION_RANGES.classify(1100.0) == "androgynous"
    assert FORMANT_DISPERSION_RANGES.classify(1099.9) == "masculine"


def test_dispersion_classification_boundary_androgynous_feminine():
    """Per #75 the androgynous→feminine boundary moved from 1150 to 1175 Hz."""
    assert FORMANT_DISPERSION_RANGES.classify(1175.0) == "feminine"
    assert FORMANT_DISPERSION_RANGES.classify(1174.9) == "androgynous"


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
