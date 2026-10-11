"""Realtime engine performance measurements."""

from __future__ import annotations

import numpy as np

from vocal_analyzer.exercises.library import build_exercise_library
from vocal_analyzer.exercises.models import ExerciseDefinition
from vocal_analyzer.exercises.targets import ExerciseTargetProfile
from vocal_analyzer.models.profiles import DEFAULT_PROFILE_KEY, get_profile
from vocal_analyzer.realtime.analyzer import StreamingAnalyzer
from vocal_analyzer.realtime.models import RealtimeConfig

BROWSER_METRICS = ("levels", "pitch", "rolling_pitch", "sibilants", "quality", "resonance")


def measure_realtime_stream(
    *,
    runs: int = 5,
    sample_rate_hz: int = 48_000,
    duration_s: float = 1.0,
    packet_duration_s: float = 0.020,
    budget_ms: float = 20.0,
    exercise: ExerciseDefinition | None = None,
) -> dict[str, object]:
    """Measure synthetic realtime stream processing latency."""
    if runs < 1:
        raise ValueError("runs must be >= 1")
    if sample_rate_hz <= 0:
        raise ValueError("sample_rate_hz must be positive")
    if duration_s <= 0:
        raise ValueError("duration_s must be positive")
    if packet_duration_s <= 0:
        raise ValueError("packet_duration_s must be positive")

    samples = _synthetic_stream(sample_rate_hz=sample_rate_hz, duration_s=duration_s)
    packet_samples = max(1, round(packet_duration_s * sample_rate_hz))
    timings_ms: list[float] = []
    packet_count = 0
    over_budget = 0

    for _ in range(runs):
        analyzer = StreamingAnalyzer(
            RealtimeConfig(
                sample_rate_hz=sample_rate_hz,
                enabled_metrics=BROWSER_METRICS,
                packet_duration_s=packet_duration_s,
                exercise=exercise,
            )
        )
        for start in range(0, len(samples), packet_samples):
            chunk = samples[start : start + packet_samples]
            timestamp_s = start / sample_rate_hz
            packets = analyzer.accept_samples(
                chunk,
                sample_rate_hz=sample_rate_hz,
                timestamp_s=timestamp_s,
            )
            for packet in packets:
                elapsed_ms = packet.status.analysis_latency_ms
                timings_ms.append(elapsed_ms)
                packet_count += 1
                if elapsed_ms > budget_ms:
                    over_budget += 1

    if not timings_ms:
        return {"status": "skipped", "reason": "no packets emitted"}

    return {
        "status": "ok",
        "sample_rate_hz": sample_rate_hz,
        "enabled_metrics": list(BROWSER_METRICS),
        "duration_s": duration_s,
        "runs": runs,
        "packet_count": packet_count,
        "p50_ms": round(float(np.percentile(timings_ms, 50)), 3),
        "p95_ms": round(float(np.percentile(timings_ms, 95)), 3),
        "p99_ms": round(float(np.percentile(timings_ms, 99)), 3),
        "cadence": {
            "budget_ms": budget_ms,
            "over_budget_packets": over_budget,
            "fell_behind_budget": over_budget > 0,
        },
    }


def _synthetic_stream(*, sample_rate_hz: int, duration_s: float) -> np.ndarray:
    t = np.arange(round(sample_rate_hz * duration_s), dtype=np.float64) / sample_rate_hz
    voiced = 0.35 * np.sin(2.0 * np.pi * 180.0 * t)
    harmonic = 0.12 * np.sin(2.0 * np.pi * 360.0 * t)
    return (voiced + harmonic).astype(np.float32)


def measure_exercise_scoring_latency(
    *,
    runs: int = 5,
    sample_rate_hz: int = 48_000,
    duration_s: float = 1.0,
    packet_duration_s: float = 0.020,
    budget_ms: float = 20.0,
) -> dict[str, object]:
    """Measure realtime packet latency with pitch exercise scoring enabled."""
    profile = ExerciseTargetProfile(
        pitch_anchor_hz=180.0,
        pitch_low_hz=150.0,
        pitch_high_hz=220.0,
        resonance_anchor_hz=1100.0,
        history_count=3,
    )
    exercise = build_exercise_library(profile, get_profile(DEFAULT_PROFILE_KEY))[0]
    result = measure_realtime_stream(
        runs=runs,
        sample_rate_hz=sample_rate_hz,
        duration_s=duration_s,
        packet_duration_s=packet_duration_s,
        budget_ms=budget_ms,
        exercise=exercise,
    )
    result["exercise_id"] = exercise.id
    return result
