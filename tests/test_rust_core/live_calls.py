"""Every live-quality call ``StreamingAnalyzer`` makes, traced and repeated.

The reference analyzer runs with every live metric enabled on the 40 replay streams, the
8 octave-scenario streams (``analyzer_calls.octave_streams``) and the sibilant streams
below. ``estimate_live_quality`` is wrapped where ``realtime/analyzer.py`` imports it:
each call is answered by the reference, traced (``quality_trace``) and repeated through
the binding.

The replay set's recordings stop at 4 s. cmu-slt-a0001.wav is 3.4 s long, so the replay
set already holds all of its /s/ ("Steels", "etc."); jfk.wav runs 11 s, and
``sibilant_streams`` adds it in full at both microphone rates. The repo holds no other
recorded speech.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cache
from typing import Any

import numpy as np
import pytest
import vocal_analyzer_core

from tests.helpers import streaming_audio as audio
from tests.test_rust_core import replay
from tests.test_rust_core.analyzer_calls import ENABLED_METRICS, octave_streams
from tests.test_rust_core.foundation_frames import chunk_timestamps, streams
from tests.test_rust_core.quality_trace import QualityTrace, trace_live_quality
from tests.test_rust_core.replay import MICROPHONE_RATES, RECORDINGS, ReplayStream
from vocal_analyzer.realtime import analyzer
from vocal_analyzer.realtime.models import RealtimeConfig


@dataclass(frozen=True)
class QualityCall:
    stream: str
    trace: QualityTrace
    actual: Any
    # Rust's estimate before rounding, through the path that publishes ``actual``.
    unrounded: Any
    # Rust's ``estimate_f0`` confidence on the centred window, the operand of the
    # periodicity decisions, where the reference reaches it.
    periodicity: float | None = None


@dataclass
class Recording:
    quality: list[QualityCall] = field(default_factory=list)


def sibilant_streams() -> list[ReplayStream]:
    result = []
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(replay, "RECORDING_SECONDS", 60.0)
        for rate in MICROPHONE_RATES:
            samples = np.asarray(replay._recording(RECORDINGS["jfk"], rate), dtype=np.float32)
            sizes = tuple(len(chunk) for chunk in audio.chunk_20ms(samples, rate))
            result.append(ReplayStream(f"jfk-full-{rate}-20ms", samples, rate, sizes))
    return result


def _quality(recording: Recording, stream: str) -> Any:
    def estimate_live_quality(samples: np.ndarray, *, sample_rate_hz: int) -> Any:
        trace = trace_live_quality(samples, sample_rate_hz=sample_rate_hz)
        actual = vocal_analyzer_core.estimate_live_quality(samples, sample_rate_hz=sample_rate_hz)
        unrounded = vocal_analyzer_core.estimate_live_quality_unrounded(
            samples, sample_rate_hz=sample_rate_hz
        )
        periodicity = None
        if trace.periodicity is not None:
            mono = np.asarray(samples, dtype=np.float64)
            centered = mono - float(np.mean(mono))
            pitch = vocal_analyzer_core.estimate_f0(
                centered, sample_rate_hz=sample_rate_hz, min_confidence=0.0
            )
            periodicity = pitch.confidence
        recording.quality.append(QualityCall(stream, trace, actual, unrounded, periodicity))
        return trace.result

    return estimate_live_quality


def live_streams() -> list[ReplayStream]:
    return [*streams(), *octave_streams(), *sibilant_streams()]


@cache
def recorded_calls() -> Recording:
    recording = Recording()
    for stream in live_streams():
        name = stream.name
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(analyzer, "estimate_live_quality", _quality(recording, name))
            config = RealtimeConfig(
                sample_rate_hz=stream.sample_rate_hz, enabled_metrics=ENABLED_METRICS
            )
            live = analyzer.StreamingAnalyzer(config)
            for chunk, timestamp_s in zip(stream.chunks(), chunk_timestamps(stream), strict=True):
                live.accept_samples(
                    chunk, sample_rate_hz=stream.sample_rate_hz, timestamp_s=timestamp_s
                )
    return recording
