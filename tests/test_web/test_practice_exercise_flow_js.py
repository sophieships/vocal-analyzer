"""Exercise-scoring behaviour of the Practice take lifecycle, driven through jsdom.

The cases live in ``tests/web_golden/practice_flow_exercise_cases.mjs`` and run
inside ``practice_flow.mjs`` with the rest of the Practice flow; the ``flow``
fixture in conftest.py runs them. Each recap is read back as the stat cells the
user sees.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.xdist_group(name="practice_flow")


def test_a_resonance_exercise_scores_against_its_dispersion_range(flow) -> None:
    """A formant-dispersion exercise scores the dispersion samples against the
    exercise's own band (1100 Hz ± 90: four of five inside), labels the
    recap as live resonance, and counts every resonance frame toward
    adherence (the pitch voicing gate does not drop resonance scores). The
    headline's share is one of the numbers: it shows only once the rating is
    done, and the next take's recap hides it again."""
    case = flow["resonance_exercise_scores_against_its_dispersion_range"]
    assert case["headlineBeforeRating"] == "0:10 practiced"
    assert case["headline"] == "0:10 practiced · 80% live resonance in the target band"
    assert case["nextHeadline"] == "0:10 practiced"
    assert "80%live resonance in the target band" in case["stats"]
    assert "80%exercise adherence" in case["stats"]
    assert not any(stat.endswith("pitch in the target band") for stat in case["stats"])


def test_an_unscored_exercise_after_a_narrow_stair_shows_no_adherence_reason(flow) -> None:
    """A narrow Pitch Stair take reads "steps too close to score" in its
    adherence cell. After it is discarded, a take of Resonance Target, which
    the library serves unscored, has no adherence cell at all: the reason does
    not carry over from the previous take."""
    case = flow["narrow_stair_then_resonance_target"]
    assert "steps too close to scoreexercise adherence" in case["stairStats"]
    assert case["resonanceStats"] == [
        "Median pitch 200 Hz inside your band",
        "Median live resonance 1100 Hz Live resonance is a rougher estimate, so it has no band.",
        "0:02voiced time",
    ]


@pytest.mark.parametrize(
    "case_name",
    ["scored_stair_then_resonance_target", "warmup_then_resonance_target"],
)
def test_an_unscored_exercise_after_a_scored_take_shows_no_adherence(flow, case_name) -> None:
    """A scored take (a wide Pitch Stair, or the warmup, whose strip is hidden)
    lands three of its four gated frames on the contour and recaps 75%
    adherence. After it is discarded, a saved take of Resonance Target, which
    the library serves unscored, has no adherence cell and saves no adherence:
    the earlier take's tally does not carry over."""
    case = flow[case_name]
    assert "75%exercise adherence" in case["contourStats"]
    assert case["resonanceStats"] == [
        "Median pitch 200 Hz inside your band",
        "Median live resonance 1100 Hz Live resonance is a rougher estimate, so it has no band.",
        "0:02voiced time",
    ]
    assert case["savedExercise"] == "resonance-target"
    assert case["savedAdherence"] is None


def test_a_phrase_take_recaps_the_band_and_saves_no_adherence(flow) -> None:
    """Phrase frames carry the band reason and no verdict. Once the numbers
    show (here by Skip rating), the recap reports pitch in the exercise's band,
    180 - 18 to 200 + 18 Hz: 164 Hz is inside it on every voiced frame, so
    100%. The fixture's profile band, 165-255 Hz, would read 0%, and so would a
    count of the frames' within_target verdicts, which are all false. There is
    no exercise-adherence cell, neither a percentage nor the reason text, and
    Save stores no adherence."""
    case = flow["phrase_scored_on_the_band"]
    assert case["headline"] == "0:10 practiced · 100% pitch in the target band"
    assert "100%pitch in the target band" in case["stats"]
    assert not any("exercise adherence" in stat for stat in case["stats"])
    assert not any("scored on the target band" in stat for stat in case["stats"])
    assert case["savedExercise"] == "phrase-read"
    assert case["savedAdherence"] is None


def test_a_phrase_take_draws_the_band_under_the_live_trace(flow) -> None:
    """During a Phrase take the strip fills the band from the lowest target
    minus the tolerance to the highest plus it (180 - 18 = 162 to 200 + 18 =
    218 Hz) in place of the target line, and shows no on-contour percentage.
    On the 80-280 Hz strip range, 64 units tall: 218 Hz sits at
    64 - 64 * 138 / 200 = 19.8 and 162 Hz at 64 - 64 * 82 / 200 = 37.8.
    The live trace still draws 164 Hz (y 64 - 64 * 84 / 200 = 37.1) at 1, 2 and 3 s of the 9 s
    loop; the voicing-onset gate drops the frame at 0 s."""
    strip = flow["phrase_scored_on_the_band"]["strip"]
    assert strip["shown"] is True
    assert strip["label"] == "Phrase — read a line target band"
    assert strip["target"] == "M 0 19.8 L 560 19.8 L 560 37.8 L 0 37.8 Z"
    assert strip["targetFill"] != "none"
    # No edge stroke: it would draw the band wider than the scored band.
    assert strip["targetStrokeOpacity"] == "0"
    assert strip["targetUnderTrace"] is True
    assert strip["trace"] == "M 62.2 37.1 L 124.4 37.1 L 186.7 37.1"
    assert strip["readout"] == ""
