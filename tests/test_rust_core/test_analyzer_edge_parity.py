"""The Rust analyzer reproduces the reference at its edges: stereo, limits, the clock.

- Stereo through ``accept_pcm_json`` against ``BrowserRealtimeSession``, over the 20 ms
  streams with the recorded run's settings: a second channel at half the first's
  amplitude, the queue metadata cycling through backpressure and drops. Measured on
  macOS arm64, one run: 2,760 packets, none differing beyond rounding, within rounding
  10 rms_dbfs, 3 peak_dbfs, 30 error and 2 score.
- Each limit of the analyzer's pitch state at the packet where the reference reaches it,
  on 16 kHz synthetic signals with levels and pitch: the silence that drops the prior
  (more than 0.300 s), the override hold (more than 0.100 s), the spectral conflict
  (more than 1.0 s), the three trusted anchors a moderate frame needs, and the context
  margin of 1.4, with moderate frames on both sides of it. Each case asserts the
  reference's reading where the limit decides, so the case is known to reach it.
- The latency clock, scripted on both sides with differences whose rounding to three
  decimals is observable, two of them exact halves.

The octave ratio bounds (1.8 and 2.2) and the standalone confidence (0.75) compare
estimates no synthetic signal places exactly on them; the recorded run's ties
(``test_analyzer_parity.py``) cover the confidence. Packets are held to the reference
under ``test_analyzer_parity.py``'s rules; none of these signals is recorded, so no tie
is allowed.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import numpy as np
import pytest
import vocal_analyzer_core

from tests.helpers.streaming_audio import harmonic_complex, sine_wave
from tests.test_realtime.test_analyzer import _breathy_mix
from tests.test_rust_core.analyzer_calls import run_config
from tests.test_rust_core.foundation_frames import chunk_timestamps
from tests.test_rust_core.pitch_trace import trace_estimate_f0
from tests.test_rust_core.test_analyzer_parity import (
    STREAMS,
    Comparison,
    _take,
    _untied,
    compare_stream,
    estimate_ties,
)
from vocal_analyzer.realtime import analyzer, pitch
from vocal_analyzer.realtime.browser import BrowserRealtimeSession
from vocal_analyzer.realtime.models import RealtimeConfig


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


RATE = 16_000


def _silence(duration_s: float) -> np.ndarray:
    return np.zeros(round(RATE * duration_s), dtype=np.float32)


def _octave_flip(duration_s: float) -> np.ndarray:
    """A 170 Hz voice, then a dominant second harmonic: the prior holds, then releases."""
    return np.concatenate(
        [
            harmonic_complex(duration_s=0.5, amplitudes=(0.8, 0.15)).samples,
            harmonic_complex(duration_s=duration_s, amplitudes=(0.05, 0.8)).samples,
        ]
    )


def _seeded_breath(seed_s: float, breath_hz: float) -> np.ndarray:
    """A clear 170 Hz voice for ``seed_s``, then 0.3 s of a moderate-confidence breath."""
    seed = harmonic_complex(duration_s=seed_s, amplitudes=(0.8, 0.15)).samples
    return np.concatenate([seed, _breathy_mix(breath_hz, 0.3)])


def _frames(packets: list[dict[str, Any]], *times: float) -> list[tuple[Any, ...]]:
    by_time = {packet["timestamp_s"]: packet["frame"] for packet in packets}
    return [(by_time[t]["f0_hz"], by_time[t]["reasons"]) for t in times]


AMBIGUOUS = ["live_preview", "pitch_ambiguous"]
PLAIN = ["live_preview"]
UNVOICED = ["live_preview", "insufficient_signal"]
# name: (signal, packet duration, packet times, the reference's (f0, reasons) there)
LIMITS: dict[str, tuple[np.ndarray, float, tuple[float, ...], list[tuple[Any, ...]]]] = {
    # 0.05 s packets sum to exactly 0.300 s of silence at 0.70 s: the prior survives.
    "silence at the limit": (
        np.concatenate(
            [
                sine_wave(frequency_hz=170.0, duration_s=0.4).samples,
                _silence(0.35),
                sine_wave(frequency_hz=340.0, duration_s=0.3).samples,
            ]
        ),
        0.05,
        (0.70, 0.75),
        [(None, UNVOICED), (170.07, AMBIGUOUS)],
    ),
    # The hold reaches exactly 0.100 s at 0.60 s and still holds; it releases after.
    "override at the limit": (
        _octave_flip(0.3),
        0.05,
        (0.60, 0.65),
        [(170.08, AMBIGUOUS), (340.15, AMBIGUOUS)],
    ),
    # The conflict reaches exactly 1.0 s at 1.5 s and still marks; it clears after.
    "conflict at the limit": (
        _octave_flip(1.8),
        0.125,
        (1.5, 1.625),
        [(340.15, AMBIGUOUS), (340.15, PLAIN)],
    ),
    # Two trusted anchors: the breath at 178 Hz stands on its confidence and is dropped.
    "two anchors": (_seeded_breath(0.08, 178.0), 0.04, (0.12,), [(None, UNVOICED)]),
    # Three anchors: the same breath agrees with their median and is accepted.
    "three anchors": (_seeded_breath(0.12, 178.0), 0.04, (0.16,), [(172.38, PLAIN)]),
    # Ratios to the anchors' median of 1.3999 at 0.54 s (accepted) and 1.4015 at 0.56 s.
    "context margin": (
        _seeded_breath(0.3, 236.0),
        0.02,
        (0.54, 0.56),
        [(238.37, AMBIGUOUS), (None, UNVOICED)],
    ),
}


def _pitch_config(packet_duration_s: float) -> RealtimeConfig:
    return RealtimeConfig(
        sample_rate_hz=RATE,
        enabled_metrics=("levels", "pitch"),
        packet_duration_s=packet_duration_s,
    )


def traced_streams(
    signal: np.ndarray, config: RealtimeConfig, rust_clock: Any
) -> Iterator[tuple[list[dict[str, Any]], str, set[str]]]:
    """Per packet-long chunk: the reference's packets, the binding's text, and the ties
    the reference's ``estimate_f0`` calls for it mark (``estimate_ties``)."""
    ties: set[str] = set()

    def estimate_f0(samples: np.ndarray, **kwargs: Any) -> pitch.PitchEstimate:
        expected = pitch.estimate_f0(samples, **kwargs)
        trace = trace_estimate_f0(samples, **kwargs)
        assert trace.result == expected
        ties.update(estimate_ties("analyzer", trace))
        return expected

    reference = analyzer.StreamingAnalyzer(config)
    rust = vocal_analyzer_core.StreamingAnalyzer(json.dumps(config.to_dict()), clock=rust_clock)
    hop = round(RATE * config.packet_duration_s)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(analyzer, "estimate_f0", estimate_f0)
        for start in range(0, len(signal), hop):
            chunk, timestamp_s = signal[start : start + hop], start / RATE
            ties = set()
            packets = reference.accept_samples(chunk, sample_rate_hz=RATE, timestamp_s=timestamp_s)
            text = rust.accept_samples(chunk, sample_rate_hz=RATE, timestamp_s=timestamp_s)
            yield [packet.to_dict() for packet in packets], text, ties


