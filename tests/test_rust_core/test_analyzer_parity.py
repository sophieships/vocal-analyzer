"""The Rust analyzer's packets reproduce ``StreamingAnalyzer`` and ``BrowserRealtimeSession``.

Each case runs the reference and the binding's ``StreamingAnalyzer`` over the same
chunks and compares every packet, field by field, and as JSON text: with both latency
clocks fixed (``time.perf_counter`` patched to a constant, the binding's ``clock`` to
``0.0``), a chunk whose packets agree must give the text ``json.dumps(..., allow_nan=
False)`` gives, byte for byte.

Cases:

- the recorded run (``analyzer_calls.py``): all 50 live streams, every metric and the
  constant-pitch exercise, at 48 and 44.1 kHz, in 20 ms and awkward chunks;
- each exercise of the catalog, and resonance off (the default metrics), on the same
  streams: the exercise only scores, and resonance never feeds back, so every estimator
  sees the recorded run's inputs and the recorded ties apply packet for packet;
- packets of 0.5 s (2 s window) and of 1.0 s (1 s window), which share no calls with the
  recorded run, so nothing in them may tie.

``test_analyzer_edge_parity.py`` adds stereo through ``accept_pcm_json`` under these
rules.

Fields that are unrounded transcendentals differ by their rounding, as the part tests
bound them: ``rms_dbfs`` and ``peak_dbfs`` by 20 * 2 ulp(log10 x) + ulp(dBFS)
(``test_levels_parity.py``), a cents ``error`` by tau = 8u |error| and ``score`` by
tau / (2 tol) + 4u (``test_exercise_scoring_parity.py``). Every other field is exact,
except where the recorder marks an unsettled tie: a tied decision of any ``estimate_f0``
call (``pitch_trace``), the analyzer's own confidence comparisons with 0.75, 0.70 and
0.40 within that call's tau, the sibilant voicing veto's periodicity, the lower-octave
support, any live-quality tie (``quality_trace``), a sibilant frame's view, verdict,
zero-bin or peak tie, a resonance row's voicing or formant tie, and a cents score within
tau of its tolerance.

A tie waives only the published fields its decision feeds, in its own packet; ``FEEDS``
maps each decision to them once. The analyzer's pitch decisions feed the frame's pitch
fields, the rolling stats, the sibilants, the resonance (through the voicing gate's
level) and a pitch score; the confidence labels feed ``frame.confidence``; quality ties
the quality fields they decide; sibilant ties the sibilants; resonance ties the
resonance and a dispersion score; a score tie the score. Decisions that carry state (the
analyzer's pitch through the prior, the timers, the anchors and the gate; the sibilant
and resonance accumulators) may make later packets differ in the same fields: each such
difference is a flip, counted per field, and the test requires none. Every packet must
have the reference's keys in its order, at every level, tie or not, so the JSON can be
equal. The rolling stats' label thresholds on mean confidences have no trace here; a
flip there fails the test.

Measured on macOS arm64, one run (the comparison is deterministic):

| case | packets | beyond rounding, unwaived | flips | within rounding |
| --- | --- | --- | --- | --- |
| recorded run | 4,192 | 0 | 0 | 13 rms_dbfs, 5 peak_dbfs, 34 error, 2 score |
| resonance off | 4,192 | 0 | 0 | 13 rms_dbfs, 5 peak_dbfs |
| 0.5 s packets | 174 | 0 | 0 | none |
| 1.0 s packets | 94 | 0 | 0 | none |
| each of the 9 exercises | 1,380 | 0 | 0 | 0-19 error, 0-5 score, 1 peak_dbfs |

The recorded run marks 970 packets with a quality slope rounding tie, 141 with a quality
valid-bins tie and 103 with a sibilant frame tie, and no other tie. One tied packet
differs, in its one waived field: sine-220-48000-awkward packet 9, whose spectral slope
rounds to -16.934 in the reference and -16.935 here, a slope rounding tie
(``test_quality_parity.py``); it differs in the recorded run and with resonance off.
"""

from __future__ import annotations

import itertools
import json
import math
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pytest
import vocal_analyzer_core

