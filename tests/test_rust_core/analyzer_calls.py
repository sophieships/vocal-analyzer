"""Every call ``StreamingAnalyzer`` makes to the live estimators, from one run per stream.

``recorded_calls`` runs the reference analyzer once on each stream of ``live_streams``
(the 40 replay streams, the 8 octave-scenario streams and the 2 full-length jfk.wav
streams), with every live metric enabled and an exercise configured, and records every
module's calls in that run:

- ``estimate_f0`` where ``realtime/analyzer.py``, ``realtime/quality.py``,
  ``realtime/resonance.py`` and ``realtime/formant_peaks.py`` import it, and the
  analyzer's ``frame_periodicity_at`` and ``has_lower_octave_spectral_support``: each
  call is answered by the reference, traced (``pitch_trace``) and repeated through the
  binding with the same arguments, so only the results are kept, not the windows;
- each voicing gate's constructor arguments and its ``observe`` and ``min_voiced_rms``
  sequence, and each ``RollingPitchStats``'s constructor arguments and its ``add`` and
  ``rolling_metrics`` sequence, for replay into fresh Rust instances;
- the arguments of every ``score_exercise_frame`` call, which the configured exercise
  does not change (timestamp, voicing, ambiguity, F0 and dispersion);
- every ``estimate_live_quality`` call, traced (``quality_trace``) and repeated;
- the resonance and sibilant accumulators (``accumulator_calls``);
- every packet's ``to_dict()`` without its latency, which
  ``test_analyzer_calls.py`` compares with an unrecorded run;
- where each packet's calls start and end (``packet_bounds``): the length of every call
  list at each packet's ``compute_level_metrics``, the analyzer's first call for it, and
  once more after the stream, so packet k's calls are those from bound k to bound k + 1.

The replay set never holds a prior override past its budget, so it never reaches
``has_lower_octave_spectral_support``. ``octave_streams`` adds the four octave scenarios
of ``tests/test_realtime/test_analyzer.py`` (a sustained dominant second harmonic, a
genuine octave jump, and that jump under noise with seeds 0 and 616) at both microphone
rates, which reach it through the analyzer's own calls. The replay set's recordings stop
at 4 s. cmu-slt-a0001.wav is 3.4 s long, so the replay set already holds all of its /s/
("Steels", "etc."); jfk.wav runs 11 s, and ``sibilant_streams`` adds it in full at both
microphone rates. None of its frames reaches the sibilant detector (no frame has half
its power in 4-8 kHz), so it adds 11 s of real speech on the rejecting side. The repo
holds no other recorded speech.

Each parity test reads the calls on the streams it covers: ``replay_names`` (40),
``analyzer_names`` (48, with the octave scenarios) or all 50.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from functools import cache
from typing import Any, Protocol, TypeVar

import numpy as np
import pytest
import vocal_analyzer_core

from tests.helpers import streaming_audio as audio
from tests.test_rust_core import replay
from tests.test_rust_core.accumulator_calls import (
    ResonanceRecording,
    SibilantRecording,
    resonance_accumulator,
    resonance_frame_wrappers,
    sibilant_accumulator,
)
from tests.test_rust_core.foundation_frames import chunk_timestamps, streams
from tests.test_rust_core.pitch_trace import (
    EstimateTrace,
    LowerOctaveTrace,
    PeriodicityTrace,
    trace_estimate_f0,
    trace_frame_periodicity,
    trace_lower_octave_support,
)
from tests.test_rust_core.quality_trace import QualityTrace, trace_live_quality
from tests.test_rust_core.replay import MICROPHONE_RATES, RECORDINGS, ReplayStream
from vocal_analyzer.exercises import scoring
from vocal_analyzer.exercises.library import build_exercise_library
from vocal_analyzer.exercises.models import ExerciseDefinition
from vocal_analyzer.exercises.targets import ExerciseTargetProfile
from vocal_analyzer.models.profiles import FEMININE_REFERENCE
from vocal_analyzer.realtime import analyzer, formant_peaks, levels, pitch, quality, resonance
from vocal_analyzer.realtime.models import (
    RealtimeConfig,
    RealtimeMetricName,
    RealtimeRollingMetrics,
)
from vocal_analyzer.realtime.pitch import PitchEstimate
from vocal_analyzer.realtime.rolling_stats import RollingPitchStats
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
class StatsLog:
    stream: str
    window_duration_s: float
    min_voiced_frames: int
    # ("add", timestamp_s, estimate, frame_count) or ("rolling_metrics", result, the
    # frames in the window).
    events: list[tuple[Any, ...]] = field(default_factory=list)


@dataclass(frozen=True)
class ScoreInput:
    stream: str
    kwargs: dict[str, Any]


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
    estimates: list[EstimateCall] = field(default_factory=list)
    periodicity: list[PeriodicityCall] = field(default_factory=list)
    lower_octave: list[LowerOctaveCall] = field(default_factory=list)
    gates: list[GateLog] = field(default_factory=list)
    rolling: list[StatsLog] = field(default_factory=list)
    scores: list[ScoreInput] = field(default_factory=list)
    quality: list[QualityCall] = field(default_factory=list)
    resonance: ResonanceRecording = field(default_factory=ResonanceRecording)
    sibilants: SibilantRecording = field(default_factory=SibilantRecording)
    packets: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    packet_bounds: dict[str, list[dict[str, int]]] = field(default_factory=dict)

    def call_counts(self) -> dict[str, int]:
        return {
            "estimates": len(self.estimates),
            "periodicity": len(self.periodicity),
            "lower_octave": len(self.lower_octave),
            "quality": len(self.quality),
            "resonance_rows": len(self.resonance.rows),
            "sibilant_frames": len(self.sibilants.frames),
        }


class _OnStream(Protocol):
    @property
    def stream(self) -> str: ...


Call = TypeVar("Call", bound=_OnStream)


def on_streams(calls: Iterable[Call], names: frozenset[str]) -> list[Call]:
    return [call for call in calls if call.stream in names]


def exercise_library(low: float, anchor: float, high: float) -> dict[str, ExerciseDefinition]:
    """The catalog on a profile (resonance anchor 1120 Hz), by exercise id."""
    profile = ExerciseTargetProfile(
        pitch_anchor_hz=anchor,
        pitch_low_hz=low,
        pitch_high_hz=high,
        resonance_anchor_hz=1120.0,
        history_count=2,
    )
    return {item.id: item for item in build_exercise_library(profile, FEMININE_REFERENCE)}


def _pitch_wrappers(recording: Recording, stream: str) -> dict[str, Callable[..., Any]]:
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


def _recording_stats(recording: Recording, stream: str) -> type[RollingPitchStats]:
    class RecordingStats(RollingPitchStats):
        def __init__(self, *, window_duration_s: float, min_voiced_frames: int = 3) -> None:
            super().__init__(
                window_duration_s=window_duration_s, min_voiced_frames=min_voiced_frames
            )
            self.log = StatsLog(stream, window_duration_s, min_voiced_frames)
            recording.rolling.append(self.log)

        def add(self, timestamp_s: float, estimate: PitchEstimate) -> None:
            super().add(timestamp_s, estimate)
            self.log.events.append(("add", timestamp_s, estimate, self.rolling_frame_count))

        def rolling_metrics(self) -> RealtimeRollingMetrics:
            result = super().rolling_metrics()
            self.log.events.append(("rolling_metrics", result, tuple(self._frames)))
            return result

    return RecordingStats


def _score_wrapper(recording: Recording, stream: str) -> Callable[..., Any]:
    def score_exercise_frame(definition: ExerciseDefinition, **kwargs: Any) -> Any:
        recording.scores.append(ScoreInput(stream, kwargs))
        return scoring.score_exercise_frame(definition, **kwargs)

    return score_exercise_frame


def _levels_wrapper(recording: Recording, stream: str) -> Callable[..., Any]:
    bounds = recording.packet_bounds.setdefault(stream, [])

    def compute_level_metrics(samples: np.ndarray, **kwargs: Any) -> Any:
        bounds.append(recording.call_counts())
        return levels.compute_level_metrics(samples, **kwargs)

    return compute_level_metrics


def _quality_wrapper(recording: Recording, stream: str) -> Callable[..., Any]:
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
            estimate = vocal_analyzer_core.estimate_f0(
                centered, sample_rate_hz=sample_rate_hz, min_confidence=0.0
            )
            periodicity = estimate.confidence
        recording.quality.append(QualityCall(stream, trace, actual, unrounded, periodicity))
        return trace.result

    return estimate_live_quality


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


def sibilant_streams() -> list[ReplayStream]:
    result = []
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(replay, "RECORDING_SECONDS", 60.0)
        for rate in MICROPHONE_RATES:
            samples = np.asarray(replay._recording(RECORDINGS["jfk"], rate), dtype=np.float32)
            sizes = tuple(len(chunk) for chunk in audio.chunk_20ms(samples, rate))
            result.append(ReplayStream(f"jfk-full-{rate}-20ms", samples, rate, sizes))
    return result


def live_streams() -> list[ReplayStream]:
    return [*streams(), *octave_streams(), *sibilant_streams()]


@cache
def replay_names() -> frozenset[str]:
    return frozenset(stream.name for stream in streams())


@cache
def analyzer_names() -> frozenset[str]:
    return frozenset(stream.name for stream in [*streams(), *octave_streams()])


def run_config(sample_rate_hz: int) -> RealtimeConfig:
    """Every live metric, and an exercise so the analyzer calls the scorer."""
    exercise = exercise_library(150.0, 180.0, 220.0)["constant-pitch"]
    return RealtimeConfig(
        sample_rate_hz=sample_rate_hz, enabled_metrics=ENABLED_METRICS, exercise=exercise
    )


def packet_dicts(packets: Iterable[Any]) -> list[dict[str, Any]]:
    """Each packet's ``to_dict()`` without its analysis latency, which is wall time."""
    result = []
    for packet in packets:
        item = packet.to_dict()
        del item["status"]["analysis_latency_ms"]
        result.append(item)
    return result


