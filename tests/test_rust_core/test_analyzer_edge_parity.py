"""The Rust analyzer's packets reproduce ``BrowserRealtimeSession`` on stereo PCM.

Stereo through ``accept_pcm_json`` against ``BrowserRealtimeSession``, over the 20 ms
streams with the recorded run's settings: a second channel at half the first's
amplitude, the queue metadata cycling through backpressure and drops. Packets are held
to the reference under ``test_analyzer_parity.py``'s rules; the stereo signals are not
the recorded ones, so no tie is allowed.

Measured on macOS arm64, one run: 2,760 packets, none differing beyond rounding, within
rounding 10 rms_dbfs, 3 peak_dbfs, 30 error and 2 score.
"""

from __future__ import annotations

import json

import numpy as np
import pytest
import vocal_analyzer_core

from tests.test_rust_core.analyzer_calls import run_config
from tests.test_rust_core.foundation_frames import chunk_timestamps
from tests.test_rust_core.test_analyzer_parity import (
    STREAMS,
    Comparison,
    _take,
    _untied,
    compare_stream,
)
from vocal_analyzer.realtime import analyzer
from vocal_analyzer.realtime.browser import BrowserRealtimeSession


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
