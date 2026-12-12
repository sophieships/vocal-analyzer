from __future__ import annotations

from types import SimpleNamespace

import pytest

from vocal_analyzer.exercises.library import (
    build_exercise_library,
    build_session_plan,
    present_exercise_library,
)
from vocal_analyzer.exercises.models import (
    ExerciseDefinition,
    ExerciseFrameScore,
    ExerciseSessionSummary,
)
from vocal_analyzer.exercises.scoring import (
    score_exercise_frame,
    target_value_at,
)
from vocal_analyzer.exercises.targets import ExerciseTargetProfile, exercise_target_profile
from vocal_analyzer.models.profiles import (
    ANDROGYNOUS_REFERENCE,
    CUSTOM_TRACKING_ONLY,
    FEMININE_REFERENCE,
    MASCULINE_REFERENCE,
    VoiceGoalProfile,
    builtin_goal_profiles,
)


def _profile() -> ExerciseTargetProfile:
    return ExerciseTargetProfile(
        pitch_anchor_hz=180.0,
        pitch_low_hz=150.0,
        pitch_high_hz=220.0,
        history_count=4,
    )


def _by_id(exercise_id: str) -> ExerciseDefinition:
    library = build_exercise_library(_profile(), FEMININE_REFERENCE)
    return {exercise.id: exercise for exercise in library}[exercise_id]


def test_built_in_library_contains_adaptive_exercises_and_ladder_kinds() -> None:
    library = build_exercise_library(_profile(), FEMININE_REFERENCE)
    kinds = {exercise.kind for exercise in library}

    # The original adaptive drills survive unchanged...
    assert {
        "constant_pitch",
        "pitch_glide",
        "pitch_stair",
        "chant",
        "intonation",
        "resonance_target",
    } <= kinds
    # ...plus the guided-ladder additions (warmup / phrase / carryover).
    assert {"sovte_warmup", "phrase_read", "carryover_prompt"} <= kinds

    constant = _by_id("constant-pitch")
    glide = _by_id("pitch-glide")
    resonance = _by_id("resonance-target")
    assert constant.targets[0].value == 180.0
    assert glide.targets[0].value == 150.0
    assert glide.targets[-1].value == 220.0
    assert resonance.metric == "formant_dispersion_hz"
    assert resonance.scoring_enabled is False
    assert resonance.targets == ()


def test_contrast_has_one_optional_guardrail_and_two_unscored_segments() -> None:
    contrast = _by_id("resonance-contrast")
    assert ExerciseDefinition.from_dict(contrast.to_dict()) == contrast
    assert contrast.guardrail == "pitch_band"
    assert not contrast.targets and not contrast.scoring_enabled
    (sequence,) = contrast.sequences
    assert [(s.id, s.advance) for s in sequence.segments] == [
        ("darker", "manual"),
        ("brighter", "manual"),
    ]
    for invalid in ("resonance", ["pitch_band", "pitch_band"]):
        with pytest.raises(ValueError, match="guardrail"):
            ExerciseDefinition.from_dict({**contrast.to_dict(), "guardrail": invalid})
    with pytest.raises(ValueError, match="guardrail"):
        ExerciseDefinition.from_dict({**_by_id("chant").to_dict(), "guardrail": "pitch_band"})
    legacy = _by_id("chant").to_dict()
    del legacy["guardrail"]
    assert ExerciseDefinition.from_dict(legacy).guardrail is None


def test_a_scored_exercise_without_targets_is_refused() -> None:
    payload = _by_id("pitch-glide").to_dict()
    payload["targets"] = []

    with pytest.raises(ValueError, match="a scored exercise needs targets"):
        ExerciseDefinition.from_dict(payload)


def test_exercise_from_dict_defaults_stage_kind_for_legacy_payloads() -> None:
    payload = _by_id("pitch-glide").to_dict()
    del payload["stage_kind"]
    del payload["cue"]

    restored = ExerciseDefinition.from_dict(payload)
    assert restored.stage_kind == "drill"
    assert restored.cue == ""


_RAISE_WORDS = ("bright", "lift", "glide up", "rais", "higher")
_LOWER_WORDS = ("warm", "dark", "settl", "lower", "glide down")


def _history(pitch_hz: float) -> ExerciseTargetProfile:
    return ExerciseTargetProfile(
        pitch_anchor_hz=pitch_hz,
        pitch_low_hz=pitch_hz - 20.0,
        pitch_high_hz=pitch_hz + 20.0,
        history_count=4,
    )


