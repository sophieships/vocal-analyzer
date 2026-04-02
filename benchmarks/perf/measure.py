"""Core performance measurement functions for the perf benchmark harness.

Functions that operate on benchmark audio accept a ``parselmouth.Sound``
so they can be tested with synthetic audio instead of fixture files.
"""

from __future__ import annotations

import resource
import statistics
import time
import tracemalloc

import numpy as np
import parselmouth

from vocal_analyzer.engine.analyzer import AnalysisConfig, analyze_sound


def measure_imports() -> dict[str, float]:
    """Time in-process reimports of parselmouth and vocal_analyzer.

    Returns timings in milliseconds. Because the modules are already
    loaded in the current process, this measures an unload/reimport
    approximation rather than a true cold-start import.
    """
    import importlib
    import sys

    def _matching_keys(root: str) -> list[str]:
        return [k for k in sys.modules if k == root or k.startswith(f"{root}.")]

    def _timed_reimport(import_target: str, root: str, original: dict[str, object]) -> float:
        for key in original:
            sys.modules.pop(key, None)

        t0 = time.perf_counter()
        try:
            importlib.import_module(import_target)
            return time.perf_counter() - t0
        finally:
            for key in _matching_keys(root):
                sys.modules.pop(key, None)
            sys.modules.update(original)

    # Snapshot module objects so we can restore them after timing.
    pm_modules = {k: sys.modules[k] for k in _matching_keys("parselmouth")}
    va_modules = {k: sys.modules[k] for k in _matching_keys("vocal_analyzer")}

    pm_elapsed = _timed_reimport("parselmouth", "parselmouth", pm_modules)
    va_elapsed = _timed_reimport("vocal_analyzer.engine.analyzer", "vocal_analyzer", va_modules)

    return {
        "parselmouth_ms": round(pm_elapsed * 1000, 1),
        "vocal_analyzer_ms": round(va_elapsed * 1000, 1),
        "total_ms": round((pm_elapsed + va_elapsed) * 1000, 1),
    }


def measure_analysis(
    sound: parselmouth.Sound,
    config: AnalysisConfig | None = None,
    runs: int = 5,
) -> dict[str, object]:
    """Time analysis across all three formant modes.

    A warmup run is executed and discarded before timed runs begin.
    Returns per-mode statistics (median, min, max, std) in milliseconds.
    """
    if runs < 1:
        raise ValueError("runs must be >= 1")

    config = config or AnalysisConfig()
    modes = ["whole", "per_vowel", "both"]
    mode_results: dict[str, dict[str, object]] = {}

    for mode in modes:
        cfg = AnalysisConfig(
            pitch_floor=config.pitch_floor,
            pitch_ceiling=config.pitch_ceiling,
            max_formant=config.max_formant,
            formant_mode=mode,
        )
        # Warmup
        analyze_sound(sound, config=cfg)

        timings: list[float] = []
        for _ in range(runs):
            t0 = time.perf_counter()
            analyze_sound(sound, config=cfg)
            t1 = time.perf_counter()
            timings.append((t1 - t0) * 1000)

        mode_results[mode] = {
            "median_ms": round(statistics.median(timings), 1),
            "min_ms": round(min(timings), 1),
            "max_ms": round(max(timings), 1),
            "std_ms": round(statistics.stdev(timings), 1) if len(timings) > 1 else 0.0,
            "runs": runs,
        }

    return {
        "duration_seconds": round(sound.get_total_duration(), 1),
        "modes": mode_results,
    }


def measure_memory(
    sound: parselmouth.Sound,
    config: AnalysisConfig | None = None,
) -> dict[str, float]:
    """Measure memory consumption during analysis.

    Returns peak RSS (process-wide) and analysis-only allocations in MB.
    """
    config = config or AnalysisConfig()

    tracemalloc.start()
    try:
        tracemalloc.reset_peak()
        analyze_sound(sound, config=config)
        _, analysis_peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    usage = resource.getrusage(resource.RUSAGE_SELF)
    # macOS reports ru_maxrss in bytes; Linux in kilobytes.
    import sys

    rss_bytes = usage.ru_maxrss
    if sys.platform != "darwin":
        rss_bytes *= 1024

    return {
        "peak_rss_mb": round(rss_bytes / 1024 / 1024, 1),
        "analysis_peak_mb": round(analysis_peak / 1024 / 1024, 1),
        "audio_array_mb": round(sound.values.nbytes / 1024 / 1024, 1),
    }


