"""Help sentences whose claims stay inside what their sources show."""

from vocal_analyzer.summaries.tooltips import TOOLTIPS


def test_the_brighter_direction_is_named_in_both_units() -> None:
    # The two units run opposite ways: a higher dispersion is a shorter tract.
    tooltip = TOOLTIPS["formant_dispersion"]
    assert "More hertz, or fewer centimeters, usually sounds brighter" in tooltip
    assert "Higher is brighter" not in tooltip


def test_tract_length_makes_the_same_hedged_claim() -> None:
    assert "Shorter usually sounds brighter." in TOOLTIPS["vtl_cm"]


def test_the_shared_expressiveness_band_makes_no_claim_about_gender() -> None:
    # Studies disagree on whether pitch movement affects perceived gender, so the sheet
    # describes the band and not the voice.
    tooltip = TOOLTIPS["pitch_expressiveness"]
    assert "not a gender range" in tooltip
    assert "no masculine or feminine range" not in tooltip


def test_the_first_harmonic_measure_depends_on_the_vowel_at_any_pitch() -> None:
    tooltip = TOOLTIPS["voice_quality_high_f0"]
    assert "It changes with the vowels you say" in tooltip
    assert "Above a median pitch of 175 Hz it is less certain" in tooltip
