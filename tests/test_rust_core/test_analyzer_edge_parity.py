"""Replay stereo PCM, difficult pitch transitions, short packets and clock rounding."""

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


@pytest.mark.parametrize("name", sorted(packet_fixtures()["edges"].keys() - {"latency clock"}))
def test_pitch_edges_match_the_committed_packets(name: str) -> None:
    comparison = Comparison()
    compare_edge(name, committed_inputs()[name], comparison)
    assert comparison.packets > 0
    assert comparison.flips == Counter()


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
