from __future__ import annotations

import pytest

from benchmarks.no_change_strata import (
    SOURCES,
    duration_draws,
    group_entries,
    parse_ravdess_name,
    ravdess_member,
)


def test_ravdess_name_parses_all_seven_fields() -> None:
    parsed = parse_ravdess_name("03-01-02-02-01-02-14.wav")

    assert (parsed.modality, parsed.channel, parsed.emotion, parsed.intensity) == (3, 1, 2, 2)
    assert (parsed.statement, parsed.repetition, parsed.actor) == (1, 2, 14)
    with pytest.raises(ValueError, match="Not a RAVDESS"):
        parse_ravdess_name("arctic_a0001.wav")


def test_ravdess_groups_split_intensity_and_skip_other_emotions_and_channels() -> None:
    assert ravdess_member("03-01-02-02-01-02-14.wav") == (
        "ravdess-a14-e02-i02-s01",
        "ravdess-actor14",
        2,
    )
    assert ravdess_member("03-01-02-01-01-01-14.wav") == (
        "ravdess-a14-e02-i01-s01",
        "ravdess-actor14",
        1,
    )
    assert ravdess_member("03-01-03-01-01-01-14.wav") is None  # happy
    assert ravdess_member("03-02-01-01-01-01-14.wav") is None  # song
    assert ravdess_member("01-01-01-01-01-01-14.wav") is None  # audio-video


def test_ravdess_manifest_groups_one_actor_into_six_repetition_pairs() -> None:
    source = SOURCES["ravdess"]
    entries = [e for e in source.manifest().entries if e.speaker_id == "ravdess-actor03"]
    paths = {e.entry_id: f"/corpus/{e.source_name}" for e in entries}

    groups = group_entries(source, entries, paths)

    assert {g.group_id: [p.name for p in g.members] for g in groups} == {
        "ravdess-a03-e01-i01-s01": ["03-01-01-01-01-01-03.wav", "03-01-01-01-01-02-03.wav"],
        "ravdess-a03-e01-i01-s02": ["03-01-01-01-02-01-03.wav", "03-01-01-01-02-02-03.wav"],
        "ravdess-a03-e02-i01-s01": ["03-01-02-01-01-01-03.wav", "03-01-02-01-01-02-03.wav"],
        "ravdess-a03-e02-i01-s02": ["03-01-02-01-02-01-03.wav", "03-01-02-01-02-02-03.wav"],
        "ravdess-a03-e02-i02-s01": ["03-01-02-02-01-01-03.wav", "03-01-02-02-01-02-03.wav"],
        "ravdess-a03-e02-i02-s02": ["03-01-02-02-02-01-03.wav", "03-01-02-02-02-02-03.wav"],
    }


def test_duration_draws_are_disjoint_and_repeat_under_the_seed() -> None:
    members = [f"s{i}" for i in range(10)]

    draws = duration_draws(members, 4, seed=7, key="F01")

    assert len(draws) == 2
    used = [m for draw in draws for m in draw]
    assert len(used) == len(set(used)) == 8
    assert all(len(set(draw)) == 4 for draw in draws)
    assert duration_draws(members, 4, seed=7, key="F01") == draws
    assert duration_draws(members, 11, seed=7, key="F01") == []
