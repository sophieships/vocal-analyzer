from __future__ import annotations

from types import SimpleNamespace

import pytest

from vocal_analyzer.exercises.library import build_exercise_library
from vocal_analyzer.exercises.models import ExerciseDefinition, ExerciseFrameScore
from vocal_analyzer.exercises.scoring import (
    score_exercise_frame,
    summarize_exercise_scores,
    target_value_at,
)
from vocal_analyzer.exercises.targets import (
    DEFAULT_PITCH_ANCHOR_HZ,
    DEFAULT_RESONANCE_ANCHOR_HZ,
    ExerciseTargetProfile,
    derive_exercise_target_profile,
)


def _profile() -> ExerciseTargetProfile:
    return ExerciseTargetProfile(
        pitch_anchor_hz=180.0,
        pitch_low_hz=150.0,
        pitch_high_hz=220.0,
        resonance_anchor_hz=1120.0,
        history_count=4,
    )


def test_built_in_library_contains_six_adaptive_exercises() -> None:
    library = build_exercise_library(_profile())

    assert [exercise.kind for exercise in library] == [
        "constant_pitch",
        "pitch_glide",
        "pitch_stair",
        "chant",
        "intonation",
        "resonance_target",
    ]
    assert library[0].targets[0].value == 180.0
    assert library[1].targets[0].value == 150.0
    assert library[1].targets[-1].value == 220.0
    assert library[-1].metric == "formant_dispersion_hz"
    assert library[-1].targets[0].value == 1120.0


def test_exercise_definition_round_trips() -> None:
    exercise = build_exercise_library(_profile())[0]

    assert ExerciseDefinition.from_dict(exercise.to_dict()) == exercise


def test_score_exercise_frame_interpolates_targets_and_scores_adherence() -> None:
    exercise = build_exercise_library(_profile())[1]

    assert target_value_at(exercise, 4.0) == pytest.approx(185.0)
    score = score_exercise_frame(
        exercise,
        timestamp_s=4.0,
        voiced=True,
        f0_hz=186.0,
    )

    assert score.within_target is True
    assert score.score > 0.95
    assert "target_met" in score.reasons
    assert ExerciseFrameScore.from_dict(score.to_dict()) == score


def test_score_exercise_frame_reports_directional_pitch_misses() -> None:
    exercise = build_exercise_library(_profile())[0]

    below = score_exercise_frame(exercise, timestamp_s=0.0, voiced=True, f0_hz=150.0)
    above = score_exercise_frame(exercise, timestamp_s=0.0, voiced=True, f0_hz=220.0)

    assert below.within_target is False
    assert below.score == pytest.approx(0.0)
    assert "below_target" in below.reasons
    assert above.within_target is False
    assert "above_target" in above.reasons


def test_pitch_exercise_unvoiced_frames_are_unscored() -> None:
    exercise = build_exercise_library(_profile())[0]

    score = score_exercise_frame(
        exercise,
        timestamp_s=0.0,
        voiced=False,
        f0_hz=None,
    )

    assert score.observed_value is None
    assert score.score == 0.0
    assert "unvoiced" in score.reasons


def test_pitch_exercise_missing_metric_is_unscored_even_when_voiced() -> None:
    exercise = build_exercise_library(_profile())[0]

    score = score_exercise_frame(
        exercise,
        timestamp_s=0.0,
        voiced=True,
        f0_hz=None,
    )

    assert score.observed_value is None
    assert score.score == 0.0
    assert "missing_metric" in score.reasons


def test_resonance_exercise_scores_formant_dispersion() -> None:
    exercise = build_exercise_library(_profile())[-1]

    score = score_exercise_frame(
        exercise,
        timestamp_s=2.0,
        voiced=False,
        formant_dispersion_hz=1130.0,
    )

    assert score.metric == "formant_dispersion_hz"
    assert score.observed_value == 1130.0
    assert score.within_target is True
    assert "experimental_resonance" in score.reasons
    assert "target_met" in score.reasons


