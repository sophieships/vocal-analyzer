"""Vowel chains on Resonance Target: sequences of the segment model (#925)."""

import pytest

from vocal_analyzer.exercises.library import build_exercise_library
from vocal_analyzer.exercises.models import ExerciseDefinition
from vocal_analyzer.exercises.targets import derive_exercise_target_profile
from vocal_analyzer.exercises.vowel_chains import vowel_chain
from vocal_analyzer.models.profiles import BUILTIN_PROFILES


def _resonance_target() -> ExerciseDefinition:
    library = build_exercise_library(
        derive_exercise_target_profile([]), BUILTIN_PROFILES["feminine_reference"]
    )
    return next(exercise for exercise in library if exercise.id == "resonance-target")


def test_resonance_target_carries_two_manual_five_step_chains_per_vowel():
    sequences = _resonance_target().sequences
    assert [s.id for s in sequences] == [
        f"chain-{vowel}-{index}"
        for vowel in ("ee", "eh", "ay", "ah", "oh", "oo")
        for index in (1, 2)
    ]
    for sequence in sequences:
        assert (sequence.end, sequence.start, len(sequence.segments)) == ("stop", "first", 5)
        assert {segment.advance for segment in sequence.segments} == {"manual"}
    oo2 = next(s for s in sequences if s.id == "chain-oo-2")
    assert (oo2.title, oo2.description, oo2.group) == ("oo", "as in too", "chain-oo")
    assert [segment.id for segment in oo2.segments][3] == "oo-2-4"
    assert oo2.segments[3].text == "Lou's cool soup at noon"


def test_chains_survive_the_exercise_wire_round_trip():
    exercise = _resonance_target()
    assert ExerciseDefinition.from_dict(exercise.to_dict()).sequences == exercise.sequences


def test_ah_chains_name_the_dialect_and_carry_no_r():
    ah = [s for s in _resonance_target().sequences if s.title == "ah"]
    assert ah[0].description.startswith("as in father, in General American English")
    assert ah[1].segments[0].text == "spa"
    assert [segment.text for s in ah for segment in s.segments if "r" in segment.text.lower()] == []


@pytest.mark.parametrize(
    ("steps", "message"),
    [
        (("see", "see three", "see three trees", "we see trees"), "5 steps"),
        (("see", "see three", "tea", "we see trees", "we see three trees"), "target word"),
    ],
)
def test_a_chain_without_five_steps_that_keep_its_word_is_refused(steps, message):
    with pytest.raises(ValueError, match=message):
        vowel_chain("ee", "as in see", 1, steps)


def test_a_chain_vowel_must_fit_the_record_field():
    with pytest.raises(ValueError, match="lower-case"):
        vowel_chain("E E", "as in see", 1, ("see",) * 5)
