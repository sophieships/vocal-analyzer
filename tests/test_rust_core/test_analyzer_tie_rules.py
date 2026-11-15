"""``test_analyzer_parity.py``'s comparator waives a tie's fields and no others.

Each case takes the reference's packets, changes one field the way a port error would,
and holds the result to the reference under the comparator's rules with the ties the
recorder marks there: a field the tie feeds (``analyzer_feeds.FEEDS``) is accepted,
any other is rejected.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest

from tests.test_rust_core.analyzer_calls import recorded_calls
from tests.test_rust_core.test_analyzer_parity import Comparison, compare_stream, packet_ties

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