def _plan_text(profile: ExerciseTargetProfile, goal: VoiceGoalProfile) -> tuple[str, str, str]:
    """Return the featured drill id, the plan's story and the cues the ladder shows."""
    library = build_exercise_library(profile, goal)
    plan = build_session_plan(profile, library, goal)
    cues = {exercise.id: exercise.cue for exercise in library}
    shown = " ".join(cues[stage.exercise_id] for stage in plan.stages)
    return plan.stages[1].exercise_id, f"{plan.title} {plan.rationale}".lower(), shown.lower()


def _mentions(text: str, words: tuple[str, ...]) -> bool:
    return any(word in text for word in words)


def test_feminine_plan_features_the_pitch_glide_and_only_raises() -> None:
    drill, story, cues = _plan_text(_history(160.0), FEMININE_REFERENCE)

    assert drill == "pitch-glide"
    assert _mentions(story, _RAISE_WORDS) and _mentions(cues, _RAISE_WORDS)
    assert not _mentions(story + cues, _LOWER_WORDS)


def test_masculine_plan_features_the_pitch_glide_and_only_lowers() -> None:
    profile = _history(190.0)
    drill, story, cues = _plan_text(profile, MASCULINE_REFERENCE)
    glide = {e.id: e for e in build_exercise_library(profile, MASCULINE_REFERENCE)}["pitch-glide"]

    assert drill == "pitch-glide"
    assert glide.targets[0].value > glide.targets[-1].value
    assert _mentions(story, _LOWER_WORDS) and _mentions(cues, _LOWER_WORDS)
    assert not _mentions(story + cues, _RAISE_WORDS)


@pytest.mark.parametrize(
    "pitch_hz,expected,contradicts",
    [(200.0, _LOWER_WORDS, _RAISE_WORDS), (130.0, _RAISE_WORDS, _LOWER_WORDS)],
)
def test_androgynous_plan_moves_toward_the_band_from_either_side(
    pitch_hz: float, expected: tuple[str, ...], contradicts: tuple[str, ...]
) -> None:
    drill, story, cues = _plan_text(_history(pitch_hz), ANDROGYNOUS_REFERENCE)

    assert drill == "pitch-glide"
    assert _mentions(story, expected) and _mentions(cues, expected)
    assert not _mentions(story + cues, contradicts)


def test_tracking_only_plan_names_no_direction() -> None:
    drill, story, cues = _plan_text(_history(120.0), CUSTOM_TRACKING_ONLY)

    assert drill == "pitch-glide"
    assert not _mentions(story + cues, _RAISE_WORDS + _LOWER_WORDS)
    assert "band" not in story


@pytest.mark.parametrize(
    "goal", builtin_goal_profiles().values(), ids=builtin_goal_profiles().keys()
)
def test_plan_without_history_features_a_scored_pitch_drill(goal: VoiceGoalProfile) -> None:
    payload = present_exercise_library([], goal)
    items = {item["id"]: item for item in payload["items"]}
    drill = payload["session_plan"]["stages"][1]["exercise_id"]

    assert items[drill]["metric"] == "pitch_hz"
    assert items[drill]["scoring_enabled"] is True


def test_score_exercise_frame_interpolates_targets_and_scores_adherence() -> None:
    exercise = _by_id("pitch-glide")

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
    exercise = _by_id("constant-pitch")

    below = score_exercise_frame(exercise, timestamp_s=0.0, voiced=True, f0_hz=150.0)
    above = score_exercise_frame(exercise, timestamp_s=0.0, voiced=True, f0_hz=220.0)

    assert below.within_target is False
    assert below.score == pytest.approx(0.0)
    assert "below_target" in below.reasons
    assert above.within_target is False
    assert "above_target" in above.reasons


@pytest.mark.parametrize(
    ("exercise_id", "within_target", "reason"),
    [("chant", False, "above_target"), ("constant-pitch", True, "target_met")],
)
def test_one_semitone_error_uses_the_exercise_scoring_tolerance(
    exercise_id: str,
    within_target: bool,
    reason: str,
) -> None:
    score = score_exercise_frame(
        _by_id(exercise_id),
        timestamp_s=0.0,
        voiced=True,
        f0_hz=190.703356985,
    )

    # One equal-tempered semitone above the 180 Hz anchor, scored in cents.
    assert score.error == pytest.approx(100.0, abs=1e-6)
    assert score.within_target is within_target
    assert reason in score.reasons


