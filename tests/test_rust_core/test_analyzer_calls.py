"""Recording the analyzer's calls leaves its packets unchanged.

Every wrapper in ``analyzer_calls.py`` and ``accumulator_calls.py`` answers with the
reference's own result, so the recorded run's packets must equal an unrecorded run's on
every stream, field for field; only the analysis latency, which is wall time, is left out.
"""

from __future__ import annotations

import pytest

from tests.test_rust_core.analyzer_calls import (
    live_streams,
    packet_dicts,
    recorded_calls,
    run_config,
)
from tests.test_rust_core.foundation_frames import chunk_timestamps
from tests.test_rust_core.replay import ReplayStream
from vocal_analyzer.realtime.analyzer import StreamingAnalyzer


@pytest.mark.parametrize("stream", live_streams(), ids=lambda stream: stream.name)
def test_recording_leaves_every_packet_unchanged(stream: ReplayStream) -> None:
    live = StreamingAnalyzer(run_config(stream.sample_rate_hz))
    packets = []
    for chunk, timestamp_s in zip(stream.chunks(), chunk_timestamps(stream), strict=True):
        packets.extend(
            live.accept_samples(
                chunk, sample_rate_hz=stream.sample_rate_hz, timestamp_s=timestamp_s
            )
        )
    recorded = recorded_calls().packets[stream.name]
    assert recorded
    assert packet_dicts(packets) == recorded
