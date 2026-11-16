"""The committed reference packets, and the rules the binding's packets are held to.

``generate_packet_fixtures.py`` writes ``FIXTURE`` from the Python reference. Each
stream holds the reference's packets chunk by chunk, and each tied packet its ties: per
tie kind, the values each field the tie feeds takes when the decision goes the other way
(``tie_alternatives``), or ``None`` where none were computed.

``compare_stream`` holds the binding's packets to the reference's:

- every packet has the reference's keys in the reference's order, at every level, so
  the JSON can be equal; a list of reason codes is a value;
- a field equals the reference's, or differs only by an unrounded transcendental's
  rounding: ``rms_dbfs`` and ``peak_dbfs`` by 20 * 2 ulp(log10 x) + ulp(dBFS)
  (``test_levels_parity.py``), a cents ``error`` by tau = 8u |error| and ``score`` by
  tau / (2 tol) + 4u (``test_exercise_scoring_parity.py``);
- otherwise the field takes one of the values a tie in its own packet gives it (or such
  a value within the same rounding); a tie whose alternatives were not computed fails
  wherever it appears;
- otherwise, where a tie of an earlier packet carries the field (the analyzer's pitch
  state, the accumulators), the difference is a flip, counted per field; the tests
  require none;
- any other difference fails.
"""

from __future__ import annotations

import json
import lzma
import math
from collections import Counter
from dataclasses import dataclass, field
from functools import cache
from typing import Any

from tests.test_rust_core.replay import REPO

FIXTURE = REPO / "tests/fixtures/rust_core/analyzer_packets.json.xz"
U = 2.0**-53


@cache
def packet_fixtures() -> dict[str, Any]:
    return json.loads(lzma.decompress(FIXTURE.read_bytes()))


@dataclass
class Comparison:
    packets: int = 0
    byte_equal_chunks: int = 0
    within_rounding: Counter[str] = field(default_factory=Counter)
    # Per field, the packets where it took a value a tie in that packet gives it.
    tied_differing: Counter[str] = field(default_factory=Counter)
    # Per tie kind, the packets it marks.
    ties: Counter[str] = field(default_factory=Counter)
    # Per tie kind, the fields that took one of its alternatives.
    alternatives_used: Counter[str] = field(default_factory=Counter)
    # Per field, the packets after a state-carrying tie that differ there.
    flips: Counter[str] = field(default_factory=Counter)


def stream_ties(entry: dict[str, Any], packets: int) -> list[list[dict[str, Any]]]:
    """A fixture stream's ties, per packet."""
    return [entry["ties"].get(str(index), []) for index in range(packets)]


def take(
    comparison: Comparison, text: str, reference: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """The binding's packets; their text when they equal the reference's."""
    packets = json.loads(text)
    if packets and packets == reference:
        assert text == json.dumps(reference, allow_nan=False)
        comparison.byte_equal_chunks += 1
    return packets


def _within_rounding(
    section: str, key: str, expected: dict[str, Any], other: Any, tolerance: float
) -> bool:
    """Whether ``other`` differs from ``expected[section][key]`` only by an unrounded
    transcendental's rounding."""
    value = expected[section][key]
    if not isinstance(value, float) or not isinstance(other, float):
        return False
    if section == "frame" and key in ("rms_dbfs", "peak_dbfs"):
        amplitude = expected["input"]["rms" if key == "rms_dbfs" else "peak"]
        bound = 20 * 2 * math.ulp(math.log10(amplitude)) + math.ulp(value)
        return abs(other - value) <= bound
    score = expected["exercise"]
    if section != "exercise" or score["error_unit"] != "cents" or score["error"] is None:
        return False
    tau = 8 * U * abs(score["error"])
    if key == "error":
        return abs(other - value) <= tau
    return key == "score" and abs(other - value) <= tau / (2 * tolerance) + 4 * U


def _keys(value: Any) -> Any:
    """Every object's keys, in order, at every level; a list of scalars is a value."""
    if isinstance(value, dict):
        return [(key, _keys(item)) for key, item in value.items()]
    if isinstance(value, list):
        return [_keys(item) for item in value if isinstance(item, dict | list)]
    return None


def _value(packet: dict[str, Any], name: str) -> Any:
    section, _, key = name.partition(".")
    return packet[section][key] if key else packet[section]


def _with(reference: dict[str, Any], name: str, value: Any) -> dict[str, Any]:
    section, _, key = name.partition(".")
    return {**reference, section: {**reference[section], key: value}}


def _differing(
    reference: dict[str, Any], packet: dict[str, Any], tolerance: float, comparison: Comparison
) -> list[str]:
    """The fields that differ beyond rounding, as "section.key" (or the section)."""
    differing = []
    for section, value in reference.items():
        if not isinstance(value, dict) or not isinstance(packet[section], dict):
            if packet[section] != value:
                differing.append(section)
            continue
        for key in value:
            if packet[section][key] == value[key]:
                continue
            if _within_rounding(section, key, reference, packet[section][key], tolerance):
                comparison.within_rounding[f"{section}.{key}"] += 1
            else:
                differing.append(f"{section}.{key}")
    return differing


def _alternative_kind(
    name: str,
    reference: dict[str, Any],
    packet: dict[str, Any],
    ties: list[dict[str, Any]],
    tolerance: float,
) -> str | None:
    """The kind of a tie in the packet whose alternatives give the field its value."""
    actual = _value(packet, name)
    for tie in ties:
        for value in tie["alternatives"].get(name, []):
            if actual == value:
                return str(tie["kind"])
            section, _, key = name.partition(".")
            if key and _within_rounding(
                section, key, _with(reference, name, value), actual, tolerance
            ):
                return str(tie["kind"])
    return None


def compare_stream(
    name: str,
    expected: list[dict[str, Any]],
    actual: list[dict[str, Any]],
    ties: list[list[dict[str, Any]]],
    carries: dict[str, list[str]],
    tolerance: float,
    comparison: Comparison,
) -> None:
    """Hold ``actual`` to ``expected`` packet by packet, under the module's rules."""
    assert len(actual) == len(expected), name
    carried: set[str] = set()
    for index, (reference, packet) in enumerate(zip(expected, actual, strict=True)):
        assert _keys(packet) == _keys(reference), f"{name} packet {index} keys differ"
        own = ties[index]
        comparison.packets += 1
        comparison.ties.update(tie["kind"] for tie in own)
        missing = sorted(tie["kind"] for tie in own if tie["alternatives"] is None)
        assert not missing, f"{name} packet {index}: no alternatives for {missing}"
        later = set(carried)
        carried.update(item for tie in own for item in carries[tie["kind"]])
        if packet == reference:
            continue
        for item in _differing(reference, packet, tolerance, comparison):
            kind = _alternative_kind(item, reference, packet, own, tolerance)
            if kind is not None:
                comparison.tied_differing[item] += 1
                comparison.alternatives_used[kind] += 1
                continue
            assert item in later, f"{name} packet {index} differs in {item}"
            comparison.flips[item] += 1
