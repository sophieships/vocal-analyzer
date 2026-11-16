"""Realtime engine performance measurements.

Each measurement runs one live analyzer: ``rust``, the core the server runs, or ``python``,
the reference it was ported from, on the same synthetic stream. ``python -m
benchmarks.perf.realtime`` prints both as JSON.
"""

from __future__ import annotations

import argparse
import json
import resource
import subprocess
import sys
import time
from collections.abc import Callable

import numpy as np

from vocal_analyzer.exercises.library import build_exercise_library
from vocal_analyzer.exercises.models import ExerciseDefinition
from vocal_analyzer.exercises.targets import ExerciseTargetProfile
from vocal_analyzer.models.profiles import FEMININE_REFERENCE
from vocal_analyzer.realtime.analyzer import StreamingAnalyzer
from vocal_analyzer.realtime.core_analyzer import CoreStreamingAnalyzer, PacketAnalyzer
from vocal_analyzer.realtime.models import RealtimeConfig

BROWSER_METRICS = ("levels", "pitch", "rolling_pitch", "sibilants", "quality", "resonance")
ANALYZERS: dict[str, Callable[[RealtimeConfig], PacketAnalyzer]] = {
    "rust": CoreStreamingAnalyzer,
    "python": StreamingAnalyzer,
}


def measure_realtime_stream(
    *,
    runs: int = 5,
    sample_rate_hz: int = 48_000,
    duration_s: float = 1.0,
    packet_duration_s: float = 0.020,
    budget_ms: float = 20.0,
    exercise: ExerciseDefinition | None = None,
    analyzer: str = "rust",
) -> dict[str, object]:
    """Measure synthetic realtime stream processing latency.

    ``compute_ms`` is the analyzer's own per-packet time (``status.analysis_latency_ms``);
    ``call_ms`` is the wall time of each ``accept_samples`` call that returned packets,
    which adds the binding's JSON round trip for ``rust``. Each holds every run's median,
    p95 and max, and their median, minimum and maximum across runs.
    """
    factory = ANALYZERS[analyzer]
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
    compute_runs: list[list[float]] = []
    call_runs: list[list[float]] = []
    packet_count = 0
    over_budget = 0

    for _ in range(runs):
        session = factory(
            RealtimeConfig(
                sample_rate_hz=sample_rate_hz,
                enabled_metrics=BROWSER_METRICS,
                packet_duration_s=packet_duration_s,
                exercise=exercise,
            )
        )
        compute_ms: list[float] = []
        call_ms: list[float] = []
        for start in range(0, len(samples), packet_samples):
            chunk = samples[start : start + packet_samples]
            timestamp_s = start / sample_rate_hz
            called = time.perf_counter()
            packets = session.accept_samples(
                chunk,
                sample_rate_hz=sample_rate_hz,
                timestamp_s=timestamp_s,
            )
            if packets:
                call_ms.append((time.perf_counter() - called) * 1000.0)
            for packet in packets:
                elapsed_ms = packet.status.analysis_latency_ms
                compute_ms.append(elapsed_ms)
                packet_count += 1
                if elapsed_ms > budget_ms:
                    over_budget += 1
        timings_ms.extend(compute_ms)
        compute_runs.append(compute_ms)
        call_runs.append(call_ms)

    if not timings_ms:
        return {"status": "skipped", "reason": "no packets emitted"}

    return {
        "status": "ok",
        "analyzer": analyzer,
        "sample_rate_hz": sample_rate_hz,
        "enabled_metrics": list(BROWSER_METRICS),
        "duration_s": duration_s,
        "runs": runs,
        "packet_count": packet_count,
        "p50_ms": round(float(np.percentile(timings_ms, 50)), 3),
        "p95_ms": round(float(np.percentile(timings_ms, 95)), 3),
        "p99_ms": round(float(np.percentile(timings_ms, 99)), 3),
        "compute_ms": run_spread(compute_runs),
        "call_ms": run_spread(call_runs),
        "cadence": {
            "budget_ms": budget_ms,
            "over_budget_packets": over_budget,
            "fell_behind_budget": over_budget > 0,
        },
    }


