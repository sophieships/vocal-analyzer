"""``packet_fixture.compare_stream`` accepts a tied packet only as one of its ties' outcomes.

Each case takes committed reference packets, changes fields the way a port error would,
and holds the result to the reference under the comparator's rules with the committed
ties: a tied packet passes at the reference's values or with one of a tie's recorded
outcomes applied whole, and fails with part of an outcome, with fields from different
outcomes of one decision, at any other value, and where no tie in the packet reaches
the field. The packets are the recorded run's slope rounding and
valid-bin ties.
"""

from __future__ import annotations

import copy
from collections import Counter
from typing import Any

import pytest

from tests.test_rust_core.packet_fixture import (
    Comparison,
    compare_stream,
    packet_fixtures,
    stream_ties,
)

SLOPE = "quality.spectral_slope_db_per_octave"


def _stream(case: str, stream: str) -> tuple[list[dict[str, Any]], list[Any], dict[str, Any]]:
    entry = packet_fixtures()["analyzer"][case]["streams"][stream]
    packets = [packet for chunk in entry["chunks"] for packet in chunk]
    return packets, stream_ties(entry, len(packets)), entry["carries"]


def _accepts(
    stream: tuple[list[dict[str, Any]], list[Any], dict[str, Any]],
    index: int,
    changes: dict[str, Any],
) -> bool:
    """Whether the comparator accepts the stream with packet ``index``'s fields
    ("section.key") set to the values in ``changes``."""
    packets, ties, carries = stream
    actual = copy.deepcopy(packets)
    for name, value in changes.items():
        section, _, key = name.partition(".")
        actual[index][section][key] = value
    try:
        compare_stream("corrupted", packets, actual, ties, carries, 95.0, Comparison())
    except AssertionError:
        return False
    return True


def _outcomes(ties: list[Any], index: int, kind: str) -> list[dict[str, Any]]:
    [tie] = [tie for tie in ties[index] if tie["kind"] == kind]
    outcomes: list[dict[str, Any]] = tie["alternatives"]
    return outcomes


def test_the_slope_mutation_fails_and_the_tie_s_alternative_passes() -> None:
    """The reproduction: a slope of 999.0 under a slope rounding tie."""
    reference = {
        "exercise": None,
        "quality": {
            "confidence": "moderate",
            "periodicity": 0.8,
            "brightness": 0.2,
            "spectral_slope_db_per_octave": -10.0,
            "reasons": [],
        },
    }
    tie = {"kind": "quality slope rounding", "alternatives": [{SLOPE: -10.001}]}
    carries: dict[str, list[str]] = {"quality slope rounding": []}

    def accepts(slope: float) -> bool:
        actual = copy.deepcopy(reference)
        actual["quality"]["spectral_slope_db_per_octave"] = slope  # type: ignore[index]
        try:
            compare_stream("mutation", [reference], [actual], [[tie]], carries, 95.0, Comparison())
        except AssertionError:
            return False
        return True

    assert not accepts(999.0)
    assert not accepts(-9.999)
    assert accepts(-10.0)
    assert accepts(-10.001)


SLOPE_STREAM, SLOPE_PACKET = "sine-220-48000-awkward", 9


def test_the_recorded_slope_tie_allows_its_neighboring_rounding_alone() -> None:
    stream = _stream("recorded run", SLOPE_STREAM)
    packets, ties, _carries = stream
    assert packets[SLOPE_PACKET]["quality"]["spectral_slope_db_per_octave"] == -16.934
    assert _outcomes(ties, SLOPE_PACKET, "quality slope rounding") == [{SLOPE: -16.935}]
    assert _accepts(stream, SLOPE_PACKET, {SLOPE: -16.935})
    assert not _accepts(stream, SLOPE_PACKET, {SLOPE: -16.933})
    assert not _accepts(stream, SLOPE_PACKET, {SLOPE: 999.0})
    assert not _accepts(stream, SLOPE_PACKET, {"quality.brightness": 0.999})
    assert not _accepts(stream, SLOPE_PACKET, {SLOPE: -16.935, "quality.brightness": 0.999})


VALID_BIN_STREAM, VALID_BIN_PACKET = "sine-220-48000-20ms", 6


def test_a_valid_bin_tie_allows_brightness_and_the_slope_without_the_tied_bins() -> None:
    stream = _stream("recorded run", VALID_BIN_STREAM)
    packets, ties, _carries = stream
    assert packets[VALID_BIN_PACKET]["quality"]["periodicity"] == 0.991
    outcomes = _outcomes(ties, VALID_BIN_PACKET, "quality valid bins")
    assert outcomes
    for outcome in outcomes:
        assert set(outcome) <= {"quality.brightness", SLOPE}
        assert _accepts(stream, VALID_BIN_PACKET, outcome)
    for name, value in [
        ("quality.brightness", 0.999),
        (SLOPE, 999.0),
        ("quality.periodicity", 0.123),
        ("quality.confidence", "low"),
        ("quality.reasons", ["low_snr", "experimental"]),
    ]:
        assert not _accepts(stream, VALID_BIN_PACKET, {name: value}), name


def test_a_tie_without_alternatives_fails_where_it_appears() -> None:
    packets, _ties, _carries = _stream("recorded run", VALID_BIN_STREAM)
    ties: list[list[dict[str, Any]]] = [[] for _ in packets]
    ties[VALID_BIN_PACKET] = [{"kind": "quality total power", "alternatives": None}]
    carries: dict[str, list[str]] = {"quality total power": []}
    with pytest.raises(AssertionError, match="no alternatives for"):
        compare_stream("untied", packets, packets, ties, carries, 95.0, Comparison())


def test_a_carried_field_differing_later_is_a_flip_and_any_other_fails() -> None:
    packets, _ties, _carries = _stream("recorded run", VALID_BIN_STREAM)
    ties: list[list[dict[str, Any]]] = [[] for _ in packets]
    ties[0] = [{"kind": "sibilant frame", "alternatives": {}}]
    carries = {"sibilant frame": ["sibilants.segment_count"]}
    actual = copy.deepcopy(packets)
    actual[1]["sibilants"]["segment_count"] = 99
    comparison = Comparison()
    compare_stream("flipped", packets, actual, ties, carries, 95.0, comparison)
    assert comparison.flips == Counter({"sibilants.segment_count": 1})
    actual[1]["quality"]["periodicity"] = 0.123
    with pytest.raises(AssertionError, match=r"packet 1 differs in quality.periodicity"):
        compare_stream("flipped", packets, actual, ties, carries, 95.0, Comparison())
