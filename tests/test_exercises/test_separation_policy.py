"""F20: moving pitch contours whose targets a flat voice can satisfy stay unscored."""

from __future__ import annotations

import pytest

from vocal_analyzer.exercises.library import build_exercise_library, build_session_plan
from vocal_analyzer.exercises.models import (
    ExerciseDefinition,
    ExerciseFrameScore,
    ExerciseTargetPoint,
)
from vocal_analyzer.exercises.scoring import score_exercise_frame, target_value_at
from vocal_analyzer.exercises.targets import ExerciseTargetProfile, derive_exercise_target_profile
from vocal_analyzer.models.profiles import FEMININE_REFERENCE
from vocal_analyzer.web.dto.exercises import ExerciseLibraryView

MOVING = ("pitch-stair", "pitch-glide", "intonation-arc")


def _library(low: float, anchor: float, high: float) -> dict[str, ExerciseDefinition]:
    profile = ExerciseTargetProfile(
        pitch_anchor_hz=anchor,
        pitch_low_hz=low,
        pitch_high_hz=high,
        resonance_anchor_hz=1100.0,
        history_count=4,
    )
    return {item.id: item for item in build_exercise_library(profile, FEMININE_REFERENCE)}


def _flat_take(exercise: ExerciseDefinition, hz: float) -> list[ExerciseFrameScore]:
    """Score a constant voice every 20 ms across one pass of the contour."""
    return [
        score_exercise_frame(exercise, timestamp_s=index * 0.02, voiced=True, f0_hz=hz)
        for index in range(round(exercise.duration_s / 0.02))
    ]


@pytest.mark.parametrize(("low", "anchor", "high"), [(168.0, 180.0, 192.0), (208.0, 220.0, 232.0)])
@pytest.mark.parametrize("exercise_id", MOVING)
def test_flat_voice_on_a_narrow_moving_contour_is_unscored_with_the_reason(
    low: float, anchor: float, high: float, exercise_id: str
) -> None:
    exercise = _library(low, anchor, high)[exercise_id]

    take = _flat_take(exercise, anchor)

    assert exercise.separation_policy == "unscored-narrow-span"
    assert {score.reason for score in take} == {"steps too close to score"}
    # No frame carries a verdict, so there is no adherence percentage to report.
    assert [score for score in take if score.error is not None] == []
    assert {score.within_target for score in take} == {False}
    # The voice still draws on the contour strip.
    assert {score.observed_value for score in take} == {anchor}


@pytest.mark.parametrize(("low", "anchor", "high"), [(168.0, 180.0, 192.0), (208.0, 220.0, 232.0)])
def test_constant_pitch_stays_scored_for_a_flat_voice(
    low: float, anchor: float, high: float
) -> None:
    exercise = _library(low, anchor, high)["constant-pitch"]

    take = _flat_take(exercise, anchor)

    assert exercise.separation_policy is None
    assert {score.within_target for score in take} == {True}
    assert {score.reason for score in take} == {None}


def _phrase_on_default_profile() -> ExerciseDefinition:
    """Phrase on the no-history profile: 160/180/200 Hz, so targets 180, 192, 180, 200."""
    profile = derive_exercise_target_profile([])
    library = build_exercise_library(profile, FEMININE_REFERENCE)
    return {item.id: item for item in library}["phrase-read"]


def test_phrase_scores_no_frame_of_a_flat_voice_on_the_default_profile() -> None:
    phrase = _phrase_on_default_profile()

    take = _flat_take(phrase, 190.0)

    assert len(take) == 450
    assert [score for score in take if score.error is not None] == []
    assert {score.within_target for score in take} == {False}
    assert {score.reason for score in take} == {"scored on the target band"}
    assert {score.observed_value for score in take} == {190.0}


def test_phrase_scores_no_frame_of_a_voice_tracking_the_arc() -> None:
    phrase = _phrase_on_default_profile()
    # 180 -> 192 over 0-3 s, back to 180 at 6 s, up to 200 at 9 s.
    arc = [(0.0, 180.0), (1.5, 186.0), (3.0, 192.0), (4.5, 186.0), (6.0, 180.0), (7.5, 190.0)]

    take = [
        score_exercise_frame(phrase, timestamp_s=t, voiced=True, f0_hz=hz) for t, hz in arc
    ]

    assert [score for score in take if score.error is not None] == []
    assert {score.within_target for score in take} == {False}
    assert {score.reason for score in take} == {"scored on the target band"}


@pytest.mark.parametrize(("low", "anchor", "high"), [(168.0, 180.0, 192.0), (120.0, 180.0, 270.0)])
def test_phrase_is_scored_on_the_band_on_every_profile(
    low: float, anchor: float, high: float
) -> None:
    phrase = _library(low, anchor, high)["phrase-read"]

    take = _flat_take(phrase, anchor)

    assert phrase.separation_policy == "band-only"
    assert {score.reason for score in take} == {"scored on the target band"}
    assert [score for score in take if score.error is not None] == []


@pytest.mark.parametrize("exercise_id", MOVING)
def test_a_wide_profile_keeps_moving_contours_scored(exercise_id: str) -> None:
    assert _library(120.0, 180.0, 270.0)[exercise_id].separation_policy == "scored"


@pytest.mark.parametrize(
    ("timestamp_s", "target_hz"),
    [(0.0, 120.0), (1.25, 150.0), (2.5, 180.0), (3.75, 225.0), (5.0, 270.0), (7.5, 180.0)],
)
def test_wide_stair_scores_each_plateau_and_transition(
    timestamp_s: float, target_hz: float
) -> None:
    stair = _library(120.0, 180.0, 270.0)["pitch-stair"]

    on_target = score_exercise_frame(stair, timestamp_s=timestamp_s, voiced=True, f0_hz=target_hz)

    assert target_value_at(stair, timestamp_s) == pytest.approx(target_hz)
    assert on_target.within_target is True
    assert on_target.reason is None


