from __future__ import annotations

from benchmarks.archive_members import _member_name_matches


def test_member_name_matches_handles_case_and_index_quirks() -> None:
    assert _member_name_matches("ARCTIC_A0001.WAV", "arctic_a0001.wav") is True
    assert _member_name_matches("Neutral_1-15_0001.wav", "neutral_9-99_0001.wav") is True
    assert _member_name_matches("Neutral_1-15_0002.wav", "neutral_9-99_0001.wav") is False