@pytest.mark.parametrize("case", LIMITS)
def test_each_pitch_limit_matches_the_reference_where_it_decides(
    case: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    signal, packet_duration_s, times, readings = LIMITS[case]
    monkeypatch.setattr(analyzer.time, "perf_counter", lambda: 1.0)
    comparison = Comparison()
    expected, actual = [], []
    for reference, text, _ties in traced_streams(
        signal, _pitch_config(packet_duration_s), lambda: 0.0
    ):
        actual.extend(_take(comparison, text, reference))
        expected.extend(reference)
    assert _frames(expected, *times) == readings
    compare_stream(case, expected, actual, _untied(case), 1.0, comparison)


def test_the_latency_clock_rounds_as_the_reference_does(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Per packet, the clock's start and end: perf_counter in seconds, ``clock`` in ms.
    seconds = iter([0.0, 0.0012345, 0.0, 0.0000625, 0.0, 0.0001875, 0.0, 0.0020005])
    milliseconds = iter([0.0, 1.2345, 0.0, 0.0625, 0.0, 0.1875, 0.0, 2.0005])
    monkeypatch.setattr(analyzer.time, "perf_counter", lambda: next(seconds))
    expected, actual = [], []
    for reference, text, _ties in traced_streams(
        _silence(0.08), _pitch_config(0.02), lambda: next(milliseconds)
    ):
        actual.extend(json.loads(text))
        expected.extend(reference)
    assert actual == expected
    latencies = [packet["status"]["analysis_latency_ms"] for packet in actual]
    assert latencies == [1.234, 0.062, 0.188, 2.001]