from tests.test_rust_core.analyzer_calls import (
    ENABLED_METRICS,
    Recording,
    exercise_library,
    live_streams,
    recorded_calls,
    run_config,
)
from tests.test_rust_core.foundation_frames import chunk_timestamps
from tests.test_rust_core.replay import ReplayStream
from vocal_analyzer.realtime import analyzer
from vocal_analyzer.realtime.models import RealtimeConfig

U = 2.0**-53
CONFIDENCE_THRESHOLDS = {
    0.75: "standalone confidence",
    0.70: "high confidence label",
    0.40: "moderate confidence label",
}
STREAMS = live_streams()


@dataclass
class Comparison:
    packets: int = 0
    byte_equal_chunks: int = 0
    within_rounding: Counter[str] = field(default_factory=Counter)
    # Per field, the packets where a tie in that packet waived a difference.
    tied_differing: Counter[str] = field(default_factory=Counter)
    ties: Counter[str] = field(default_factory=Counter)
    # Per field, the packets after a state-carrying tie that differ there.
    flips: Counter[str] = field(default_factory=Counter)


def _slices(recording: Recording, stream: str) -> list[dict[str, range]]:
    bounds = recording.packet_bounds[stream]
    return [
        {name: range(start[name], stop[name]) for name in start}
        for start, stop in itertools.pairwise(bounds)
    ]


def packet_ties(recording: Recording, stream: str) -> list[set[str]]:
    """Per packet of ``stream``, the decisions the recorder marks as unsettled.

    Each is named "<kind>" or "<kind>: <decision>", the kind being a key of ``FEEDS``.
    """
    result = []
    for calls in _slices(recording, stream):
        ties: set[str] = set()
        for index in calls["estimates"]:
            call = recording.estimates[index]
            ties.update(f"{call.site} pitch: {decision}" for decision in call.trace.unsettled)
            result_ = call.trace.result
            if call.site == "analyzer" and result_.voiced:
                for threshold, name in CONFIDENCE_THRESHOLDS.items():
                    if abs(result_.confidence - threshold) <= call.trace.tolerance:
                        ties.add(name)
        if any(recording.periodicity[i].trace.threshold_tie for i in calls["periodicity"]):
            ties.add("frame periodicity")
        if any(recording.lower_octave[i].trace.unsettled for i in calls["lower_octave"]):
            ties.add("lower-octave support")
        for index in calls["quality"]:
            counts = recording.quality[index].trace.ties
            ties.update(f"quality {tie}" for tie, count in counts.items() if count)
        for index in calls["sibilant_frames"]:
            frame = recording.sibilants.frames[index]
            decision = frame.decision
            verdict = decision is not None and (decision.verdict_tie or decision.zero_bin_ties)
            if frame.view_tied or verdict or frame.peak_ties:
                ties.add("sibilant frame")
        for index in calls["resonance_rows"]:
            row = recording.resonance.rows[index]
            if row.pitch_unsettled:
                ties.add("resonance row voicing")
            if row.formant_call is not None:
                trace = recording.resonance.formant_calls[row.formant_call].trace
                if sum(trace.ties.values()) or any(trace.verdict_ties):
                    ties.add("resonance row formants")
        result.append(ties)
    return result


def _within_rounding(
    section: str, key: str, expected: dict[str, Any], actual: dict[str, Any], tolerance: float
) -> bool:
    """Whether one field differs only by an unrounded transcendental's rounding."""
    value, other = expected[section][key], actual[section][key]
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


