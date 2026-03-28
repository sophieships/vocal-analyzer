"""Tests for gender perception range classification."""

from vocal_analyzer.models.ranges import (
    F2_RANGES,
    HNR_RANGES,
    PITCH_RANGES,
    PITCH_VARIABILITY_RANGES,
    MetricRanges,
    Range,
)


def test_pitch_classification_masculine():
    assert PITCH_RANGES.classify(120.0) == "masculine"


def test_pitch_classification_androgynous():
    assert PITCH_RANGES.classify(170.0) == "androgynous"


def test_pitch_classification_feminine():
    assert PITCH_RANGES.classify(200.0) == "feminine"


def test_pitch_classification_boundary_masculine_androgynous():
    # 155 Hz is the start of androgynous
    assert PITCH_RANGES.classify(155.0) == "androgynous"
    assert PITCH_RANGES.classify(154.9) == "masculine"


def test_pitch_classification_boundary_androgynous_feminine():
    # 185 Hz is the start of feminine
    assert PITCH_RANGES.classify(185.0) == "feminine"
    assert PITCH_RANGES.classify(184.9) == "androgynous"


def test_pitch_classification_below_range():
    assert PITCH_RANGES.classify(50.0) == "masculine"


def test_pitch_classification_above_range():
    assert PITCH_RANGES.classify(300.0) == "feminine"


def test_position_at_boundaries():
    assert PITCH_RANGES.position(85.0) == 0.0  # bottom of masculine
    assert PITCH_RANGES.position(255.0) == 1.0  # top of feminine
    pos_mid = PITCH_RANGES.position(170.0)  # middle-ish
    assert 0.0 < pos_mid < 1.0


def test_position_clamped():
    assert PITCH_RANGES.position(0.0) == 0.0
    assert PITCH_RANGES.position(1000.0) == 1.0


def test_range_contains():
    r = Range("test", 100, 200)
    assert r.contains(150)
    assert r.contains(100)  # inclusive low
    assert not r.contains(200)  # exclusive high
    assert not r.contains(99)


def test_hnr_classification():
    assert HNR_RANGES.classify(15.0) == "masculine"
    assert HNR_RANGES.classify(23.0) == "androgynous"
    assert HNR_RANGES.classify(30.0) == "feminine"
