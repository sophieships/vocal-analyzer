"""The Resonance sheet's sentence, which opens beside a value in Hz or in centimeters."""

from vocal_analyzer.summaries.tooltips import TOOLTIPS


def test_the_brighter_direction_is_named_in_both_units() -> None:
    # The two units run opposite ways: a higher dispersion is a shorter tract.
    tooltip = TOOLTIPS["formant_dispersion"]
    assert "More hertz, or fewer centimeters, is brighter." in tooltip
    assert "Higher is brighter" not in tooltip