def test_resonance_exercise_missing_metric_is_unscored() -> None:
    exercise = build_exercise_library(_profile())[-1]

    score = score_exercise_frame(
        exercise,
        timestamp_s=2.0,
        voiced=True,
        formant_dispersion_hz=None,
    )

    assert score.observed_value is None
    assert score.score == 0.0
    assert "missing_metric" in score.reasons
    assert "experimental_resonance" in score.reasons


def test_exercise_score_from_dict_rejects_non_boolean_within_target() -> None:
    score = score_exercise_frame(
        build_exercise_library(_profile())[0],
        timestamp_s=0.0,
        voiced=True,
        f0_hz=180.0,
    ).to_dict()
    score["within_target"] = 1

    with pytest.raises(ValueError, match="within_target"):
        ExerciseFrameScore.from_dict(score)


def test_exercise_score_from_dict_rejects_out_of_range_score() -> None:
    score = score_exercise_frame(
        build_exercise_library(_profile())[0],
        timestamp_s=0.0,
        voiced=True,
        f0_hz=180.0,
    ).to_dict()
    score["score"] = 1.2

    with pytest.raises(ValueError, match="score"):
        ExerciseFrameScore.from_dict(score)


def test_summarize_exercise_scores_reports_adherence() -> None:
    exercise = build_exercise_library(_profile())[0]
    scores = [
        score_exercise_frame(exercise, timestamp_s=0.0, voiced=True, f0_hz=181.0),
        score_exercise_frame(exercise, timestamp_s=0.02, voiced=True, f0_hz=220.0),
        score_exercise_frame(exercise, timestamp_s=0.04, voiced=False, f0_hz=None),
    ]

    summary = summarize_exercise_scores(exercise.id, scores)

    assert summary.frame_count == 3
    assert summary.scored_frame_count == 2
    assert summary.adherence == 0.5
    assert summary.mean_abs_error == pytest.approx(20.5)
    assert type(summary).from_dict(summary.to_dict()) == summary


def test_exercise_summary_rejects_bool_frame_counts() -> None:
    exercise = build_exercise_library(_profile())[0]
    summary = summarize_exercise_scores(exercise.id, [])
    payload = summary.to_dict()
    payload["frame_count"] = False

    with pytest.raises(ValueError, match="frame_count"):
        type(summary).from_dict(payload)


def test_target_profile_uses_defaults_without_history() -> None:
    profile = derive_exercise_target_profile([])

    assert profile.pitch_anchor_hz == DEFAULT_PITCH_ANCHOR_HZ
    assert profile.pitch_low_hz == DEFAULT_PITCH_ANCHOR_HZ - 20.0
    assert profile.pitch_high_hz == DEFAULT_PITCH_ANCHOR_HZ + 20.0
    assert profile.resonance_anchor_hz == DEFAULT_RESONANCE_ANCHOR_HZ
    assert profile.history_count == 0


def test_target_profile_derives_user_anchors_from_history() -> None:
    results = [
        SimpleNamespace(
            pitch=SimpleNamespace(median=190.0, min=160.0, max=225.0),
            formants=SimpleNamespace(
                whole_recording=SimpleNamespace(formant_dispersion_hz=1080.0),
            ),
        ),
        SimpleNamespace(
            pitch=SimpleNamespace(median=210.0, min=170.0, max=240.0),
            formants=SimpleNamespace(
                whole_recording=SimpleNamespace(formant_dispersion_hz=1120.0),
            ),
        ),
    ]

    profile = derive_exercise_target_profile(results)

    assert profile.pitch_anchor_hz == 200.0
    assert profile.pitch_low_hz == 165.0
    assert profile.pitch_high_hz == 232.5
    assert profile.resonance_anchor_hz == 1100.0
    assert profile.history_count == 2


def test_target_profile_widens_single_sample_history_after_clamping() -> None:
    results = [
        SimpleNamespace(
            pitch=SimpleNamespace(median=700.0, min=700.0, max=700.0),
            formants=SimpleNamespace(whole_recording=None),
        )
    ]

    profile = derive_exercise_target_profile(results)

    assert profile.pitch_anchor_hz == 700.0
    assert profile.pitch_low_hz == 676.0
    assert profile.pitch_high_hz == 700.0
    assert profile.pitch_high_hz - profile.pitch_low_hz >= 24.0
