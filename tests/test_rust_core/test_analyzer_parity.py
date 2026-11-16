"""The Rust analyzer's packets reproduce the committed ``StreamingAnalyzer`` packets.

The Python reference, at the commit the fixture records, ran over the committed replay
inputs with ``time.perf_counter`` fixed and stored every packet, chunk by chunk, in
``packet_fixture.FIXTURE``. Each case runs the binding's ``StreamingAnalyzer`` (its
``clock`` fixed to ``0.0``) over the same chunks and holds every packet to the
reference's under ``packet_fixture.compare_stream``; a chunk whose packets agree must
give the text ``json.dumps(..., allow_nan=False)`` gives, byte for byte. Each stream's
samples and chunk sizes must hash to the SHA-256 the fixture records, so the binding
reads the inputs the reference read.

Cases:

- the recorded run (``analyzer_config.run_config``): all 50 live streams, every metric and the
  constant-pitch exercise, at 48 and 44.1 kHz, in 20 ms and awkward chunks;
- each exercise of the catalog, and resonance off (the default metrics), on the same
  streams: the exercise only scores, and resonance never feeds back, so every estimator
  sees the recorded run's inputs and the recorded ties and their outcomes apply
  packet for packet (checked, section by section, when the fixture was generated);
- packets of 0.5 s (2 s window) and of 1.0 s (1 s window), which share no calls with the
  recorded run, so no field may differ beyond rounding.

Measured on macOS arm64, one run (the comparison is deterministic):

| case | packets | beyond rounding | flips | within rounding |
| --- | --- | --- | --- | --- |
| recorded run | 4,192 | 1 (a tie's outcome) | 0 | 13 rms_dbfs, 5 peak_dbfs, 34 error, 2 score |
| resonance off | 4,192 | 1 (a tie's outcome) | 0 | 13 rms_dbfs, 5 peak_dbfs |
| 0.5 s packets | 174 | 0 | 0 | none |
| 1.0 s packets | 94 | 0 | 0 | none |
| each of the 9 exercises | 1,380 | 0 | 0 | 0-19 error, 0-5 score, 1 peak_dbfs |

The recorded run marks 970 packets with a quality slope rounding tie, 141 with a quality
valid-bins tie and 103 with a sibilant frame tie (each a peak tie), and no other tie.
202 packets carry more than one: 122 slope rounding and valid bins, 61 slope rounding
and sibilant frame, 19 all three. Only slope rounding and valid bins set a common field;
the valid-bin tie's outcomes include their joint ones.
One tied packet differs: sine-220-48000-awkward packet 9, whose spectral slope rounds to
-16.934 in the reference and -16.935 here, the outcome its slope rounding tie records.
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
