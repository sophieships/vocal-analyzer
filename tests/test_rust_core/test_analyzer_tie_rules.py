"""``packet_fixture.compare_stream`` accepts a tied field only at a value its tie allows.

Each case takes committed reference packets, changes one field the way a port error
would, and holds the result to the reference under the comparator's rules with the
committed ties: a field passes at the reference's value or at an alternative the
generator computed for a tie in its packet (``tie_alternatives``), and fails at any
other value, as does any field no tie in the packet reaches. The packets are the
recorded run's slope rounding and valid-bin ties and the constructed F0 rounding tie.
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
from tests.test_rust_core.replay import committed_inputs
from tests.test_rust_core.test_analyzer_edge_parity import compare_edge

SLOPE = "quality.spectral_slope_db_per_octave"


def _stream(case: str, stream: str) -> tuple[list[dict[str, Any]], list[Any], dict[str, Any]]:
    entry = packet_fixtures()["analyzer"][case]["streams"][stream]
    packets = [packet for chunk in entry["chunks"] for packet in chunk]
    return packets, stream_ties(entry, len(packets)), entry["carries"]


def _edge(name: str) -> tuple[list[dict[str, Any]], list[Any], dict[str, Any]]:
    entry = packet_fixtures()["edges"][name]
    packets = [packet for chunk in entry["chunks"] for packet in chunk]
    return packets, stream_ties(entry, len(packets)), entry["carries"]


def _accepts(
    stream: tuple[list[dict[str, Any]], list[Any], dict[str, Any]],
    index: int,
    name: str,
    value: Any,
) -> bool:
    """Whether the comparator accepts the stream with field ``name`` of packet ``index``
    set to ``value``."""
    packets, ties, carries = stream
    actual = copy.deepcopy(packets)
    section, _, key = name.partition(".")
    actual[index][section][key] = value
    try:
        compare_stream("corrupted", packets, actual, ties, carries, 95.0, Comparison())
    except AssertionError:
        return False
    return True


def _alternatives(ties: list[Any], index: int, kind: str) -> dict[str, list[Any]]:
    [tie] = [tie for tie in ties[index] if tie["kind"] == kind]
    alternatives: dict[str, list[Any]] = tie["alternatives"]
    return alternatives


def test_the_slope_mutation_fails_and_the_tie_s_alternative_passes() -> None:
    """The reproduction from #1472: a slope of 999.0 under a slope rounding tie."""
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
    tie = {"kind": "quality slope rounding", "alternatives": {SLOPE: [-10.001]}}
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


def test_the_recorded_slope_tie_allows_its_neighbouring_rounding_alone() -> None:
    stream = _stream("recorded run", SLOPE_STREAM)
    packets, ties, _carries = stream
    assert packets[SLOPE_PACKET]["quality"]["spectral_slope_db_per_octave"] == -16.934
    assert _alternatives(ties, SLOPE_PACKET, "quality slope rounding") == {SLOPE: [-16.935]}
    assert _accepts(stream, SLOPE_PACKET, SLOPE, -16.935)
    assert not _accepts(stream, SLOPE_PACKET, SLOPE, -16.933)
    assert not _accepts(stream, SLOPE_PACKET, SLOPE, 999.0)
    assert not _accepts(stream, SLOPE_PACKET, "quality.brightness", 0.999)


VALID_BIN_STREAM, VALID_BIN_PACKET = "sine-220-48000-20ms", 6


def test_a_valid_bin_tie_allows_brightness_and_the_slope_without_the_tied_bins() -> None:
    stream = _stream("recorded run", VALID_BIN_STREAM)
    packets, ties, _carries = stream
    assert packets[VALID_BIN_PACKET]["quality"]["periodicity"] == 0.991
    alternatives = _alternatives(ties, VALID_BIN_PACKET, "quality valid bins")
    assert set(alternatives) <= {"quality.brightness", SLOPE}
    for name, values in alternatives.items():
        for value in values:
            assert _accepts(stream, VALID_BIN_PACKET, name, value)
    assert not _accepts(stream, VALID_BIN_PACKET, "quality.brightness", 0.999)
    assert not _accepts(stream, VALID_BIN_PACKET, SLOPE, 999.0)
    assert not _accepts(stream, VALID_BIN_PACKET, "quality.periodicity", 0.123)
    assert not _accepts(stream, VALID_BIN_PACKET, "quality.confidence", "low")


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


def test_the_f0_rounding_tie_allows_the_other_rounded_f0_and_what_reads_it() -> None:
    stream = _edge("f0 rounding tie")
    packets, ties, _carries = stream
    alternatives = _alternatives(ties, 0, "analyzer pitch: rounding")
    (reference,), (other,) = [packets[0]["frame"]["f0_hz"]], alternatives["frame.f0_hz"]
    assert {reference, other} == {220.0, 220.01}
    assert _accepts(stream, 0, "frame.f0_hz", other)
    assert not _accepts(stream, 0, "frame.f0_hz", 220.02)
    for name, values in alternatives.items():
        assert name.partition(".")[0] in ("frame", "rolling", "exercise")
        for value in values:
            assert _accepts(stream, 0, name, value)
    for name, value in [
        ("frame.voiced", False),
        ("frame.confidence", "low"),
        ("rolling.window_duration_s", 999.0),
        ("rolling.percentage_voiced", 0.5),
        ("exercise.exercise_id", "wrong-exercise"),
        ("exercise.timestamp_s", 999.0),
        ("exercise.target_value", 999.0),
    ]:
        assert not _accepts(stream, 0, name, value), name


def test_the_binding_matches_the_f0_rounding_tie_s_packet() -> None:
    comparison = Comparison()
    compare_edge("f0 rounding tie", committed_inputs()["f0 rounding tie"], comparison)
    assert comparison.ties == Counter({"analyzer pitch: rounding": 1})
