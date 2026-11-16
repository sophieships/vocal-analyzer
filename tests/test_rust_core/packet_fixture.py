"""The committed reference packets, and the rules the binding's packets are held to.

``generate_packet_fixtures.py`` writes ``FIXTURE`` from the Python reference. Each
stream holds the reference's packets chunk by chunk, and each tied packet its ties: per
tie kind, its outcomes other than the reference's, each a ``{"section.key": value}`` map
of every field that differs from the reference's packet when the decision goes that way
(``tie_alternatives``), or ``None`` where none were computed.

``compare_stream`` holds the binding's packets to the reference's:

- every packet has the reference's keys in the reference's order, at every level, so
  the JSON can be equal; a list of reason codes is a value;
- a field equals the reference's, or differs only by an unrounded transcendental's
  rounding: ``rms_dbfs`` and ``peak_dbfs`` by 20 * 2 ulp(log10 x) + ulp(dBFS)
  (``test_levels_parity.py``), a cents ``error`` by tau = 8u |error| and ``score`` by
  tau / (2 tol) + 4u (``test_exercise_scoring_parity.py``);
- a tie whose outcomes were not computed fails wherever it appears;
- a packet that differs beyond rounding passes if one choice explains it: for each tie
  in the packet, the reference's outcome or one of its recorded outcomes, applied
  together. No two chosen outcomes may set the same field (the generator records the
  joint outcomes of ties that can, on one of them). A field a chosen outcome sets must
  equal its value, or be within the rounding above around it, and every other field
  must match the reference as above;
- otherwise, under the choice that leaves fewest fields unexplained, a field a tie of an
  earlier packet carries (the analyzer's pitch state, the accumulators) is a flip,
  counted per field; the tests require none;
- any other difference fails.
"""

from __future__ import annotations

import json
import lzma
import math
from collections import Counter
from dataclasses import dataclass, field
from functools import cache
from itertools import product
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
    # Per tie kind, the fields that took a value of one of its outcomes.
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


def _with(reference: dict[str, Any], outcome: dict[str, Any]) -> dict[str, Any]:
    """``reference`` with the fields ``outcome`` sets taking its values."""
    packet = {**reference}
    for name, value in outcome.items():
        section, _, key = name.partition(".")
        packet[section] = {**packet[section], key: value} if key else value
    return packet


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


def _matches(name: str, expected: dict[str, Any], packet: dict[str, Any], tolerance: float) -> bool:
    """Whether the field equals ``expected``'s, or is within its rounding bound of it."""
    actual = _value(packet, name)
    if actual == _value(expected, name):
        return True
    section, _, key = name.partition(".")
    return bool(key) and _within_rounding(section, key, expected, actual, tolerance)


def _explain(
    differing: list[str],
    reference: dict[str, Any],
    packet: dict[str, Any],
    ties: list[dict[str, Any]],
    tolerance: float,
) -> tuple[list[str], dict[str, str]]:
    """The choice of one outcome per tie (the reference's or a recorded one) that leaves
    fewest fields unexplained: those fields, in packet order, and the tie kind whose
    outcome explains each other differing field."""
    options = [[None, *tie["alternatives"]] for tie in ties]
    best: tuple[list[str], dict[str, str]] | None = None
    for choice in product(*options):
        chosen: dict[str, list[str]] = {}
        for tie, outcome in zip(ties, choice, strict=True):
            for name in outcome or {}:
                chosen.setdefault(name, []).append(tie["kind"])
        if any(len(kinds) > 1 for kinds in chosen.values()):
            continue
        expected = _with(reference, {k: v for o in choice for k, v in (o or {}).items()})
        names = differing + [name for name in chosen if name not in differing]
        unexplained = [name for name in names if not _matches(name, expected, packet, tolerance)]
        if best is None or len(unexplained) < len(best[0]):
            explained = {
                name: chosen[name][0]
                for name in differing
                if name in chosen and name not in unexplained
            }
            best = (unexplained, explained)
            if not unexplained:
                break
    assert best is not None
    return best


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
        differing = _differing(reference, packet, tolerance, comparison)
        if not differing:
            continue
        unexplained, explained = _explain(differing, reference, packet, own, tolerance)
        for item, kind in explained.items():
            comparison.tied_differing[item] += 1
            comparison.alternatives_used[kind] += 1
        for item in unexplained:
            assert item in later, f"{name} packet {index} differs in {item}"
            comparison.flips[item] += 1
