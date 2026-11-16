"""``packet_fixture.compare_stream`` accepts a tied packet only as one of its ties' outcomes.

Each case takes committed reference packets, changes fields the way a port error would,
and holds the result to the reference under the comparator's rules with the committed
ties: a tied packet passes at the reference's values or with one of a tie's recorded
outcomes (``tie_alternatives``) applied whole, and fails with part of an outcome, with
fields from different outcomes of one decision, at any other value, and where no tie
in the packet reaches the field. The packets are the recorded run's slope rounding and
valid-bin ties, the constructed F0 rounding tie and the standalone confidence tie; the
last two also run the binding, with its packet corrupted, through the edge tests'
comparison.
"""

from __future__ import annotations

import copy
import json
from collections import Counter
from typing import Any

import pytest
import vocal_analyzer_core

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


def test_the_recorded_slope_tie_allows_its_neighbouring_rounding_alone() -> None:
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


F0_ROUNDING_OUTCOME = {
    "frame.f0_hz": 220.0,
    "exercise.observed_value": 220.0,
    "exercise.error": 347.407940633982,
}


def test_the_f0_rounding_tie_allows_its_forced_packet_whole() -> None:
    stream = _edge("f0 rounding tie")
    packets, ties, _carries = stream
    assert packets[0]["frame"]["f0_hz"] == 220.01
    assert packets[0]["exercise"]["observed_value"] == 220.01
    assert packets[0]["exercise"]["error"] == 347.48663130234695
    assert _outcomes(ties, 0, "analyzer pitch: rounding") == [F0_ROUNDING_OUTCOME]
    assert _accepts(stream, 0, F0_ROUNDING_OUTCOME)
    for name, value in [
        ("frame.f0_hz", 220.0),
        ("exercise.observed_value", 220.0),
        ("exercise.error", 347.407940633982),
        ("frame.f0_hz", 220.02),
        ("exercise.observed_value", 220.02),
        ("exercise.score", 0.5),
        ("frame.voiced", False),
        ("frame.confidence", "low"),
        ("rolling.window_duration_s", 999.0),
        ("rolling.percentage_voiced", 0.5),
        ("exercise.exercise_id", "wrong-exercise"),
        ("exercise.timestamp_s", 999.0),
        ("exercise.target_value", 999.0),
    ]:
        assert not _accepts(stream, 0, {name: value}), name
    assert not _accepts(stream, 0, {**F0_ROUNDING_OUTCOME, "exercise.score": 0.5})


def test_the_standalone_tie_allows_the_rejected_frame_whole() -> None:
    stream = _edge("standalone: at")
    packets, ties, _carries = stream
    frame = packets[0]["frame"]
    assert (frame["voiced"], frame["confidence"], frame["f0_hz"]) == (True, "high", 219.49)
    rejected = {
        "frame.voiced": False,
        "frame.confidence": "unavailable",
        "frame.reasons": ["live_preview", "insufficient_signal"],
        "frame.f0_hz": None,
    }
    assert _outcomes(ties, 0, "standalone confidence") == [rejected]
    assert _accepts(stream, 0, rejected)
    assert not _accepts(stream, 0, {**rejected, "frame.f0_hz": 219.49})
    assert not _accepts(stream, 0, {"frame.f0_hz": None})


def _corrupting_binding(
    monkeypatch: pytest.MonkeyPatch, before: dict[str, Any], after: dict[str, Any]
) -> None:
    """Make the binding's first packet's frame read ``after`` where it reads ``before``."""
    binding = vocal_analyzer_core.StreamingAnalyzer

    class Corrupted:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self.actual = binding(*args, **kwargs)
            self.first = True

        def accept_samples(self, *args: Any, **kwargs: Any) -> str:
            packets = json.loads(self.actual.accept_samples(*args, **kwargs))
            if self.first and packets:
                self.first = False
                frame = packets[0]["frame"]
                assert {key: frame[key] for key in before} == before
                frame.update(after)
            return json.dumps(packets, allow_nan=False)

    monkeypatch.setattr(vocal_analyzer_core, "StreamingAnalyzer", Corrupted)


@pytest.mark.parametrize(
    ("name", "before", "after"),
    [
        # The binding's rejected frame, with the accepted frame's F0.
        (
            "standalone: at",
            {"voiced": False, "confidence": "unavailable", "f0_hz": None},
            {"f0_hz": 219.49},
        ),
        # The forced F0, with the exercise still scoring the reference's.
        ("f0 rounding tie", {"f0_hz": 220.01}, {"f0_hz": 220.0}),
    ],
)
def test_the_binding_fails_with_fields_from_different_outcomes_of_one_tie(
    monkeypatch: pytest.MonkeyPatch, name: str, before: dict[str, Any], after: dict[str, Any]
) -> None:
    _corrupting_binding(monkeypatch, before, after)
    with pytest.raises(AssertionError, match=r"packet 0 differs in "):
        compare_edge(name, committed_inputs()[name], Comparison())


def test_the_binding_matches_the_f0_rounding_tie_s_packet() -> None:
    comparison = Comparison()
    compare_edge("f0 rounding tie", committed_inputs()["f0 rounding tie"], comparison)
    assert comparison.ties == Counter({"analyzer pitch: rounding": 1})
