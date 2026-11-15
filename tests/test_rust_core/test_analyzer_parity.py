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
  recorded run, so nothing in them may tie;
- stereo through ``accept_pcm_json`` against ``BrowserRealtimeSession``, over the 20 ms
  streams with the recorded run's settings: a second channel
  at half the first's amplitude, the queue metadata cycling through backpressure and
  drops.

Fields that are unrounded transcendentals differ by their rounding, as the part tests
bound them: ``rms_dbfs`` and ``peak_dbfs`` by 20 * 2 ulp(log10 x) + ulp(dBFS)
(``test_levels_parity.py``), a cents ``error`` by tau = 8u |error| and ``score`` by
tau / (2 tol) + 4u (``test_exercise_scoring_parity.py``). Every other field is exact,
except in a packet where the recorder marks an unsettled tie: a tied decision of any
``estimate_f0`` call (``pitch_trace``), the analyzer's own confidence comparisons with
0.75, 0.70 and 0.40 within that call's tau, the sibilant voicing veto's periodicity, the
lower-octave support, any live-quality tie (``quality_trace``), a sibilant frame's view,
verdict, zero-bin or peak tie, a resonance row's voicing or formant tie, and a cents score within
tau of its tolerance. A quality or score tie lets only the fields it decides differ in
its own packet, since neither keeps state. Any other tie lets its packet differ in any
field; a difference in a later packet means the tie flipped a state, and that stream's
packets from the tie on are left out and counted. The rolling stats' label thresholds on
mean confidences have no trace here; a flip there fails the test. The stereo signals are
not the recorded ones, so that case allows no tie.

Measured on macOS arm64, one run (the comparison is deterministic):

| case | packets | beyond rounding, untied | flipped | within rounding |
| --- | --- | --- | --- | --- |
| recorded run | 4,192 | 0 | 0 | 13 rms_dbfs, 5 peak_dbfs, 34 error, 2 score |
| resonance off | 4,192 | 0 | 0 | 13 rms_dbfs, 5 peak_dbfs |
| 0.5 s packets | 174 | 0 | 0 | none |
| 1.0 s packets | 94 | 0 | 0 | none |
| each of the 9 exercises | 1,380 | 0 | 0 | 0-19 error, 0-5 score, 1 peak_dbfs |
| stereo | 2,760 | 0 | 0 | 10 rms_dbfs, 3 peak_dbfs, 30 error, 2 score |

The recorded run marks 970 packets with a quality slope rounding tie, 141 with a quality
valid-bins tie and 103 with a sibilant frame tie, and no other tie. One tied packet
differs: sine-220-48000-awkward packet 9, whose spectral slope rounds to -16.934 in the
reference and -16.935 here, a slope rounding tie (``test_quality_parity.py``); it differs
in the recorded run and with resonance off.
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
from vocal_analyzer.realtime.browser import BrowserRealtimeSession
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
    tied_differing: Counter[str] = field(default_factory=Counter)
    ties: Counter[str] = field(default_factory=Counter)
    flipped_packets: int = 0


def _slices(recording: Recording, stream: str) -> list[dict[str, range]]:
    bounds = recording.packet_bounds[stream]
    return [
        {name: range(start[name], stop[name]) for name in start}
        for start, stop in itertools.pairwise(bounds)
    ]


def packet_ties(recording: Recording, stream: str) -> list[set[str]]:
    """Per packet of ``stream``, the decisions the recorder marks as unsettled."""
    result = []
    for calls in _slices(recording, stream):
        ties: set[str] = set()
        for index in calls["estimates"]:
            call = recording.estimates[index]
            ties.update(f"{call.site} {decision}" for decision in call.trace.unsettled)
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


