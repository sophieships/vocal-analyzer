"""Compare every packet on 50 replay streams, including awkward chunk boundaries.

The fixture preserves the Python reference for levels, transport and quality, including
quality rounding ties. The fixed-lag Rust decoder supplies pitch-dependent fields,
including exercise scores and the accumulators that use voicing. Input hashes and
native/WASM replay independently guard the samples and cross-target parity.
"""

from __future__ import annotations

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
    take,
)
from tests.test_rust_core.replay import ReplayStream, chunk_timestamps, input_sha256, live_streams

STREAMS = {stream.name: stream for stream in live_streams()}
CASES = packet_fixtures()["analyzer"]


def compare_case(case: dict[str, Any]) -> Comparison:
    comparison = Comparison()
    streams = case["streams"]
    configs = case["configs"]

    tolerance = case["tolerance"]
    for name, entry in streams.items():
        stream: ReplayStream = STREAMS[name]
        assert input_sha256(stream.samples, stream.chunk_sizes) == entry["input_sha256"], name
        config = configs[str(stream.sample_rate_hz)]
        rust = vocal_analyzer_core.StreamingAnalyzer(json.dumps(config), clock=lambda: 0.0)
        expected, actual = [], []
        chunks = zip(stream.chunks(), chunk_timestamps(stream), entry["chunks"], strict=True)
        for chunk, timestamp_s, reference in chunks:
            text = rust.accept_samples(
                chunk, sample_rate_hz=stream.sample_rate_hz, timestamp_s=timestamp_s
            )
            actual.extend(take(comparison, text, reference))
            expected.extend(reference)
        ties = stream_ties(entry, len(expected))
        compare_stream(name, expected, actual, ties, entry["carries"], tolerance, comparison)
    return comparison


@pytest.mark.parametrize("case", CASES)
def test_packets_match_the_reference(case: str) -> None:
    comparison = compare_case(CASES[case])
    print(case, comparison)
    assert comparison.packets > 0
    assert comparison.byte_equal_chunks > 0
    assert comparison.flips == Counter(), "a state-carrying tie flipped later packets"
