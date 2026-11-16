"""The Rust analyzer reproduces the reference at its edges: stereo, limits, the clock.

- Stereo through ``accept_pcm_json`` against ``BrowserRealtimeSession``, over the 20 ms
  streams with the recorded run's settings: a second channel at half the first's
  amplitude, the queue metadata cycling through backpressure and drops. Measured on
  macOS arm64, one run: 2,760 packets, none differing beyond rounding, within rounding
  10 rms_dbfs, 3 peak_dbfs, 30 error and 2 score.
- Each limit of the analyzer's pitch state at the packet where the reference reaches it,
  on 16 kHz synthetic signals with levels and pitch: the silence that drops the prior
  (more than 0.300 s), the override hold (more than 0.100 s), the spectral conflict
  (more than 1.0 s), the three trusted anchors a moderate frame needs, the context
  margin against the anchors' median, with moderate frames on both sides of 1.4 and
  exactly at 1.4 (238.56 Hz over 170.4 Hz) and 1/1.4 (121.5 Hz over 170.1 Hz), and the
  octave ratios of
  exactly 1.8 and 2.2 at both places they decide, with lower-octave support: where a
  spectral conflict is kept (free F0s of 306.0 and 374.0 Hz against a conflict F0 of
  170.0 Hz) and where an expiring hold starts one (free F0s of 302.67 and 373.89 Hz
  against held F0s of 168.15 and 169.95 Hz). Each case asserts the reference's reading
  where the limit decides, so the case is known to reach it.

  The same margin bounds ``free_agrees_with_lower`` inside a spectral conflict, and no
  signal can decide there: a ratio inside [1/1.4, 1.4] is below 1.8, so the conflict
  clears through "no longer octave related" whichever way the margin compares. Removing
  the margin term from that test leaves every case here and in the parity suite passing.
- The standalone confidence of 0.75 on two float32 constructions: one at
  0.7500000000000001, within its call's tau of 1.15e-12, a counted tie the test asserts
  is marked (the binding's confidence falls below 0.75 there, and its frame reads
  unvoiced); one at 0.7499999999389595, 6.1e-11 below, outside tau, which the reference
  rejects and the binding must too.
- The latency clock, scripted on both sides with differences whose rounding to three
  decimals is observable, two of them exact halves.

The reference's packets and ties are committed (``generate_packet_fixtures.py``), and
the binding's are held to them under ``packet_fixture.compare_stream``, each input
checked against the SHA-256 the fixture records. The ties are those the reference's own
analyzer ``estimate_f0`` calls mark; only the standalone confidence's first case has
one, whose one outcome is the packet of a rerun with that call's confidence one ulp
below 0.75: the binding's frame must match that packet's voicing, confidence, reasons
and F0 together.
"""

from __future__ import annotations

import json
from collections import Counter
from typing import Any

import numpy as np
import pytest
import vocal_analyzer_core

from tests.test_rust_core.packet_fixture import (
    Comparison,
    compare_stream,
    packet_fixtures,
    stream_ties,
    take,
)
from tests.test_rust_core.replay import (
    chunk_timestamps,
    committed_inputs,
    input_sha256,
    live_streams,
)

STREAMS = {stream.name: stream for stream in live_streams()}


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


def test_stereo_pcm_matches_the_browser_session() -> None:
    case = packet_fixtures()["stereo"]
    comparison = Comparison()
    expected: list[dict[str, Any]] = []
    for name, entry in case["streams"].items():
        stream = STREAMS[name]
        assert input_sha256(stream.samples, stream.chunk_sizes) == entry["input_sha256"], name
        config = case["configs"][str(stream.sample_rate_hz)]
        rust = vocal_analyzer_core.StreamingAnalyzer(json.dumps(config), clock=lambda: 0.0)
        packets, actual = [], []
        chunks = zip(stream.chunks(), chunk_timestamps(stream), entry["chunks"], strict=True)
        for index, (chunk, timestamp_s, reference) in enumerate(chunks):
            text = rust.accept_pcm_json(_stereo(chunk), _meta(index, timestamp_s))
            actual.extend(take(comparison, text, reference))
            packets.extend(reference)
        ties = stream_ties(entry, len(packets))
        compare_stream(name, packets, actual, ties, entry["carries"], case["tolerance"], comparison)
        expected.extend(packets)
    print("stereo", comparison)
    assert comparison.byte_equal_chunks > 0
    assert {"queue_backpressure", "dropped_packets"} <= {
        reason for packet in expected for reason in packet["status"]["reasons"]
    }


RATE = 16_000


def _frames(packets: list[dict[str, Any]], *times: float) -> list[tuple[Any, ...]]:
    by_time = {packet["timestamp_s"]: packet["frame"] for packet in packets}
    return [(by_time[t]["f0_hz"], by_time[t]["reasons"]) for t in times]