def run_spread(runs: list[list[float]]) -> dict[str, object]:
    """Each run's median, p95 and max, and each statistic's median and range across runs."""
    per_run = [
        {
            "median_ms": float(np.median(values)),
            "p95_ms": float(np.percentile(values, 95)),
            "max_ms": float(np.max(values)),
        }
        for values in runs
        if values
    ]
    across = (
        {
            stat: {
                "median": round(float(np.median([run[stat] for run in per_run])), 3),
                "min": round(min(run[stat] for run in per_run), 3),
                "max": round(max(run[stat] for run in per_run), 3),
            }
            for stat in ("median_ms", "p95_ms", "max_ms")
        }
        if per_run
        else {}
    )
    return {
        "per_run": [{stat: round(value, 3) for stat, value in run.items()} for run in per_run],
        "across_runs": across,
    }


def measure_session_peak_rss(
    *, analyzer: str = "rust", sample_rate_hz: int = 48_000, duration_s: int = 60
) -> dict[str, object]:
    """Peak RSS of a fresh process before and after one session analyzes ``duration_s``.

    The child imports everything and builds the one-second stream first, so the growth
    between the two peaks is the session's: the analyzer and the packets it returns.
    """
    ANALYZERS[analyzer]
    script = (
        "import benchmarks.perf.realtime as m; "
        f"m._print_session_peak_rss({analyzer!r}, {sample_rate_hz}, {int(duration_s)})"
    )
    output = subprocess.run(
        [sys.executable, "-c", script], check=True, capture_output=True, text=True
    ).stdout
    return dict(json.loads(output))


def _print_session_peak_rss(analyzer: str, sample_rate_hz: int, duration_s: int) -> None:
    # Linux reports ru_maxrss in KiB, macOS in bytes.
    unit = 1 if sys.platform == "darwin" else 1024
    second = _synthetic_stream(sample_rate_hz=sample_rate_hz, duration_s=1.0)
    session = ANALYZERS[analyzer](
        RealtimeConfig(sample_rate_hz=sample_rate_hz, enabled_metrics=BROWSER_METRICS)
    )
    before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * unit
    hop = round(0.020 * sample_rate_hz)
    packets = 0
    # 180 Hz and 360 Hz complete whole cycles in a second, so the repeated second is
    # one continuous tone.
    for index in range(duration_s):
        for start in range(0, sample_rate_hz, hop):
            packets += len(
                session.accept_samples(
                    second[start : start + hop],
                    sample_rate_hz=sample_rate_hz,
                    timestamp_s=index + start / sample_rate_hz,
                )
            )
    after = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * unit
    mib = 1024 * 1024
    print(
        json.dumps(
            {
                "analyzer": analyzer,
                "duration_s": duration_s,
                "packet_count": packets,
                "peak_rss_before_mib": round(before / mib, 1),
                "peak_rss_after_mib": round(after / mib, 1),
                "session_growth_mib": round((after - before) / mib, 1),
            }
        )
    )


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
    exercise = build_exercise_library(profile, FEMININE_REFERENCE)[0]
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


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--analyzer", choices=sorted(ANALYZERS), nargs="+", default=["rust", "python"]
    )
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--duration-s", type=float, default=10.0)
    parser.add_argument("--sample-rate-hz", type=int, default=48_000)
    parser.add_argument("--rss-duration-s", type=int, default=60)
    args = parser.parse_args(argv)
    results = {
        name: {
            "stream": measure_realtime_stream(
                runs=args.runs,
                sample_rate_hz=args.sample_rate_hz,
                duration_s=args.duration_s,
                analyzer=name,
            ),
            "session_peak_rss": measure_session_peak_rss(
                analyzer=name,
                sample_rate_hz=args.sample_rate_hz,
                duration_s=args.rss_duration_s,
            ),
        }
        for name in args.analyzer
    }
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
