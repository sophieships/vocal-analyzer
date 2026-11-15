"""Every pitch and voicing-gate call ``StreamingAnalyzer`` makes over the replay set.

The reference analyzer runs on each replay stream with every live metric enabled, its
pitch functions and its voicing gate wrapped where ``realtime/analyzer.py``,
``realtime/quality.py``, ``realtime/resonance.py`` and ``realtime/formant_peaks.py``
import them. Each pitch call is answered by the reference, traced (``pitch_trace``) and
repeated through the binding with the same arguments, so only the results are kept, not
the windows. Each gate logs its constructor arguments and its ``observe`` and
``min_voiced_rms`` sequence, for replay into a fresh Rust gate.

The replay set never holds a prior override past its budget, so it never reaches
``has_lower_octave_spectral_support``. ``octave_streams`` adds the four octave scenarios
of ``tests/test_realtime/test_analyzer.py`` (a sustained dominant second harmonic, a
genuine octave jump, and that jump under noise with seeds 0 and 616) at both microphone
rates, which reach it through the analyzer's own calls.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cache
from typing import Any

import numpy as np
import pytest
import vocal_analyzer_core

from tests.helpers import streaming_audio as audio
from tests.test_rust_core.foundation_frames import chunk_timestamps, streams
from tests.test_rust_core.pitch_trace import (
    EstimateTrace,
    LowerOctaveTrace,
    PeriodicityTrace,
    trace_estimate_f0,
    trace_frame_periodicity,
    trace_lower_octave_support,
)
from tests.test_rust_core.replay import MICROPHONE_RATES, ReplayStream
from vocal_analyzer.realtime import analyzer, formant_peaks, pitch, quality, resonance
from vocal_analyzer.realtime.models import RealtimeConfig, RealtimeMetricName
from vocal_analyzer.realtime.pitch import PitchEstimate
from vocal_analyzer.realtime.voicing_gate import VoicingGate

ESTIMATE_SITES = {
    "analyzer": analyzer,
    "quality": quality,
    "resonance": resonance,
    "formant_peaks": formant_peaks,
}
ENABLED_METRICS: tuple[RealtimeMetricName, ...] = (
    "levels",
    "pitch",
    "rolling_pitch",
    "sibilants",
    "quality",
    "resonance",
)


@dataclass(frozen=True)
class EstimateCall:
    site: str
    stream: str
    kwargs: dict[str, Any]
    trace: EstimateTrace
    expected: PitchEstimate
    actual: Any
    # The binding's estimate with the F0 before rounding.
    unrounded: Any


@dataclass(frozen=True)
class PeriodicityCall:
    stream: str
    trace: PeriodicityTrace
    actual: float


@dataclass(frozen=True)
class LowerOctaveCall:
    stream: str
    trace: LowerOctaveTrace
    actual: bool


@dataclass(frozen=True)
class GateLog:
    stream: str
    config: RealtimeConfig
    seed_duration_s: float
    events: list[tuple[Any, ...]]


@dataclass
class Recording:
    estimates: list[EstimateCall] = field(default_factory=list)
    periodicity: list[PeriodicityCall] = field(default_factory=list)
    lower_octave: list[LowerOctaveCall] = field(default_factory=list)
    gates: list[GateLog] = field(default_factory=list)


def _wrappers(recording: Recording, stream: str) -> dict[str, Callable[..., Any]]:
    def estimate_at(site: str) -> Callable[..., PitchEstimate]:
        def estimate_f0(samples: np.ndarray, **kwargs: Any) -> PitchEstimate:
            expected = pitch.estimate_f0(samples, **kwargs)
            trace = trace_estimate_f0(samples, **kwargs)
            actual = vocal_analyzer_core.estimate_f0(samples, **kwargs)
            unrounded = vocal_analyzer_core.estimate_f0_unrounded(samples, **kwargs)
            recording.estimates.append(
                EstimateCall(site, stream, kwargs, trace, expected, actual, unrounded)
            )
            return expected

        return estimate_f0

    def frame_periodicity_at(frame: np.ndarray, **kwargs: Any) -> float:
        trace = trace_frame_periodicity(frame, **kwargs)
        actual = vocal_analyzer_core.frame_periodicity_at(frame, **kwargs)
        recording.periodicity.append(PeriodicityCall(stream, trace, actual))
        return trace.value

    def has_lower_octave_spectral_support(samples: np.ndarray, **kwargs: Any) -> bool:
        trace = trace_lower_octave_support(samples, **kwargs)
        actual = vocal_analyzer_core.has_lower_octave_spectral_support(samples, **kwargs)
        recording.lower_octave.append(LowerOctaveCall(stream, trace, actual))
        return trace.reference

    wrappers: dict[str, Callable[..., Any]] = {
        f"{site}.estimate_f0": estimate_at(site) for site in ESTIMATE_SITES
    }
    wrappers["analyzer.frame_periodicity_at"] = frame_periodicity_at
    wrappers["analyzer.has_lower_octave_spectral_support"] = has_lower_octave_spectral_support
    return wrappers


def _recording_gate(recording: Recording, stream: str) -> type[VoicingGate]:
    class RecordingGate(VoicingGate):
        def __init__(self, config: RealtimeConfig, *, seed_duration_s: float) -> None:
            super().__init__(config, seed_duration_s=seed_duration_s)
            self.events: list[tuple[Any, ...]] = []
            recording.gates.append(GateLog(stream, config, seed_duration_s, self.events))

        def observe(self, rms: float, *, voiced: bool, end_sample: int) -> None:
            self.events.append(("observe", rms, voiced, end_sample))
            super().observe(rms, voiced=voiced, end_sample=end_sample)

        def min_voiced_rms(self) -> float:
            value = super().min_voiced_rms()
            quietest = min(self._room_rms) if self._room_rms else None
            self.events.append(("min_voiced_rms", value, quietest, self._absolute_min_rms))
            return value

    return RecordingGate


def _octave_signals(rate: int) -> dict[str, np.ndarray]:
    def complex_tone(amplitudes: tuple[float, float], duration_s: float) -> np.ndarray:
        return audio.harmonic_complex(
            frequency_hz=170.0, sample_rate_hz=rate, duration_s=duration_s, amplitudes=amplitudes
        ).samples

    def sine(frequency_hz: float, duration_s: float, amplitude: float = 0.5) -> np.ndarray:
        return audio.sine_wave(
            frequency_hz=frequency_hz,
            sample_rate_hz=rate,
            duration_s=duration_s,
            amplitude=amplitude,
        ).samples

    upper = sine(340.0, 0.400)
    signals = {
        "dominant-h2": np.concatenate(
            [complex_tone((0.8, 0.15), 0.200), complex_tone((0.05, 0.8), 0.280)]
        ),
        "octave-jump": np.concatenate([sine(170.0, 0.200), upper]),
    }
    for seed in (0, 616):
        noise = np.random.default_rng(seed).normal(0.0, 0.03, len(upper))
        signals[f"noisy-octave-jump-{seed}"] = np.concatenate([sine(170.0, 0.200), upper + noise])
    return signals


def octave_streams() -> list[ReplayStream]:
    result = []
    for rate in MICROPHONE_RATES:
        for name, signal in _octave_signals(rate).items():
            samples = np.asarray(signal, dtype=np.float32)
            sizes = tuple(len(chunk) for chunk in audio.chunk_20ms(samples, rate))
            result.append(ReplayStream(f"{name}-{rate}-20ms", samples, rate, sizes))
    return result


@cache
def recorded_calls() -> Recording:
    recording = Recording()
    for stream in [*streams(), *octave_streams()]:
        modules = dict(ESTIMATE_SITES)
        with pytest.MonkeyPatch.context() as patch:
            for target, wrapper in _wrappers(recording, stream.name).items():
                module_name, attribute = target.split(".")
                patch.setattr(modules[module_name], attribute, wrapper)
            patch.setattr(analyzer, "VoicingGate", _recording_gate(recording, stream.name))
            config = RealtimeConfig(
                sample_rate_hz=stream.sample_rate_hz, enabled_metrics=ENABLED_METRICS
            )
            live = analyzer.StreamingAnalyzer(config)
            for chunk, timestamp_s in zip(stream.chunks(), chunk_timestamps(stream), strict=True):
                live.accept_samples(
                    chunk, sample_rate_hz=stream.sample_rate_hz, timestamp_s=timestamp_s
                )
    return recording