def _patches(recording: Recording, stream: str) -> Iterable[tuple[Any, str, Any]]:
    for target, wrapper in _pitch_wrappers(recording, stream).items():
        module_name, attribute = target.split(".")
        yield ESTIMATE_SITES[module_name], attribute, wrapper
    frames = resonance_frame_wrappers(recording.resonance, stream, recording.estimates)
    for attribute, wrapper in frames.items():
        yield resonance, attribute, wrapper
    yield analyzer, "VoicingGate", _recording_gate(recording, stream)
    yield analyzer, "RollingPitchStats", _recording_stats(recording, stream)
    yield analyzer, "score_exercise_frame", _score_wrapper(recording, stream)
    yield analyzer, "estimate_live_quality", _quality_wrapper(recording, stream)
    yield analyzer, "compute_level_metrics", _levels_wrapper(recording, stream)
    resonance_class = resonance_accumulator(recording.resonance, stream)
    yield analyzer, "StreamingResonanceAccumulator", resonance_class
    sibilant_class = sibilant_accumulator(recording.sibilants, stream)
    yield analyzer, "StreamingSibilantAccumulator", sibilant_class


@cache
def recorded_calls() -> Recording:
    recording = Recording()
    for stream in live_streams():
        with pytest.MonkeyPatch.context() as patch:
            for module, attribute, wrapper in _patches(recording, stream.name):
                patch.setattr(module, attribute, wrapper)
            live = analyzer.StreamingAnalyzer(run_config(stream.sample_rate_hz))
            packets = recording.packets.setdefault(stream.name, [])
            for chunk, timestamp_s in zip(stream.chunks(), chunk_timestamps(stream), strict=True):
                accepted = live.accept_samples(
                    chunk, sample_rate_hz=stream.sample_rate_hz, timestamp_s=timestamp_s
                )
                packets.extend(packet_dicts(accepted))
        recording.packet_bounds[stream.name].append(recording.call_counts())
    return recording