@pytest.mark.parametrize(
    ("timestamp_s", "error_cents", "reason"),
    # Holding 180 Hz: a fifth (1200 * log2(1.5) = 701.955 cents) over 120 Hz and under 270 Hz.
    [(0.0, 701.955, "above_target"), (5.0, -701.955, "below_target")],
)
def test_holding_the_anchor_fails_the_low_and_high_plateaus(
    timestamp_s: float, error_cents: float, reason: str
) -> None:
    stair = _library(120.0, 180.0, 270.0)["pitch-stair"]

    score = score_exercise_frame(stair, timestamp_s=timestamp_s, voiced=True, f0_hz=180.0)

    assert score.within_target is False
    assert score.error == pytest.approx(error_cents, abs=0.001)
    assert reason in score.reasons


@pytest.mark.parametrize(
    ("exercise_id", "timestamp_s", "target_hz"),
    [
        # Glide, feminine goal: 120 Hz at 0 s rising to 270 Hz at 8 s; 120 + 150 * 7.92 / 8.
        ("pitch-glide", 0.0, 120.0),
        ("pitch-glide", 7.92, 268.5),
        # Arc: 180 at 0 s, 180 + 0.6 * 90 = 234 at 3 s, 180 at 6 s, 270 at 9 s;
        # 180 + 90 * 2.97 / 3 at 8.97 s.
        ("intonation-arc", 0.0, 180.0),
        ("intonation-arc", 3.0, 234.0),
        ("intonation-arc", 8.97, 269.1),
    ],
)
def test_wide_glide_and_arc_score_their_endpoints(
    exercise_id: str, timestamp_s: float, target_hz: float
) -> None:
    exercise = _library(120.0, 180.0, 270.0)[exercise_id]

    on_target = score_exercise_frame(
        exercise, timestamp_s=timestamp_s, voiced=True, f0_hz=target_hz
    )
    flat = score_exercise_frame(exercise, timestamp_s=timestamp_s, voiced=True, f0_hz=180.0)

    assert target_value_at(exercise, timestamp_s) == pytest.approx(target_hz)
    assert on_target.within_target is True
    assert flat.within_target is (target_hz == 180.0)


def _stair(low: float, high: float, tolerance: float, unit: str) -> ExerciseDefinition:
    return ExerciseDefinition(
        id="stair",
        title="Stair",
        kind="pitch_stair",
        metric="pitch_hz",
        duration_s=10.0,
        tolerance=tolerance,
        tolerance_unit=unit,  # type: ignore[arg-type]
        targets=(ExerciseTargetPoint(0.0, low), ExerciseTargetPoint(5.0, high)),
    )


@pytest.mark.parametrize(
    ("low", "high", "tolerance", "unit", "policy"),
    [
        # Hz: 192 - 16 = 176 <= 160 + 16 = 176, the windows touch.
        (160.0, 192.0, 16.0, "hz", "unscored-narrow-span"),
        # Hz: 176.1 > 175.9.
        (160.0, 192.0, 15.9, "hz", "scored"),
        # Cents, 2^(155/1200) = 1.09366: 192 / 1.09366 = 175.56 <= 168 * 1.09366 = 183.74.
        (168.0, 192.0, 155.0, "cents", "unscored-narrow-span"),
        # Cents: 270 / 1.09366 = 246.88 > 120 * 1.09366 = 131.24.
        (120.0, 270.0, 155.0, "cents", "scored"),
        # An octave is 1200 cents: windows of 601 cents overlap, 599 do not.
        (100.0, 200.0, 601.0, "cents", "unscored-narrow-span"),
        (100.0, 200.0, 599.0, "cents", "scored"),
    ],
)
def test_rule_compares_the_extreme_target_windows(
    low: float, high: float, tolerance: float, unit: str, policy: str
) -> None:
    assert _stair(low, high, tolerance, unit).separation_policy == policy


def test_cents_narrow_stair_leaves_a_flat_voice_unscored() -> None:
    stair = _stair(168.0, 192.0, 155.0, "cents")

    score = score_exercise_frame(stair, timestamp_s=2.5, voiced=True, f0_hz=180.0)

    assert score.error is None
    assert score.error_unit == "cents"
    assert score.reason == "steps too close to score"


def test_unvoiced_frame_keeps_its_own_reason_on_a_narrow_contour() -> None:
    stair = _library(168.0, 180.0, 192.0)["pitch-stair"]

    score = score_exercise_frame(stair, timestamp_s=0.0, voiced=False, f0_hz=None)

    assert "unvoiced" in score.reasons
    assert score.reason is None


def test_exercise_library_serves_each_policy_name() -> None:
    profile = ExerciseTargetProfile(
        pitch_anchor_hz=180.0,
        pitch_low_hz=168.0,
        pitch_high_hz=192.0,
        resonance_anchor_hz=1100.0,
        history_count=4,
    )
    exercises = build_exercise_library(profile, FEMININE_REFERENCE)
    view = ExerciseLibraryView.from_domain(
        profile=profile,
        exercises=exercises,
        session_plan=build_session_plan(profile, exercises, FEMININE_REFERENCE),
    )

    served = {
        item["id"]: item["separation_policy"] for item in view.model_dump(mode="json")["items"]
    }

    assert served == {
        "sovte-warmup": None,
        "constant-pitch": None,
        "pitch-glide": "unscored-narrow-span",
        "pitch-stair": "unscored-narrow-span",
        "chant": None,
        "intonation-arc": "unscored-narrow-span",
        "resonance-target": None,
        "phrase-read": "band-only",
        "carryover-prompt": None,
    }
