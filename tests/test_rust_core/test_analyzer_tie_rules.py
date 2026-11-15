"""``test_analyzer_parity.py``'s comparator waives a tie's fields and no others.

Each case takes the reference's packets, changes one field the way a port error would,
and holds the result to the reference under the comparator's rules with the ties marked
there: a field the tie feeds (``analyzer_feeds.FEEDS``) is accepted, any other is
rejected. The packets are a recorded run's valid-bin tie and a constructed F0 rounding
tie, which the binding's packet also matches under the rules.
"""

from __future__ import annotations

import copy
import json
from typing import Any

import numpy as np
import pytest

from tests.test_rust_core.analyzer_calls import exercise_library, recorded_calls
from tests.test_rust_core.test_analyzer_edge_parity import RATE, traced_streams
from tests.test_rust_core.test_analyzer_parity import Comparison, compare_stream, packet_ties
from vocal_analyzer.realtime import analyzer
from vocal_analyzer.realtime.models import RealtimeConfig

UNAVAILABLE = {
    "confidence": "unavailable",
    "reasons": ["insufficient_signal"],
    "periodicity": None,
    "brightness": None,
    "spectral_slope_db_per_octave": None,
}


def _accepts(
    packets: list[dict[str, Any]], index: int, section: str, change: Any, ties: list[set[str]]
) -> bool:
    """Whether the comparator accepts ``packets`` with one section changed at ``index``."""
    actual = copy.deepcopy(packets)
    if isinstance(change, dict):
        actual[index][section] = change
    else:
        key, value = change
        actual[index][section][key] = value
    try:
        compare_stream("corrupted", packets, actual, ties, 95.0, Comparison())
    except AssertionError:
        return False
    return True


VALID_BIN_STREAM, VALID_BIN_PACKET = "sine-220-48000-20ms", 6


@pytest.mark.parametrize(
    ("key", "value", "accepted"),
    [
        ("brightness", 0.999, True),
        ("spectral_slope_db_per_octave", 999.0, True),
        ("periodicity", 0.123, False),
        ("confidence", "low", False),
        ("reasons", ["low_snr", "experimental"], False),
    ],
)
def test_a_valid_bin_tie_waives_brightness_and_the_slope_alone(
    key: str, value: Any, accepted: bool
) -> None:
    recording = recorded_calls()
    packets = recording.packets[VALID_BIN_STREAM]
    ties = packet_ties(recording, VALID_BIN_STREAM)
    assert "quality valid bins" in ties[VALID_BIN_PACKET]
    assert packets[VALID_BIN_PACKET]["quality"]["periodicity"] == 0.991
    assert _accepts(packets, VALID_BIN_PACKET, "quality", (key, value), ties) is accepted


@pytest.mark.parametrize(
    ("tie", "accepted"),
    [
        ("quality valid bins", False),
        ("quality spectral availability", True),
        ("quality total power", True),
        ("quality periodicity floor", True),
    ],
)
def test_only_an_availability_tie_waives_an_estimate_absent_on_one_side(
    tie: str, accepted: bool
) -> None:
    packets = recorded_calls().packets[VALID_BIN_STREAM]
    ties: list[set[str]] = [set() for _ in packets]
    ties[VALID_BIN_PACKET] = {tie}
    assert _accepts(packets, VALID_BIN_PACKET, "quality", UNAVAILABLE, ties) is accepted
    # With both estimates present, the same tie leaves the periodicity to the reference.
    assert not _accepts(packets, VALID_BIN_PACKET, "quality", ("periodicity", 0.123), ties)


def _rounding_tie_run(monkeypatch: pytest.MonkeyPatch) -> tuple[list[Any], list[Any], set[str]]:
    """An 80 ms float32 sine whose unrounded F0 lies 3.4e-10 Hz from 220.005, within its
    tau of 1.25e-9: one packet whose only tie is the F0's rounding."""
    t = np.arange(1280) / RATE
    signal = np.asarray(0.25 * np.sin(2 * np.pi * 219.76818495307117 * t), dtype=np.float32)
    config = RealtimeConfig(
        sample_rate_hz=RATE,
        packet_duration_s=0.08,
        enabled_metrics=("levels", "pitch", "rolling_pitch"),
        exercise=exercise_library(150.0, 180.0, 220.0)["constant-pitch"],
    )
    monkeypatch.setattr(analyzer.time, "perf_counter", lambda: 1.0)
    [(expected, text, ties)] = traced_streams(signal, config, lambda: 0.0)
    return expected, json.loads(text), ties


def test_a_real_f0_rounding_tie_matches_the_reference(monkeypatch: pytest.MonkeyPatch) -> None:
    expected, actual, ties = _rounding_tie_run(monkeypatch)
    assert ties == {"analyzer pitch: rounding"}
    assert expected[0]["frame"]["f0_hz"] in (220.0, 220.01)
    compare_stream("rounding tie", expected, actual, [ties], 95.0, Comparison())


ROUNDING_CHANGES = [
    ("frame", "f0_hz", 220.02, True),
    ("exercise", "observed_value", 220.02, True),
    ("exercise", "score", 0.5, True),
    ("frame", "voiced", False, False),
    ("frame", "confidence", "low", False),
    ("rolling", "window_duration_s", 999.0, False),
    ("rolling", "percentage_voiced", 0.5, False),
    ("exercise", "exercise_id", "wrong-exercise", False),
    ("exercise", "timestamp_s", 999.0, False),
    ("exercise", "target_value", 999.0, False),
]


@pytest.mark.parametrize(("section", "key", "value", "accepted"), ROUNDING_CHANGES)
def test_a_rounding_tie_waives_what_reads_the_rounded_f0(
    section: str, key: str, value: Any, accepted: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected, _actual, ties = _rounding_tie_run(monkeypatch)
    assert _accepts(expected, 0, section, (key, value), [ties]) is accepted


@pytest.mark.parametrize(
    ("section", "key", "value", "accepted"),
    [
        ("frame", "voiced", False, True),
        ("frame", "confidence", "low", True),
        ("rolling", "percentage_voiced", 0.5, True),
        ("rolling", "window_duration_s", 999.0, False),
        ("exercise", "exercise_id", "wrong-exercise", False),
        ("exercise", "timestamp_s", 999.0, False),
        ("exercise", "target_value", 999.0, False),
    ],
)
def test_a_pitch_decision_tie_waives_its_results_but_never_the_configuration(
    section: str, key: str, value: Any, accepted: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected, _actual, _ties = _rounding_tie_run(monkeypatch)
    ties = [{"analyzer pitch: confidence threshold"}]
    assert _accepts(expected, 0, section, (key, value), ties) is accepted