QUALITY_FIELDS = (
    "confidence",
    "reasons",
    "periodicity",
    "brightness",
    "spectral_slope_db_per_octave",
)
# Ties that can change only these fields of their own packet: quality and scoring keep no
# state, so they cannot reach later packets.
LOCAL_TIES = {
    "quality slope rounding": ("quality", ("spectral_slope_db_per_octave",)),
    "quality valid bins": ("quality", QUALITY_FIELDS),
    "quality total power": ("quality", QUALITY_FIELDS),
    "quality brightness rounding": ("quality", ("brightness",)),
    "quality periodicity rounding": ("quality", ("periodicity",)),
    "quality confidence label": ("quality", ("confidence",)),
    "quality pitch lag": ("quality", QUALITY_FIELDS),
    "quality periodicity floor": ("quality", QUALITY_FIELDS),
    "quality level gate": ("quality", QUALITY_FIELDS),
    "exercise within target": ("exercise", ("within_target", "score", "reasons", "reason")),
}


def _score_tie(packet: dict[str, Any], tolerance: float) -> bool:
    score = packet["exercise"]
    if score is None or score["error_unit"] != "cents" or score["error"] is None:
        return False
    return abs(abs(score["error"]) - tolerance) <= 8 * U * abs(score["error"])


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
    """Hold ``actual`` to ``expected`` packet by packet, under the module's rules."""
    assert len(actual) == len(expected), name
    state_tie_at = None
    for index, (reference, packet) in enumerate(zip(expected, actual, strict=True)):
        tied = set(ties[index])
        if _score_tie(reference, tolerance):
            tied.add("exercise within target")
        comparison.ties.update(tied)
        comparison.packets += 1
        if tied - LOCAL_TIES.keys():
            state_tie_at = index
        if packet == reference:
            continue
        local = {
            f"{section}.{key}"
            for tie in tied & LOCAL_TIES.keys()
            for key in LOCAL_TIES[tie][1]
            for section in [LOCAL_TIES[tie][0]]
        }
        differing = _differing(reference, packet, tolerance, comparison)
        comparison.tied_differing.update(item for item in differing if item in local)
        unexplained = [item for item in differing if item not in local]
        if not unexplained:
            continue
        assert state_tie_at is not None, f"{name} packet {index} differs in {unexplained}"
        if state_tie_at < index:
            comparison.flipped_packets += len(expected) - state_tie_at
            return
        comparison.tied_differing.update(unexplained)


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
    assert comparison.flipped_packets == 0


def _meta(index: int, timestamp_s: float) -> str:
    return json.dumps(
        {
            "timestamp_s": timestamp_s,
            "queue_depth": index % 3,
            "dropped_packets": index // 3 % 2,
            "dropped_samples": index % 5 * 160,
        }
    )


def _stereo(chunk: np.ndarray) -> bytes:
    left = np.asarray(chunk, dtype=np.float32)
    frames = np.stack([left, left * np.float32(0.5)], axis=1)
    return frames.astype("<f4").tobytes()


def test_stereo_pcm_matches_the_browser_session(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(analyzer.time, "perf_counter", lambda: 1.0)
    comparison = Comparison()
    for stream in [stream for stream in STREAMS if stream.name.endswith("-20ms")]:
        config = run_config(stream.sample_rate_hz).to_dict() | {"channel_count": 2}
        reference = BrowserRealtimeSession(config)
        rust = vocal_analyzer_core.StreamingAnalyzer(json.dumps(config), clock=lambda: 0.0)
        expected, actual = [], []
        chunks = zip(stream.chunks(), chunk_timestamps(stream), strict=True)
        for index, (chunk, timestamp_s) in enumerate(chunks):
            pcm, meta = _stereo(chunk), _meta(index, timestamp_s)
            packets = json.loads(reference.accept_pcm_json(pcm, meta))
            actual.extend(_take(comparison, rust.accept_pcm_json(pcm, meta), packets))
            expected.extend(packets)
        exercise = reference.config.exercise
        assert exercise is not None
        tolerance = exercise.tolerance
        compare_stream(stream.name, expected, actual, _untied(stream.name), tolerance, comparison)
    print("stereo", comparison)
    assert comparison.byte_equal_chunks > 0
    assert {"queue_backpressure", "dropped_packets"} <= {
        reason for packet in expected for reason in packet["status"]["reasons"]
    }
