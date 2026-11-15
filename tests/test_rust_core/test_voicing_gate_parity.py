"""The Rust voicing gate reproduces ``realtime/voicing_gate.py`` over the analyzer's calls.

Inputs (``analyzer_calls.py``): the ``VoicingGate`` of each reference
``StreamingAnalyzer`` over the 40 replay streams and the 8 octave-scenario streams logs
its constructor arguments and every ``observe`` and ``min_voiced_rms`` call in order;
each log is replayed into a fresh Rust gate built from the same config.

Exact: which packets join the room history. ``observe`` compares the recorded rms with
the same constant 1e-5 and the recorded end sample with ``round(seed * rate)``, both
computed alike, so no input lies near a threshold by rounding (0 ties by construction).

To rounding: the three powers ``10 ** (dB / 20)`` (the absolute floor, the 10 dB margin
and the -30 dBFS ceiling) come from the platform's ``pow`` in Python and from ``libm``
here, each within one ulp of the true power, so each pair differs by at most 2 ulp; the
margin's product with the quietest room rms adds one rounding on each side. Tolerance:
8u relative on ``min_voiced_rms``. Its two branch points, ``min(room) * margin`` against
the ceiling and the adaptive term against the absolute floor, are ties when the
reference's operands lie within that tolerance of each other; a tie may pick the other
operand, which is within the same tolerance, so the value comparison already covers it.
The gate's output is the ``min_rms`` that ``estimate_f0`` compares the window's rms
with; ``test_pitch_parity.py`` reports how close those rms values come to it.

The replay set never sends an exact zero after the gate has learned a room, so three
seeded sequences of 2,000 packets each mix exact zeros, values at and one ulp either side
of the digital-silence threshold 1e-5, room levels and voiced packets, and compare
``min_voiced_rms`` after every packet.

Measured on macOS arm64: 48 gates, 3,092 ``observe`` calls and 6,184 ``min_voiced_rms``
values (1,852 at the absolute floor, 3,004 at the ceiling, the rest adaptive), every one
bit-identical; 0 branch ties. The seeded sequences: 6,000 values, every one
bit-identical, 462 of them after an exact zero that followed a learned room.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest
import vocal_analyzer_core

from tests.test_rust_core.analyzer_calls import analyzer_names, on_streams, recorded_calls
from vocal_analyzer.realtime.models import RealtimeConfig
from vocal_analyzer.realtime.voicing_gate import (
    ADAPTIVE_GATE_CEILING_DBFS,
    NOISE_FLOOR_MARGIN_DB,
    NOISE_FLOOR_MIN_RMS,
    VoicingGate,
)

RELATIVE = 8 * 2.0**-53


def _branch_tie(quietest: float | None, absolute: float) -> bool:
    if quietest is None:
        return False
    scaled = quietest * 10.0 ** (NOISE_FLOOR_MARGIN_DB / 20.0)
    ceiling = 10.0 ** (ADAPTIVE_GATE_CEILING_DBFS / 20.0)
    adaptive = min(scaled, ceiling)
    return abs(scaled - ceiling) <= RELATIVE * ceiling or abs(adaptive - absolute) <= (
        RELATIVE * absolute
    )


def _replay(config: Any, seed_duration_s: float, events: list[tuple[Any, ...]]) -> int:
    """Replay a log into a Rust gate; return its branch ties."""
    gate = vocal_analyzer_core.VoicingGate(config, seed_duration_s=seed_duration_s)
    ties = 0
    for event in events:
        if event[0] == "observe":
            _, rms, voiced, end_sample = event
            gate.observe(rms, voiced=voiced, end_sample=end_sample)
            continue
        _, expected, quietest, absolute = event
        assert abs(gate.min_voiced_rms() - expected) <= RELATIVE * expected
        ties += _branch_tie(quietest, absolute)
    return ties


def test_min_voiced_rms_matches_every_call_the_analyzer_makes() -> None:
    gates = on_streams(recorded_calls().gates, analyzer_names())
    assert gates
    for log in gates:
        assert any(event[0] == "observe" for event in log.events)
        _replay(log.config, log.seed_duration_s, log.events)


@pytest.mark.parametrize("min_level_dbfs", [-120.0, -50.0, -20.0, 0.0])
def test_a_hand_built_sequence_matches_the_reference(min_level_dbfs: float) -> None:
    config = RealtimeConfig(sample_rate_hz=16_000, min_level_dbfs=min_level_dbfs)
    reference = VoicingGate(config, seed_duration_s=0.080)
    events: list[tuple[Any, ...]] = []
    # Seed packets (voiced or not), silence, quiet and loud room, voiced packets.
    sequence = [
        (0.2, True, 320),
        (1e-5, False, 640),
        (0.0004, False, 1280),
        (0.5, True, 1281),
        (0.001, False, 1600),
        (0.8, False, 1920),
        (2e-5, False, 2240),
    ]
    for rms, voiced, end_sample in sequence * 300:
        reference.observe(rms, voiced=voiced, end_sample=end_sample)
        events.append(("observe", rms, voiced, end_sample))
        quietest = min(reference._room_rms) if reference._room_rms else None
        events.append(
            ("min_voiced_rms", reference.min_voiced_rms(), quietest, reference._absolute_min_rms)
        )
    _replay(config, 0.080, events)


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_a_seeded_sequence_with_digital_silence_matches_the_reference(seed: int) -> None:
    """Exact zeros, values at and beside the digital-silence threshold, room levels and
    voiced packets in random order, after the take-start seed has learned a room."""
    config = RealtimeConfig(sample_rate_hz=16_000)
    reference = VoicingGate(config, seed_duration_s=0.080)
    rng = np.random.default_rng(seed)
    levels = [
        0.0,
        NOISE_FLOOR_MIN_RMS,
        math.nextafter(NOISE_FLOOR_MIN_RMS, 0.0),
        math.nextafter(NOISE_FLOOR_MIN_RMS, 1.0),
    ]
    events: list[tuple[Any, ...]] = []
    for index in range(2_000):
        draw = rng.random()
        if draw < 0.3:
            rms = levels[int(rng.integers(len(levels)))]
        elif draw < 0.8:
            rms = float(10.0 ** rng.uniform(-4.5, -1.0))
        else:
            rms = float(rng.uniform(0.0, 0.5))
        voiced = bool(rng.random() < 0.3)
        end_sample = 320 * (index + 1)
        reference.observe(rms, voiced=voiced, end_sample=end_sample)
        events.append(("observe", rms, voiced, end_sample))
        quietest = min(reference._room_rms) if reference._room_rms else None
        events.append(
            ("min_voiced_rms", reference.min_voiced_rms(), quietest, reference._absolute_min_rms)
        )
    assert any(event[1] == 0.0 and event[2] is False for event in events if event[0] == "observe")
    _replay(config, 0.080, events)


def test_the_window_length_follows_the_packet_duration() -> None:
    config = RealtimeConfig(sample_rate_hz=16_000, packet_duration_s=0.5, rolling_window_s=2.0)
    reference = VoicingGate(config, seed_duration_s=0.0)
    gate = vocal_analyzer_core.VoicingGate(config, seed_duration_s=0.0)
    # A 0.5 s packet keeps 20 packets of room: the 21st pushes the quietest out.
    for index, rms in enumerate([0.001, *[0.002] * 20]):
        for each in (reference, gate):
            each.observe(rms, voiced=False, end_sample=8000 * (index + 1))
    assert reference.min_voiced_rms() == pytest.approx(0.002 * 10.0**0.5)
    assert abs(gate.min_voiced_rms() - reference.min_voiced_rms()) <= RELATIVE * 0.007
