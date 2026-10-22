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
    adherence (the pitch voicing gate does not drop resonance scores)."""
    case = flow["resonance_exercise_scores_against_its_dispersion_range"]
    assert case["headline"] == "0:10 practiced · 80% live resonance in the target band"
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
        "200 Hzmedian pitch",
        "1100 Hzformant disp.",
        "0:02voiced time",
    ]


@pytest.mark.parametrize(
    "case_name",
    ["phrase_contour_then_resonance_target", "warmup_then_resonance_target"],
)
def test_an_unscored_exercise_after_a_scored_take_shows_no_adherence(flow, case_name) -> None:
    """A scored take (a phrase contour, or the warmup, whose strip is hidden)
    lands three of its four gated frames on the contour and recaps 75%
    adherence. After it is discarded, a saved take of Resonance Target, which
    the library serves unscored, has no adherence cell and saves no adherence:
    the earlier take's tally does not carry over."""
    case = flow[case_name]
    assert "75%exercise adherence" in case["contourStats"]
    assert case["resonanceStats"] == [
        "200 Hzmedian pitch",
        "1100 Hzformant disp.",
        "0:02voiced time",
    ]
    assert case["savedExercise"] == "resonance-target"
    assert case["savedAdherence"] is None
