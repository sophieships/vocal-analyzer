"""Every call the reference resonance accumulator makes over the replay set.

The reference ``StreamingAnalyzer`` runs on each of the 40 replay streams with every
live metric enabled (``analyzer_calls.ENABLED_METRICS``, which includes
``"resonance"``). Its ``StreamingResonanceAccumulator`` is replaced by a subclass that
logs the constructor arguments, every ``add_samples`` call (samples and ``min_rms``) with
the ``frame_count`` after it, and every ``metrics`` result with the rows in its trailing
window. ``resonance._voiced_frame_formants`` and ``resonance.estimate_frame_formants``
are wrapped where the accumulator calls them: each frame keeps its pitch gate's
unsettled decisions (``pitch_trace``) and, when voiced, the LPC frame and its formant
trace (``formant_trace``). ``analyzer_calls`` records the pitch calls but keeps no frames,
hence this second recorder.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cache
from typing import Any

import numpy as np
import pytest

from tests.test_rust_core.analyzer_calls import ENABLED_METRICS
from tests.test_rust_core.formant_trace import FormantTrace, trace_frame_formants
from tests.test_rust_core.foundation_frames import chunk_timestamps, streams
from tests.test_rust_core.pitch_trace import trace_estimate_f0
from vocal_analyzer.realtime import analyzer, resonance
from vocal_analyzer.realtime.models import RealtimeConfig, RealtimeResonanceEstimate


@dataclass(frozen=True)
class FormantCall:
    stream: str
    frame: np.ndarray
    kwargs: dict[str, Any]
    result: tuple[float, float, float] | None
    trace: FormantTrace


@dataclass(frozen=True)
class FrameRow:
    """One ``_voiced_frame_formants`` call: the row it added to the accumulator."""

    pitch_unsettled: frozenset[str]
    formant_call: int | None
    result: tuple[float, float, float] | None


@dataclass
class AccumulatorLog:
    stream: str
    kwargs: dict[str, Any]
    # ("add", samples, min_rms, frame_count) or ("metrics", estimate, window row ids).
    events: list[tuple[Any, ...]] = field(default_factory=list)


@dataclass
class ResonanceRecording:
    formant_calls: list[FormantCall] = field(default_factory=list)
    rows: list[FrameRow] = field(default_factory=list)
    accumulators: list[AccumulatorLog] = field(default_factory=list)


def _wrap_frames(recording: ResonanceRecording, stream: str) -> dict[str, Any]:
    original_frame = resonance._voiced_frame_formants
    original_formants = resonance.estimate_frame_formants

    def estimate_frame_formants(frame: np.ndarray, **kwargs: Any) -> Any:
        result = original_formants(frame, **kwargs)
        trace_kwargs = {key: kwargs[key] for key in ("sample_rate_hz", "formant_ceiling_hz")}
        trace = trace_frame_formants(
            frame,
            min_rms=kwargs.get("min_rms", 1e-4),
            peak_filter=kwargs["peak_filter"],
            **trace_kwargs,
        )
        recording.formant_calls.append(
            FormantCall(stream, np.array(frame, copy=True), kwargs, result, trace)
        )
        return result

    def voiced_frame_formants(frame: np.ndarray, **kwargs: Any) -> Any:
        pitch = trace_estimate_f0(
            frame, sample_rate_hz=kwargs["sample_rate_hz"], min_rms=kwargs["min_rms"]
        )
        before = len(recording.formant_calls)
        result = original_frame(frame, **kwargs)
        call = before if len(recording.formant_calls) > before else None
        recording.rows.append(FrameRow(frozenset(pitch.unsettled), call, result))
        return result

    return {
        "_voiced_frame_formants": voiced_frame_formants,
        "estimate_frame_formants": estimate_frame_formants,
    }


def _recording_accumulator(
    recording: ResonanceRecording, stream: str
) -> type[resonance.StreamingResonanceAccumulator]:
    class RecordingAccumulator(resonance.StreamingResonanceAccumulator):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**kwargs)
            self.log = AccumulatorLog(stream, kwargs)
            self.row_ids: list[int] = []
            recording.accumulators.append(self.log)

        def add_samples(self, samples: np.ndarray, *, min_rms: float = 1e-4) -> None:
            before = len(recording.rows)
            super().add_samples(samples, min_rms=min_rms)
            self.row_ids.extend(range(before, len(recording.rows)))
            copied = np.array(samples, dtype=np.float32, copy=True)
            self.log.events.append(("add", copied, min_rms, self.frame_count))

        def metrics(self) -> RealtimeResonanceEstimate:
            estimate = super().metrics()
            window = tuple(self.row_ids[len(self.row_ids) - self.frame_count :])
            self.log.events.append(("metrics", estimate, window if self.frame_count else ()))
            return estimate

    return RecordingAccumulator


@cache
def recorded_resonance() -> ResonanceRecording:
    recording = ResonanceRecording()
    for stream in streams():
        with pytest.MonkeyPatch.context() as patch:
            for name, wrapper in _wrap_frames(recording, stream.name).items():
                patch.setattr(resonance, name, wrapper)
            patch.setattr(
                analyzer,
                "StreamingResonanceAccumulator",
                _recording_accumulator(recording, stream.name),
            )
            config = RealtimeConfig(
                sample_rate_hz=stream.sample_rate_hz, enabled_metrics=ENABLED_METRICS
            )
            live = analyzer.StreamingAnalyzer(config)
            for chunk, timestamp_s in zip(stream.chunks(), chunk_timestamps(stream), strict=True):
                live.accept_samples(
                    chunk, sample_rate_hz=stream.sample_rate_hz, timestamp_s=timestamp_s
                )
    return recording