# The published fields each tied decision feeds: in its own packet, and (for a decision
# that carries state) in later packets of its stream. "section.*" is every field of the
# section, or the section itself where it is null; "exercise.*" with a metric applies
# only to an exercise scored on that metric, the only input of the score each one feeds.
QUALITY = tuple(
    f"quality.{key}"
    for key in ("periodicity", "brightness", "spectral_slope_db_per_octave", "confidence")
)
# The analyzer's estimate sets the frame's pitch, which the rolling stats, the sibilant
# voicing veto and a pitch score read, and its voicing reaches the gate, whose
# min_voiced_rms the resonance rows read in the same packet. Its state (the prior, the
# override and conflict timers, the trusted anchors, the gate and every accumulator the
# pitch feeds) carries all of that into later packets.
PITCH = (
    *(f"frame.{key}" for key in ("voiced", "confidence", "reasons", "f0_hz")),
    "rolling.*",
    "sibilants.*",
    "resonance.*",
    "exercise.* pitch_hz",
)
SIBILANTS = ("sibilants.*",)
RESONANCE = ("resonance.*", "exercise.* formant_dispersion_hz")
FEEDS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "analyzer pitch": (PITCH, PITCH),
    "standalone confidence": (PITCH, PITCH),
    "lower-octave support": (PITCH, PITCH),
    "high confidence label": (("frame.confidence",), ()),
    "moderate confidence label": (("frame.confidence",), ()),
    "frame periodicity": (SIBILANTS, SIBILANTS),
    "sibilant frame": (SIBILANTS, SIBILANTS),
    "quality pitch": ((*QUALITY, "quality.reasons"), ()),
    "quality pitch lag": ((*QUALITY, "quality.reasons"), ()),
    "quality periodicity floor": ((*QUALITY, "quality.reasons"), ()),
    "quality level gate": ((*QUALITY, "quality.reasons"), ()),
    "quality slope rounding": (("quality.spectral_slope_db_per_octave",), ()),
    "quality valid bins": ((*QUALITY, "quality.reasons"), ()),
    "quality total power": ((*QUALITY, "quality.reasons"), ()),
    "quality brightness rounding": (("quality.brightness",), ()),
    "quality periodicity rounding": (("quality.periodicity",), ()),
    "quality confidence label": (("quality.confidence",), ()),
    "resonance pitch": (RESONANCE, RESONANCE),
    "formant_peaks pitch": (RESONANCE, RESONANCE),
    "resonance row voicing": (RESONANCE, RESONANCE),
    "resonance row formants": (RESONANCE, RESONANCE),
    "exercise within target": (
        tuple(f"exercise.{key}" for key in ("within_target", "score", "reasons", "reason")),
        (),
    ),
}


def _fed(patterns: Iterable[str], reference: dict[str, Any]) -> set[str]:
    """The patterns that apply to ``reference``, without their metric."""
    score = reference.get("exercise")
    metric = score["metric"] if isinstance(score, dict) else None
    fed = set()
    for pattern in patterns:
        field_, _, scored_on = pattern.partition(" ")
        if not scored_on or scored_on == metric:
            fed.add(field_)
    return fed


def _matches(item: str, patterns: set[str]) -> bool:
    section = item.split(".")[0]
    return item in patterns or f"{section}.*" in patterns


def _score_tie(packet: dict[str, Any], tolerance: float) -> bool:
    score = packet["exercise"]
    if score is None or score["error_unit"] != "cents" or score["error"] is None:
        return False
    return abs(abs(score["error"]) - tolerance) <= 8 * U * abs(score["error"])


def _keys(value: Any) -> Any:
    """Every object's keys, in order, at every level."""
    if isinstance(value, dict):
        return [(key, _keys(item)) for key, item in value.items()]
    if isinstance(value, list):
        return [_keys(item) for item in value]
    return None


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
            if _within_rounding(section, key, reference, packet, tolerance):
                comparison.within_rounding[f"{section}.{key}"] += 1
            else:
                differing.append(f"{section}.{key}")
    return differing


def compare_stream(
    name: str,
    expected: list[dict[str, Any]],
    actual: list[dict[str, Any]],
    ties: list[set[str]],
    tolerance: float,
    comparison: Comparison,
) -> None:
    """Hold ``actual`` to ``expected`` packet by packet, under the module's rules.

    Every packet must have the reference's keys in the reference's order. A field may
    differ beyond rounding only where ``FEEDS`` lets one of its packet's ties reach it,
    or a state-carrying tie in an earlier packet; the latter is a flip, and counted.
    """
    assert len(actual) == len(expected), name
    carried: set[str] = set()
    for index, (reference, packet) in enumerate(zip(expected, actual, strict=True)):
        assert _keys(packet) == _keys(reference), f"{name} packet {index} keys differ"
        tied = set(ties[index])
        if _score_tie(reference, tolerance):
            tied.add("exercise within target")
        comparison.ties.update(tied)
        comparison.packets += 1
        kinds = {tie.split(":")[0] for tie in tied}
        own = _fed((field_ for kind in kinds for field_ in FEEDS[kind][0]), reference)
        later = _fed(carried, reference)
        carried.update(field_ for kind in kinds for field_ in FEEDS[kind][1])
        if packet == reference:
            continue
        differing = _differing(reference, packet, tolerance, comparison)
        flipped = [item for item in differing if not _matches(item, own)]
        comparison.tied_differing.update(item for item in differing if _matches(item, own))
        unexplained = [item for item in flipped if not _matches(item, later)]
        assert not unexplained, f"{name} packet {index} differs in {unexplained}"
        comparison.flips.update(flipped)