def test_resonance_exercise_refuses_uncalibrated_cross_estimator_score() -> None:
    exercise = _by_id("resonance-target")

    score = score_exercise_frame(
        exercise,
        timestamp_s=2.0,
        voiced=False,
        formant_dispersion_hz=1130.0,
    )

    assert score.metric == "formant_dispersion_hz"
    assert score.target_value is None
    payload = score.to_dict()
    assert "target_value" in payload
    assert ExerciseFrameScore.from_dict(payload).target_value is None
    del payload["target_value"]
    with pytest.raises(KeyError, match="target_value"):
        ExerciseFrameScore.from_dict(payload)
    assert exercise.scoring_enabled is False
    assert ExerciseDefinition.from_dict(exercise.to_dict()).scoring_enabled is False
    assert score.observed_value is None
    assert score.within_target is False
    assert "experimental_resonance" in score.reasons
    assert "uncalibrated_estimator" in score.reasons
    assert "target_met" not in score.reasons


def test_exercise_score_from_dict_rejects_non_boolean_within_target() -> None:
    score = score_exercise_frame(
        _by_id("constant-pitch"),
        timestamp_s=0.0,
        voiced=True,
        f0_hz=180.0,
    ).to_dict()
    score["within_target"] = 1

    with pytest.raises(ValueError, match="within_target"):
        ExerciseFrameScore.from_dict(score)


def test_exercise_score_from_dict_rejects_out_of_range_score() -> None:
    score = score_exercise_frame(
        _by_id("constant-pitch"),
        timestamp_s=0.0,
        voiced=True,
        f0_hz=180.0,
    ).to_dict()
    score["score"] = 1.2

    with pytest.raises(ValueError, match="score"):
        ExerciseFrameScore.from_dict(score)


def test_exercise_summary_rejects_bool_frame_counts() -> None:
    summary = ExerciseSessionSummary("constant-pitch", 0, 0, 0.0, None)
    payload = summary.to_dict()
    payload["frame_count"] = False
    with pytest.raises(ValueError, match="frame_count"):
        type(summary).from_dict(payload)


def test_target_profile_uses_defaults_without_history() -> None:
    profile = exercise_target_profile([])

    assert profile.pitch_anchor_hz == 180.0
    assert profile.pitch_low_hz == 160.0
    assert profile.pitch_high_hz == 200.0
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

    profile = exercise_target_profile(results)

    assert profile.pitch_anchor_hz == 200.0
    assert profile.pitch_low_hz == 165.0
    assert profile.pitch_high_hz == 232.5
    assert profile.history_count == 2


def test_target_profile_widens_single_sample_history_after_clamping() -> None:
    results = [
        SimpleNamespace(
            pitch=SimpleNamespace(median=700.0, min=700.0, max=700.0),
            formants=SimpleNamespace(whole_recording=None),
        )
    ]

    profile = exercise_target_profile(results)

    assert profile.pitch_anchor_hz == 700.0
    assert profile.pitch_low_hz == 676.0
    assert profile.pitch_high_hz == 700.0
    assert profile.pitch_high_hz - profile.pitch_low_hz >= 24.0


@pytest.mark.parametrize(
    ("patch", "refusal"),
    [
        ({"sequences": [{"id": "same"}, {"id": "same"}]}, "sequences must have unique ids"),
        ({"sequences": [{"segments": []}]}, "segments must not be empty"),
        (
            {
                "scoring_enabled": False,
                "sequences": [{"segments": [{"id": "a", "advance": "steady"}]}],
            },
            "steady advance requires a scored target",
        ),
        (
            {"duration_s": None, "sequences": [{"segments": [{"id": "a", "advance": "loop"}]}]},
            "duration_s must be numeric",
        ),
        (
            {"sequences": [{"segments": [{"id": "a", "shows_supplied_text": True}]}]},
            "shows_supplied_text requires supplied_group",
        ),
        (
            {"sequences": [{"supplied_group": "level"}]},
            "supplied_group must name another sequence's group",
        ),
        (
            {"sequences": [{"group": "level", "supplied_group": "level"}]},
            "supplied_group must name another sequence's group",
        ),
        ({"sequences": [{"segments": [{"id": "a"}, {"id": "a"}]}]}, "segment ids must be unique"),
        ({"sequences": [{"segments": [{"id": "a" * 33}]}]}, "segment id must be 1-32 characters"),
        (
            {"syllable_points": [{"time_s": 9, "value": 180}]},
            "syllable_points times must not exceed duration_s",
        ),
        (
            {
                "syllable_points": [{"time_s": 0, "value": 180}],
                "sequences": [{"segments": [{"id": "a", "syllables": ["ma", "ma"]}]}],
            },
            "one syllable per syllable_points entry",
        ),
    ],
)
def test_segment_definition_rejects_invalid_contract(patch, refusal):
    payload = _by_id("constant-pitch").to_dict()
    patch = dict(patch)
    if "sequences" in patch:
        patch["sequences"] = [
            {
                "id": "sequence",
                "title": "Sequence",
                "end": "stop",
                "start": "first",
                "segments": [{"id": "a"}],
                **row,
            }
            for row in patch["sequences"]
        ]
    with pytest.raises(ValueError, match=refusal):
        ExerciseDefinition.from_dict({**payload, **patch})


