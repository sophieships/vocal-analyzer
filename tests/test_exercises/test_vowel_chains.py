"""Vowel chains on Resonance target: sequences of the segment model."""

from tests.helpers.exercises import exercises_by_id
from vocal_analyzer.exercises.models import ExerciseDefinition


def _resonance_target() -> ExerciseDefinition:
    return exercises_by_id()["resonance-target"]


def test_resonance_target_carries_two_manual_five_step_chains_per_vowel():
    sequences = _resonance_target().sequences
    assert [s.id for s in sequences] == [
        f"chain-{vowel}-{index}"
        for vowel in ("ee", "eh", "ay", "ah", "oh", "oo")
        for index in (1, 2)
    ]
    for sequence in sequences:
        assert (sequence.end, sequence.start, len(sequence.segments)) == ("stop", "first", 5)
        word = sequence.segments[0].text.lower()
        assert all(word in segment.text.lower() for segment in sequence.segments)
        assert {segment.advance for segment in sequence.segments} == {"manual"}
    oo2 = next(s for s in sequences if s.id == "chain-oo-2")
    assert (oo2.title, oo2.description, oo2.group) == ("oo", "as in too", "chain-oo")
    assert [segment.id for segment in oo2.segments][3] == "oo-2-4"
    assert oo2.segments[3].text == "Lou's cool soup at noon"


def test_ah_chains_name_the_dialect_and_carry_no_r():
    ah = [s for s in _resonance_target().sequences if s.title == "ah"]
    assert ah[0].description.startswith("as in father, in General American English")
    assert ah[1].segments[0].text == "spa"
    assert [segment.text for s in ah for segment in s.segments if "r" in segment.text.lower()] == []