def measure_scaling(
    sound: parselmouth.Sound,
    durations: list[int | str],
    config: AnalysisConfig | None = None,
) -> list[dict[str, object]]:
    """Run analysis on time slices to check scaling linearity.

    *durations* is a list of seconds (int) or the string ``"full"``
    for the complete recording.  Durations exceeding the fixture are
    skipped.
    """
    config = config or AnalysisConfig()
    sr = sound.sampling_frequency
    total_duration = sound.get_total_duration()

    # Work with mono for consistent comparisons.
    values = np.mean(sound.values, axis=0) if sound.n_channels > 1 else sound.values[0]

    rows: list[dict[str, object]] = []
    for dur in durations:
        if dur == "full":
            slice_values = values
            actual_dur = total_duration
        else:
            dur_s = _parse_scaling_duration(dur)
            if dur_s > total_duration:
                continue
            end_sample = int(dur_s * sr)
            slice_values = values[:end_sample]
            actual_dur = dur_s

        slice_sound = parselmouth.Sound(slice_values.astype(np.float64), sampling_frequency=sr)

        cfg_both = AnalysisConfig(
            pitch_floor=config.pitch_floor,
            pitch_ceiling=config.pitch_ceiling,
            max_formant=config.max_formant,
            formant_mode="both",
        )
        cfg_whole = AnalysisConfig(
            pitch_floor=config.pitch_floor,
            pitch_ceiling=config.pitch_ceiling,
            max_formant=config.max_formant,
            formant_mode="whole",
        )

        # Warmup
        analyze_sound(slice_sound, config=cfg_both)

        t0 = time.perf_counter()
        result_both = analyze_sound(slice_sound, config=cfg_both)
        t1 = time.perf_counter()

        t2 = time.perf_counter()
        analyze_sound(slice_sound, config=cfg_whole)
        t3 = time.perf_counter()

        segments = 0
        if result_both.formants.per_vowel:
            segments = len(result_both.formants.per_vowel.vowel_segments)

        both_ms = round((t1 - t0) * 1000, 1)
        whole_ms = round((t3 - t2) * 1000, 1)
        rows.append({
            "duration_s": round(actual_dur, 1),
            "both_ms": both_ms,
            "whole_ms": whole_ms,
            "segments": segments,
            "ms_per_s": round(both_ms / actual_dur, 1) if actual_dur > 0 else 0.0,
        })

    return rows


def check_scaling_linearity(rows: list[dict[str, object]]) -> bool:
    """Return True if scaling across durations looks linear.

    Checks that the ratio of max to min ms-per-second is below 1.5.
    Returns True when fewer than two usable rows are available.
    """
    rates = [float(r["ms_per_s"]) for r in rows if float(r["ms_per_s"]) > 0]
    if len(rates) < 2:
        return True
    return max(rates) / min(rates) < 1.5


def _parse_scaling_duration(dur: int | str) -> int:
    if isinstance(dur, bool):
        raise ValueError(f"Invalid scaling duration {dur!r}. Use positive integers or 'full'.")
    if isinstance(dur, int):
        duration_s = dur
    elif isinstance(dur, str):
        try:
            duration_s = int(dur)
        except ValueError as exc:
            raise ValueError(
                f"Invalid scaling duration {dur!r}. Use positive integers or 'full'."
            ) from exc
    else:
        raise ValueError(f"Invalid scaling duration {dur!r}. Use positive integers or 'full'.")

    if duration_s < 1:
        raise ValueError(f"Invalid scaling duration {dur!r}. Use positive integers or 'full'.")
    return duration_s


def measure_file_info(sound: parselmouth.Sound) -> dict[str, object]:
    """Return basic audio metadata."""
    return {
        "duration_s": round(sound.get_total_duration(), 1),
        "sample_rate": int(sound.sampling_frequency),
        "channels": sound.n_channels,
        "samples": sound.n_samples,
        "array_mb": round(sound.values.nbytes / 1024 / 1024, 1),
    }
