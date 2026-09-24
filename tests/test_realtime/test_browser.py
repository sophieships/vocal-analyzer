"""PCM adapter parity with the native streaming analyzer."""

import json

import numpy as np
import pytest

from tests.helpers.streaming_audio import awkward_chunks, vowel_like_harmonic
from vocal_analyzer.realtime.analyzer import StreamingAnalyzer
from vocal_analyzer.realtime.browser import BrowserRealtimeSession
from vocal_analyzer.realtime.models import RealtimeConfig


@pytest.mark.parametrize("rate", [16_000, 44_100, 48_000])
def test_browser_pcm_preserves_native_frames_and_provenance(rate: int) -> None:
    config = RealtimeConfig(sample_rate_hz=rate)
    native = StreamingAnalyzer(config)
    browser = BrowserRealtimeSession(config.to_dict())
    fixture = vowel_like_harmonic(sample_rate_hz=rate, duration_s=0.6)
    offset = 0
    count = 0
    for chunk in awkward_chunks(fixture.samples, rate):
        expected = [packet.to_dict() for packet in native.accept_samples(
            chunk, sample_rate_hz=rate, timestamp_s=offset / rate,
        )]
        actual = browser.accept_pcm(chunk.astype("<f4").tobytes(), timestamp_s=offset / rate)
        for left, right in zip(actual, expected, strict=True):
            left["status"]["analysis_latency_ms"] = 0
            right["status"]["analysis_latency_ms"] = 0
            assert left == right
        offset += len(chunk)
        count += len(actual)
    assert count > 0


def test_browser_preview_drops_are_explicit() -> None:
    browser = BrowserRealtimeSession(RealtimeConfig().to_dict())
    packets = browser.accept_pcm(np.zeros(4000, dtype="<f4").tobytes(), timestamp_s=1,
                                 queue_depth=3, dropped_packets=2, dropped_samples=640)
    assert packets
    assert packets[-1]["status"]["dropped_samples"] == 640
    assert "dropped_packets" in packets[-1]["status"]["reasons"]


def test_browser_json_call_matches_keyword_call_on_a_memoryview() -> None:
    config = RealtimeConfig(sample_rate_hz=48_000)
    direct = BrowserRealtimeSession(config.to_dict())
    encoded = BrowserRealtimeSession(config.to_dict())
    fixture = vowel_like_harmonic(sample_rate_hz=48_000, duration_s=0.6)
    offset = 0
    count = 0
    for chunk in awkward_chunks(fixture.samples, 48_000):
        pcm = chunk.astype("<f4").tobytes()
        meta = {"timestamp_s": offset / 48_000, "queue_depth": 1, "dropped_packets": 2,
                "dropped_samples": 3}
        expected = direct.accept_pcm(pcm, **meta)
        actual = json.loads(encoded.accept_pcm_json(memoryview(pcm), json.dumps(meta)))
        for left, right in zip(actual, expected, strict=True):
            left["status"]["analysis_latency_ms"] = 0
            right["status"]["analysis_latency_ms"] = 0
            assert left == right
        offset += len(chunk)
        count += len(actual)
    assert count > 0
