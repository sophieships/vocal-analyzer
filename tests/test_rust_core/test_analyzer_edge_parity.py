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

Packets are held to the reference under ``test_analyzer_parity.py``'s rules, with the
ties the reference's own ``estimate_f0`` calls mark (``traced_streams``); only the
standalone confidence's first case has one.
"""

from __future__ import annotations

import json
from collections import Counter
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


def _seeded_breath(seed_s: float, breath_hz: float, seed_hz: float = 170.0) -> np.ndarray:
    """A clear ``seed_hz`` voice for ``seed_s``, then 0.3 s of a moderate-confidence breath."""
    seed = harmonic_complex(frequency_hz=seed_hz, duration_s=seed_s, amplitudes=(0.8, 0.15)).samples
    return np.concatenate([seed, _breathy_mix(breath_hz, 0.3)])


def _frames(packets: list[dict[str, Any]], *times: float) -> list[tuple[Any, ...]]:
    by_time = {packet["timestamp_s"]: packet["frame"] for packet in packets}
    return [(by_time[t]["f0_hz"], by_time[t]["reasons"]) for t in times]


def _tone(frequency_hz: float, samples: int, amplitudes: tuple[float, ...]) -> np.ndarray:
    t = np.arange(samples) / RATE
    harmonics = (
        a * np.sin(2 * np.pi * frequency_hz * (k + 1) * t) for k, a in enumerate(amplitudes)
    )
    return np.asarray(sum(harmonics), dtype=np.float32)


def _octave_bound(free_hz: float) -> np.ndarray:
    """A 169.92 Hz voice whose dominant second harmonic releases its hold at 0.5 s into a
    spectral conflict at 170.0 Hz, then 0.125 s of a ``free_hz`` tone over weak first and
    third harmonics of the voice, which keep its lower-octave support."""
    voice, hop = 169.92, round(RATE * 0.125)
    t = np.arange(hop) / RATE
    free = 0.65 * np.sin(2 * np.pi * free_hz * t) + 0.025 * np.sin(2 * np.pi * voice * t)
    free += 0.025 * np.sin(6 * np.pi * voice * t)
    return np.concatenate(
        [
            _tone(voice, 8 * RATE // 16, (0.8, 0.15)),
            _tone(voice, 6 * RATE // 16, (0.05, 0.8)),
            np.asarray(free, dtype=np.float32),
        ]
    )


def _release_bound(
    base_hz: float, harmonics: dict[int, float], detuned: dict[int, float]
) -> np.ndarray:
    """A 170 Hz voice for 0.5 s, then 0.2 s of harmonics of ``base_hz`` (``detuned``
    scales a harmonic's frequency), at a peak of 0.6. The prior holds onto the voice's
    lag for three 0.05 s packets and releases at 0.65 s, where the held F0 and the free
    F0 come out of the same window; the amplitudes come from a search that keeps the
    free lag the global peak and a held peak inside the prior's window."""
    t = np.arange(round(RATE * 0.2)) / RATE
    mix = sum(
        a * np.sin(2 * np.pi * base_hz * k * detuned.get(k, 1.0) * t) for k, a in harmonics.items()
    )
    peaked = 0.6 * mix / np.abs(mix).max()
    return np.concatenate([_tone(170.0, RATE // 2, (0.8, 0.15)), np.asarray(peaked, np.float32)])


# fmt: off
_RELEASE_1_8 = {
    2: 0.2, 3: 0.2, 5: 0.2, 7: 0.1, 9: 1.0, 10: 0.5, 12: 0.3, 13: 0.4, 17: 0.3, 20: 0.7,
    23: 0.2, 25: 0.3, 26: 0.1, 27: 0.2, 28: 0.3, 29: 0.4, 32: 0.1, 33: 0.3, 34: 0.3,
    35: 1.0, 36: 0.2, 38: 0.2, 39: 0.2,
}
_RELEASE_2_2 = {
    1: 0.6, 2: 0.2, 4: 0.2, 10: 1.0, 11: 0.2, 12: 0.5, 13: 0.2, 16: 0.2, 18: 0.3, 19: 0.3,
    20: 0.3, 21: 0.5, 22: 0.8, 23: 0.2, 24: 0.6, 29: 0.3, 30: 0.9, 31: 0.1, 32: 0.1,
    33: 0.4, 35: 1.0, 36: 0.2, 39: 0.2, 40: 0.3, 41: 0.2,
}
# fmt: on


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
    # The free F0 is exactly 1.8 and 2.2 times the conflict's 170.0 Hz at 0.875 s: the
    # conflict holds, and the frame stays ambiguous.
    "octave ratio of 1.8": (_octave_bound(305.94140625), 0.125, (0.875,), [(306.0, AMBIGUOUS)]),
    "octave ratio of 2.2": (_octave_bound(373.765625), 0.125, (0.875,), [(374.0, AMBIGUOUS)]),
    # Where the hold releases at 0.65 s, the free F0 is exactly 1.8 times the held 168.15
    # Hz (302.67) and 2.2 times the held 169.95 Hz (373.89): a conflict starts, and the
    # frame is ambiguous with no F0 instead of unvoiced.
    "release ratio of 1.8": (
        _release_bound(34.0, _RELEASE_1_8, {}),
        0.05,
        (0.60, 0.65),
        [(168.13, AMBIGUOUS), (None, AMBIGUOUS)],
    ),
    "release ratio of 2.2": (
        _release_bound(34.0 * 0.99925, _RELEASE_2_2, {11: 0.9897}),
        0.05,
        (0.60, 0.65),
        [(169.95, AMBIGUOUS), (None, AMBIGUOUS)],
    ),
    # Ratios to the anchors' median of 1.3999 at 0.54 s (accepted) and 1.4015 at 0.56 s.
    "context margin": (
        _seeded_breath(0.3, 236.0),
        0.02,
        (0.54, 0.56),
        [(238.37, AMBIGUOUS), (None, UNVOICED)],
    ),
    # Moderate breath frames exactly 1.4 times the anchors' median of 170.4 (238.56 at
    # 0.48 s) and 1/1.4 times their median of 170.1 (121.5 at 0.46 s): both accepted.
    "context margin of 1.4": (
        _seeded_breath(0.3, 233.9, seed_hz=170.12),
        0.02,
        (0.48,),
        [(238.56, PLAIN)],
    ),
    "context margin of 1/1.4": (
        _seeded_breath(0.3, 120.0, seed_hz=169.6),
        0.02,
        (0.46,),
        [(121.5, PLAIN)],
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


def _standalone(below: bool) -> np.ndarray:
    """An 80 ms float32 220 Hz sine in noise, with samples set where a bisection on the
    reference's confidence left them: 0.7500000000000001, or 0.7499999999389595 below."""
    t = np.arange(1280) / RATE
    noise = np.random.default_rng(0).normal(size=1280)
    signal = np.asarray(0.25 * np.sin(2 * np.pi * 220 * t) + 0.10115731835649747 * noise)
    signal = signal.astype(np.float32)
    signal[[507, 1262, 1273]] = [
        -0.0002845404960680753,
        0.001664795563556254,
        3.0653071007691324e-4,
    ]
    if below:
        signal[500] = -0.04599109664559364
    return signal


@pytest.mark.parametrize(("below", "ties"), [(False, {"standalone confidence"}), (True, set())])
def test_the_standalone_confidence_matches_the_reference_at_its_threshold(
    below: bool, ties: set[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(analyzer.time, "perf_counter", lambda: 1.0)
    streams = traced_streams(_standalone(below), _pitch_config(0.08), lambda: 0.0)
    [(expected, text, marked)] = streams
    assert marked == ties
    reading = (None, UNVOICED) if below else (219.49, PLAIN)
    assert _frames(expected, 0.0) == [reading]
    comparison = Comparison()
    compare_stream("standalone", expected, json.loads(text), [marked], 1.0, comparison)
    assert comparison.ties == Counter(ties)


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
