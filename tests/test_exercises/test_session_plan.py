"""Today's session and the resonance cues read no saved resonance (D4).

The saved whole-recording formant dispersion feeds neither the drill choice nor the cues of a
centered goal, and Resonance target prescribes no value derived from it.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from vocal_analyzer.exercises.library import exercise_library
from vocal_analyzer.models.profiles import (
    ANDROGYNOUS_REFERENCE,
    FEMININE_REFERENCE,
    MASCULINE_REFERENCE,
    VoiceGoalProfile,
    builtin_goal_profiles,
)


def _saved(pitch_hz: float, dispersion_hz: float) -> SimpleNamespace:
    """A saved analysis with a pitch median and a whole-recording formant dispersion (D4)."""
    return SimpleNamespace(
        pitch=SimpleNamespace(median=pitch_hz, min=pitch_hz - 20.0, max=pitch_hz + 20.0),
        formants=SimpleNamespace(
            whole_recording=SimpleNamespace(formant_dispersion_hz=dispersion_hz)
        ),
    )


def _library(
    results: list[SimpleNamespace], goal: VoiceGoalProfile, *, anchor: float | None = None
) -> dict[str, Any]:
    payload = exercise_library(results, goal, pitch_anchor_hz=anchor)  # type: ignore[arg-type]
    items = {item["id"]: item for item in payload["items"]}
    return {"plan": payload["session_plan"], "items": items}


_NEUTRAL_RESONANCE_CUE = "Try a brighter vowel, then a darker one, and listen to the difference."


def test_a_saved_resonance_far_outside_the_band_still_features_the_pitch_glide() -> None:
    # Pitch 200 Hz sits inside the feminine band (165-255 Hz); a saved D4 of 800 Hz sits
    # far below its resonance band (1175-1300 Hz).
    library = _library([_saved(200.0, 800.0)], FEMININE_REFERENCE)
    plan = library["plan"]

    assert [stage["exercise_id"] for stage in plan["stages"]] == [
        "sovte-warmup",
        "pitch-glide",
        "carryover-prompt",
    ]
    assert plan["title"] == "Higher pitch"
    assert plan["rationale"] == (
        "Practice raising pitch smoothly. The pitch for the opening hum comes from your "
        "recent recordings."
    )


def test_saved_anchor_sets_the_opening_hum_even_with_recent_recordings() -> None:
    library = _library([_saved(190.0, 1000.0)], ANDROGYNOUS_REFERENCE, anchor=160.0)
    assert library["items"]["sovte-warmup"]["targets"][0]["value"] == 160.0
    assert library["plan"]["rationale"] == (
        "Practice a smooth pitch glide. The opening hum uses your saved practice anchor."
    )


def test_history_without_usable_pitch_keeps_the_default_anchor() -> None:
    plan = _library([_saved(0.0, 1000.0)], MASCULINE_REFERENCE)["plan"]
    assert plan["rationale"] == (
        "Practice lowering pitch smoothly. The opening hum uses the default anchor."
    )


def test_a_centered_goal_with_a_below_band_saved_resonance_gets_the_neutral_cues() -> None:
    # Pitch 160 Hz sits inside the androgynous band (145-175 Hz); a saved D4 of 1000 Hz sits
    # below its resonance band (1100-1175 Hz), which used to ask for a brighter sound.
    library = _library([_saved(160.0, 1000.0)], ANDROGYNOUS_REFERENCE)
    items = library["items"]

    assert items["resonance-target"]["cue"] == _NEUTRAL_RESONANCE_CUE
    assert library["plan"]["plan_id"] == "guided-balanced"


@pytest.mark.parametrize(
    "goal,dispersion_hz,resonance_cue",
    [
        # A saved D4 above the feminine band does not turn its "up" into "lower".
        (
            FEMININE_REFERENCE,
            1400.0,
            "Keep the sound bright and forward, as if the tone lands behind your top teeth.",
        ),
        # A saved D4 below the masculine band does not turn its "down" into "raise".
        (
            MASCULINE_REFERENCE,
            900.0,
            "Let the sound open and settle back, as if it fills the space behind your tongue.",
        ),
    ],
    ids=["up-raises", "down-lowers"],
)
def test_a_fixed_direction_goal_keeps_its_resonance_cues(
    goal: VoiceGoalProfile, dispersion_hz: float, resonance_cue: str
) -> None:
    items = _library([_saved(150.0, dispersion_hz)], goal)["items"]

    assert items["resonance-target"]["cue"] == resonance_cue


def test_resonance_target_stays_in_the_library_without_targets_for_every_goal() -> None:
    for goal in builtin_goal_profiles().values():
        item = _library([_saved(150.0, 800.0)], goal)["items"]["resonance-target"]

        assert item["metric"] == "formant_dispersion_hz"
        assert item["scoring_enabled"] is False
        assert item["targets"] == []