def test_segment_errors_name_the_sequence_and_segment_position():
    payload = _by_id("constant-pitch").to_dict()
    payload["sequences"] = [
        {
            "id": "first",
            "title": "First",
            "end": "stop",
            "start": "first",
            "segments": [{"id": "a"}],
        },
        {
            "id": "second",
            "title": "Second",
            "end": "stop",
            "start": "first",
            "segments": [{"id": "a"}, {"id": ""}],
        },
    ]
    with pytest.raises(ValueError, match=r"sequences\[1\]\.segments\[1\]: id must be"):
        ExerciseDefinition.from_dict(payload)
    payload["sequences"][1]["segments"][1] = {"id": "b", "extra": 1}
    with pytest.raises(ValueError, match=r"sequences\[1\]\.segments\[1\] has unknown field extra"):
        ExerciseDefinition.from_dict(payload)
    payload["sequences"][1]["segments"][1] = {"id": "b"}
    payload["sequences"][1]["end"] = "never"
    with pytest.raises(ValueError, match=r"sequences\[1\]: unsupported end"):
        ExerciseDefinition.from_dict(payload)


def test_definition_without_sequences_and_supplied_text_roundtrip():
    payload = _by_id("constant-pitch").to_dict()
    del payload["sequences"]
    assert ExerciseDefinition.from_dict(payload).sequences == ()
    payload["sequences"] = [
        {
            "id": "chant",
            "title": "Chant",
            "end": "stop",
            "start": "first",
            "supplied_group": "level",
            "segments": [{"id": "speak", "shows_supplied_text": True}],
        },
        {
            "id": "chant-level-1",
            "title": "Level 1",
            "end": "wrap",
            "start": "daily",
            "group": "level",
            "segments": [{"id": "sentence", "text": "Hello"}],
        },
    ]
    parsed = ExerciseDefinition.from_dict(payload)
    assert parsed.sequences[1].segments[0].text == "Hello"
    assert parsed.to_dict()["sequences"][0]["supplied_group"] == "level"


def test_v2_cents_definition_scores_an_octave_in_cents():
    exercise = ExerciseDefinition.from_dict(
        {
            **_by_id("constant-pitch").to_dict(),
            "tolerance_unit": "cents",
            "tolerance": 1300,
        }
    )
    score = score_exercise_frame(exercise, timestamp_s=0, voiced=True, f0_hz=360)
    assert score.error == pytest.approx(1200)
    assert score.error_unit == "cents"
    assert score.within_target is True
    assert score.score == pytest.approx(0.53846153846)


def test_summary_payloads_reject_invalid_anchor_source():
    summary = ExerciseSessionSummary("constant-pitch", 1, 1, 1.0, 0)
    with pytest.raises(ValueError, match="pitch_anchor_source"):
        ExerciseSessionSummary.from_dict({**summary.to_dict(), "pitch_anchor_source": "bogus"})


def test_frame_scores_carry_no_anchor_source():
    score = score_exercise_frame(_by_id("constant-pitch"), timestamp_s=0, voiced=True, f0_hz=180)
    assert not hasattr(score, "pitch_anchor_source")
    assert "pitch_anchor_source" not in score.to_dict()


def test_score_payloads_reject_a_non_string_reason():
    score = score_exercise_frame(_by_id("constant-pitch"), timestamp_s=0, voiced=True, f0_hz=180)
    summary = ExerciseSessionSummary("constant-pitch", 1, 1, 1.0, 0)
    for original in (score, summary):
        with pytest.raises(ValueError, match="reason must be a string"):
            type(original).from_dict({**original.to_dict(), "reason": 7})
