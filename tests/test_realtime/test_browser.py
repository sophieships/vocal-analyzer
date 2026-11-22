"""The browser worker's PCM entry point gives the packets the server's analyzer gives."""

import json

import numpy as np
import pytest
import vocal_analyzer_core

from tests.helpers.streaming_audio import awkward_chunks, vowel_like_harmonic
from vocal_analyzer.realtime.core_analyzer import CoreStreamingAnalyzer
from vocal_analyzer.realtime.models import RealtimeConfig


def _browser_session(config: RealtimeConfig) -> vocal_analyzer_core.StreamingAnalyzer:
    return vocal_analyzer_core.StreamingAnalyzer(json.dumps(config.to_dict()))


@pytest.mark.parametrize("rate", [16_000, 44_100, 48_000])
def test_browser_pcm_preserves_native_frames_and_provenance(rate: int) -> None:
    config = RealtimeConfig(sample_rate_hz=rate)
    native = CoreStreamingAnalyzer(config)
    browser = _browser_session(config)
    fixture = vowel_like_harmonic(sample_rate_hz=rate, duration_s=0.6)
    offset = 0
    count = 0
    for chunk in awkward_chunks(fixture.samples, rate):
        expected = [
            packet.to_dict()
            for packet in native.accept_samples(
                chunk, sample_rate_hz=rate, timestamp_s=offset / rate
            )
        ]
        meta = json.dumps({"timestamp_s": offset / rate})
        actual = json.loads(browser.accept_pcm_json(chunk.astype("<f4").tobytes(), meta))
        for left, right in zip(actual, expected, strict=True):
            left["status"]["analysis_latency_ms"] = 0
            right["status"]["analysis_latency_ms"] = 0
            assert left == right
        offset += len(chunk)
        count += len(actual)
    assert count > 0


def test_browser_preview_drops_are_explicit() -> None:
    browser = _browser_session(RealtimeConfig())
    meta = {"timestamp_s": 1, "queue_depth": 3, "dropped_packets": 2, "dropped_samples": 640}
    packets = json.loads(
        browser.accept_pcm_json(np.zeros(4000, dtype="<f4").tobytes(), json.dumps(meta))
    )
    assert packets
    assert packets[-1]["status"]["dropped_samples"] == 640
    assert "dropped_packets" in packets[-1]["status"]["reasons"]