def _reference_chunks(
    stream: ReplayStream, config: RealtimeConfig
) -> Iterator[tuple[np.ndarray, float, list[dict[str, Any]]]]:
    """Each chunk, its timestamp and the reference's packets, with a fixed clock."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(analyzer.time, "perf_counter", lambda: 1.0)
        live = analyzer.StreamingAnalyzer(config)
        for chunk, timestamp_s in zip(stream.chunks(), chunk_timestamps(stream), strict=True):
            packets = live.accept_samples(
                chunk, sample_rate_hz=stream.sample_rate_hz, timestamp_s=timestamp_s
            )
            yield chunk, timestamp_s, [packet.to_dict() for packet in packets]


def _take(
    comparison: Comparison, text: str, reference: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """The binding's packets; their text when they equal the reference's."""
    packets = json.loads(text)
    if packets and packets == reference:
        assert text == json.dumps(reference, allow_nan=False)
        comparison.byte_equal_chunks += 1
    return packets


def _compare_case(
    streams: Iterable[ReplayStream],
    config_for: Callable[[int], RealtimeConfig],
    ties_for: Callable[[str], list[set[str]]],
) -> Comparison:
    comparison = Comparison()
    for stream in streams:
        config = config_for(stream.sample_rate_hz)
        rust = vocal_analyzer_core.StreamingAnalyzer(
            json.dumps(config.to_dict()), clock=lambda: 0.0
        )
        expected, actual = [], []
        for chunk, timestamp_s, reference in _reference_chunks(stream, config):
            text = rust.accept_samples(
                chunk, sample_rate_hz=stream.sample_rate_hz, timestamp_s=timestamp_s
            )
            actual.extend(_take(comparison, text, reference))
            expected.extend(reference)
        tolerance = config.exercise.tolerance if config.exercise is not None else 1.0
        compare_stream(stream.name, expected, actual, ties_for(stream.name), tolerance, comparison)
    return comparison


def _recorded_ties(name: str) -> list[set[str]]:
    return packet_ties(recorded_calls(), name)


def _untied(name: str) -> list[set[str]]:
    return [set() for _ in range(10_000)]


def _metrics_config(**changes: Any) -> Callable[[int], RealtimeConfig]:
    def config_for(rate: int) -> RealtimeConfig:
        return RealtimeConfig(sample_rate_hz=rate, enabled_metrics=ENABLED_METRICS, **changes)

    return config_for


TWENTY_MS_48K = [stream for stream in STREAMS if stream.name.endswith("-48000-20ms")]
CASES: dict[str, tuple[list[ReplayStream], Callable[[int], RealtimeConfig], Any]] = {
    "recorded run": (STREAMS, run_config, _recorded_ties),
    "resonance off": (STREAMS, lambda rate: RealtimeConfig(sample_rate_hz=rate), _recorded_ties),
    "0.5 s packets": (STREAMS, _metrics_config(packet_duration_s=0.5), _untied),
    "1.0 s packets": (
        STREAMS,
        _metrics_config(packet_duration_s=1.0, rolling_window_s=1.0),
        _untied,
    ),
    **{
        exercise.id: (TWENTY_MS_48K, _metrics_config(exercise=exercise), _recorded_ties)
        for exercise in exercise_library(150.0, 180.0, 220.0).values()
    },
}


@pytest.mark.parametrize("case", CASES)
def test_packets_match_the_reference(case: str) -> None:
    streams, config_for, ties_for = CASES[case]
    comparison = _compare_case(streams, config_for, ties_for)
    print(case, comparison)
    assert comparison.packets > 0
    assert comparison.byte_equal_chunks > 0
    assert comparison.flips == Counter(), "a state-carrying tie flipped later packets"