AMBIGUOUS = ["live_preview", "pitch_ambiguous"]
PLAIN = ["live_preview"]
UNVOICED = ["live_preview", "insufficient_signal"]
# name: (packet duration, packet times, the reference's (f0, reasons) there); the signal
# is the committed input "limit: <name>" (``fixture_signals.py``).
LIMITS: dict[str, tuple[float, tuple[float, ...], list[tuple[Any, ...]]]] = {
    # 0.05 s packets sum to exactly 0.300 s of silence at 0.70 s: the prior survives.
    "silence at the limit": (
        0.05,
        (0.70, 0.75),
        [(None, UNVOICED), (170.07, AMBIGUOUS)],
    ),
    # The hold reaches exactly 0.100 s at 0.60 s and still holds; it releases after.
    "override at the limit": (
        0.05,
        (0.60, 0.65),
        [(170.08, AMBIGUOUS), (340.15, AMBIGUOUS)],
    ),
    # The conflict reaches exactly 1.0 s at 1.5 s and still marks; it clears after.
    "conflict at the limit": (
        0.125,
        (1.5, 1.625),
        [(340.15, AMBIGUOUS), (340.15, PLAIN)],
    ),
    # Two trusted anchors: the breath at 178 Hz stands on its confidence and is dropped.
    "two anchors": (0.04, (0.12,), [(None, UNVOICED)]),
    # Three anchors: the same breath agrees with their median and is accepted.
    "three anchors": (0.04, (0.16,), [(172.38, PLAIN)]),
    # The free F0 is exactly 1.8 and 2.2 times the conflict's 170.0 Hz at 0.875 s: the
    # conflict holds, and the frame stays ambiguous.
    "octave ratio of 1.8": (0.125, (0.875,), [(306.0, AMBIGUOUS)]),
    "octave ratio of 2.2": (0.125, (0.875,), [(374.0, AMBIGUOUS)]),
    # Where the hold releases at 0.65 s, the free F0 is exactly 1.8 times the held 168.15
    # Hz (302.67) and 2.2 times the held 169.95 Hz (373.89): a conflict starts, and the
    # frame is ambiguous with no F0 instead of unvoiced.
    "release ratio of 1.8": (
        0.05,
        (0.60, 0.65),
        [(168.13, AMBIGUOUS), (None, AMBIGUOUS)],
    ),
    "release ratio of 2.2": (
        0.05,
        (0.60, 0.65),
        [(169.95, AMBIGUOUS), (None, AMBIGUOUS)],
    ),
    # Ratios to the anchors' median of 1.3999 at 0.54 s (accepted) and 1.4015 at 0.56 s.
    "context margin": (
        0.02,
        (0.54, 0.56),
        [(238.37, AMBIGUOUS), (None, UNVOICED)],
    ),
    # Moderate breath frames exactly 1.4 times the anchors' median of 170.4 (238.56 at
    # 0.48 s) and 1/1.4 times their median of 170.1 (121.5 at 0.46 s): both accepted.
    "context margin of 1.4": (
        0.02,
        (0.48,),
        [(238.56, PLAIN)],
    ),
    "context margin of 1/1.4": (
        0.02,
        (0.46,),
        [(121.5, PLAIN)],
    ),
}


def compare_edge(name: str, signal: np.ndarray, comparison: Comparison) -> list[dict[str, Any]]:
    """Hold the binding to the committed edge case ``name``, fed ``signal`` in packet-long
    chunks; the reference's packets."""
    case = packet_fixtures()["edges"][name]
    assert input_sha256(signal) == case["input_sha256"], name
    config = case["config"]
    rate = config["sample_rate_hz"]
    hop = round(rate * config["packet_duration_s"])
    rust = vocal_analyzer_core.StreamingAnalyzer(json.dumps(config), clock=lambda: 0.0)
    expected, actual = [], []
    starts = range(0, len(signal), hop)
    for start, reference in zip(starts, case["chunks"], strict=True):
        chunk = signal[start : start + hop]
        text = rust.accept_samples(chunk, sample_rate_hz=rate, timestamp_s=start / rate)
        actual.extend(take(comparison, text, reference))
        expected.extend(reference)
    ties = stream_ties(case, len(expected))
    compare_stream(name, expected, actual, ties, case["carries"], case["tolerance"], comparison)
    return expected


@pytest.mark.parametrize("case", LIMITS)
def test_each_pitch_limit_matches_the_reference_where_it_decides(case: str) -> None:
    _duration, times, readings = LIMITS[case]
    name = f"limit: {case}"
    comparison = Comparison()
    expected = compare_edge(name, committed_inputs()[name], comparison)
    assert _frames(expected, *times) == readings
    assert comparison.ties == Counter()


@pytest.mark.parametrize(
    ("side", "reading", "ties"),
    [
        ("at", (219.49, PLAIN), {"standalone confidence": 1}),
        ("below", (None, UNVOICED), {}),
    ],
)
def test_the_standalone_confidence_matches_the_reference_at_its_threshold(
    side: str, reading: tuple[Any, ...], ties: dict[str, int]
) -> None:
    name = f"standalone: {side}"
    comparison = Comparison()
    expected = compare_edge(name, committed_inputs()[name], comparison)
    assert _frames(expected, 0.0) == [reading]
    assert comparison.ties == Counter(ties)


def test_the_latency_clock_rounds_as_the_reference_does() -> None:
    # Per packet, the binding's clock at its start and end, in ms; the reference ran with
    # perf_counter giving the same times in seconds.
    milliseconds = iter([0.0, 1.2345, 0.0, 0.0625, 0.0, 0.1875, 0.0, 2.0005])
    case = packet_fixtures()["edges"]["latency clock"]
    config = case["config"]
    rust = vocal_analyzer_core.StreamingAnalyzer(
        json.dumps(config), clock=lambda: next(milliseconds)
    )
    actual = []
    for start, reference in zip(range(0, 1280, 320), case["chunks"], strict=True):
        chunk = np.zeros(320, dtype=np.float32)
        text = rust.accept_samples(chunk, sample_rate_hz=16_000, timestamp_s=start / 16_000)
        assert json.loads(text) == reference
        actual.extend(json.loads(text))
    latencies = [packet["status"]["analysis_latency_ms"] for packet in actual]
    assert latencies == [1.234, 0.062, 0.188, 2.001]
