"""The Intonation arc ends the way the selected goal's pitch moves."""

from __future__ import annotations

import pytest

from tests.helpers.exercises import exercises_by_id
from vocal_analyzer.models.profiles import (
    ANDROGYNOUS_REFERENCE,
    CUSTOM_TRACKING_ONLY,
    FEMININE_REFERENCE,
    MASCULINE_REFERENCE,
    VoiceGoalProfile,
)

RISING_CUE = "Rise toward the end, as when you ask 'right?'."
FALLING_CUE = "Fall toward the end, as when you agree and say 'right'."


def _targets(goal: VoiceGoalProfile, exercise_id: str = "intonation-arc") -> list[float]:
    exercise = exercises_by_id(120.0, 200.0, 300.0, goal)[exercise_id]
    return [point.value for point in exercise.targets]


@pytest.mark.parametrize("goal", [MASCULINE_REFERENCE, ANDROGYNOUS_REFERENCE])
def test_a_goal_of_lower_pitch_ends_low_after_a_smaller_rise(goal: VoiceGoalProfile) -> None:
    # A 200 Hz median sits above both goals' bands, so both lower it.
    arc = exercises_by_id(120.0, 200.0, 300.0, goal)["intonation-arc"]

    assert _targets(goal) == [200.0, 230.0, 200.0, 120.0]
    assert arc.cue == FALLING_CUE
    assert arc.summary == "Follow a small rise and a longer fall, as in a statement."


@pytest.mark.parametrize("goal", [FEMININE_REFERENCE, CUSTOM_TRACKING_ONLY])
def test_other_goals_keep_the_rising_arc(goal: VoiceGoalProfile) -> None:
    assert _targets(goal) == [200.0, 260.0, 200.0, 300.0]
    assert exercises_by_id(120.0, 200.0, 300.0, goal)["intonation-arc"].cue == RISING_CUE


def test_an_androgynous_goal_rises_from_below_its_band() -> None:
    arc = exercises_by_id(90.0, 120.0, 170.0, ANDROGYNOUS_REFERENCE)["intonation-arc"]

    assert arc.targets[-1].value == 170.0
    assert arc.cue == RISING_CUE


@pytest.mark.parametrize(
    ("low", "anchor", "high", "policy"),
    # 206 to 160 Hz spans 437 cents, wider than the two 155-cent windows; 186 to 160 Hz
    # spans 261 cents, which one held note could satisfy.
    [(160.0, 200.0, 220.0, "scored"), (160.0, 180.0, 200.0, "unscored-narrow-span")],
)
def test_the_falling_arc_is_scored_only_when_one_held_note_cannot_fit_it(
    low: float, anchor: float, high: float, policy: str
) -> None:
    arc = exercises_by_id(low, anchor, high, MASCULINE_REFERENCE)["intonation-arc"]

    assert arc.separation_policy == policy


def test_the_phrase_band_does_not_depend_on_the_goal() -> None:
    assert _targets(MASCULINE_REFERENCE, "phrase-read") == _targets(
        FEMININE_REFERENCE, "phrase-read"
    )
