"""Core performance measurement functions for the perf benchmark harness.

Functions that operate on benchmark audio accept a ``parselmouth.Sound``
so they can be tested with synthetic audio instead of fixture files.
"""

from __future__ import annotations

import resource
import statistics
import subprocess
import sys
import time
import tracemalloc
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import TypeVar

import numpy as np
import parselmouth

from vocal_analyzer.engine.analyzer import (
    AnalysisConfig,
    analyze_sound,
    analyze_workspace,
    prepare_analysis_workspace,
)
from vocal_analyzer.engine.audio import load_audio
from vocal_analyzer.engine.timeline import extract_timeline_from_workspace
from vocal_analyzer.engine.vowel_formants import extract_segment_formants

_T = TypeVar("_T")

# Mirror web/api.py: only these top-level modules are considered
# optional transcription dependencies. An ImportError naming any other
# module (e.g., a refactor break in vocal_analyzer.engine.transcription)
# must propagate, not be silently downgraded to "skipped".
_OPTIONAL_TRANSCRIPTION_MODULES: frozenset[str] = frozenset(
    {
        "faster_whisper",
        "ctranslate2",
        "mlx",
        "mlx_whisper",
        "onnxruntime",
    }
)


def _config_for_mode(config: AnalysisConfig, *, mode: str) -> AnalysisConfig:
    """Preserve caller config while overriding only the formant mode."""
    return replace(config, formant_mode=mode)


def _summarize_ms(timings: list[float]) -> dict[str, object]:
    if not timings:
        return {"status": "skipped"}
    return {
        "status": "ok",
        "median_ms": round(statistics.median(timings), 1),
        "min_ms": round(min(timings), 1),
        "max_ms": round(max(timings), 1),
        "std_ms": round(statistics.stdev(timings), 1) if len(timings) > 1 else 0.0,
        "runs": len(timings),
    }


def _timed_call(fn: Callable[[], _T]) -> tuple[_T, float]:
    t0 = time.perf_counter()
    value = fn()
    t1 = time.perf_counter()
    return value, (t1 - t0) * 1000


def _skipped(reason: str) -> dict[str, object]:
    return {"status": "skipped", "reason": reason}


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
        cfg = _config_for_mode(config, mode=mode)
        # Warmup
        analyze_sound(sound, config=cfg)

        timings: list[float] = []
        for _ in range(runs):
            t0 = time.perf_counter()
            analyze_sound(sound, config=cfg)
            t1 = time.perf_counter()
            timings.append((t1 - t0) * 1000)

        mode_results[mode] = _summarize_ms(timings)

    return {
        "duration_seconds": round(sound.get_total_duration(), 1),
        "modes": mode_results,
    }


def measure_web_pipeline(
    fixture_path: Path,
    config: AnalysisConfig | None = None,
    runs: int = 5,
    *,
    include_transcription: bool = False,
    whisper_model: str = "tiny",
    whisper_backend: str = "auto",
) -> dict[str, object]:
    """Time a local web-equivalent pipeline by phase.

    This intentionally measures fresh per-recording computation each run:
    audio is reloaded, the analysis workspace is rebuilt, and timeline
    payloads are re-serialized. It does not read persisted job/result
    caches, and callers should keep that contract if a cache layer is
    introduced later. In-process model caches that mirror steady-state
    web behavior (notably the warm faster-whisper model) are intentionally
    retained — the warmup-discard below ensures the first model load does
    not contaminate the timed sample.
    """
    if runs < 1:
        raise ValueError("runs must be >= 1")

    config = config or AnalysisConfig()
    phase_timings: dict[str, list[float]] = {
        "load_audio": [],
        "transcription": [],
        "analyze_sound": [],
        "timeline_extraction": [],
        "transcript_segment_formants": [],
        "web_display_summary_chart_prep": [],
        "total": [],
    }

    def run_once() -> tuple[dict[str, float], dict[str, object]]:
        phase_elapsed: dict[str, float] = {}
        transcription_status: dict[str, object] = (
            {"status": "ok"} if include_transcription else _skipped("disabled")
        )
        total_start = time.perf_counter()

        sound, elapsed = _timed_call(lambda: load_audio(fixture_path))
        phase_elapsed["load_audio"] = elapsed

        transcript = None
        if include_transcription:
            try:
                from vocal_analyzer.engine.transcription import (
                    WhisperNotAvailableError,
                    transcribe_audio,
                )

                transcript, elapsed = _timed_call(
                    lambda: transcribe_audio(
                        fixture_path,
                        model_name=whisper_model,
                        backend=whisper_backend,
                    )
                )
                phase_elapsed["transcription"] = elapsed
                duration_seconds = sound.get_total_duration()
                transcription_status = {
                    "status": "ok",
                    "model": whisper_model,
                    "requested_backend": whisper_backend,
                    "backend": transcript.backend_name or whisper_backend,
                    "duration_seconds": round(duration_seconds, 1),
                    "elapsed_ms": round(elapsed, 1),
                    "rtf": round((elapsed / 1000) / duration_seconds, 4),
                    "word_count": len(transcript.segments),
                    "text_prefix": transcript.full_text[:80],
                }
            except WhisperNotAvailableError as exc:
                transcription_status = _skipped(str(exc))
            except ImportError as exc:
                failed_module = (exc.name or "").split(".", 1)[0]
                if failed_module not in _OPTIONAL_TRANSCRIPTION_MODULES:
                    raise
                transcription_status = _skipped(
                    f"optional transcription dependency unavailable: {exc}"
                )

        workspace_result, elapsed = _timed_call(
            lambda sound=sound, transcript=transcript: _analyze_via_workspace(
                sound,
                config,
                fixture_path,
                transcript.segments if transcript is not None else None,
            )
        )
        workspace, result = workspace_result
        phase_elapsed["analyze_sound"] = elapsed

        selected_formant_ceiling = result.formants.formant_ceiling_hz

        timeline, elapsed = _timed_call(
            lambda workspace=workspace: extract_timeline_from_workspace(workspace)
        )
        phase_elapsed["timeline_extraction"] = elapsed

        if transcript is not None and result.voiced_times is not None:
            vowel_formants, elapsed = _timed_call(
                lambda workspace=workspace, transcript=transcript, voiced_times=result.voiced_times, selected_formant_ceiling=selected_formant_ceiling, pitch_median_hz=result.pitch.median: (  # noqa: E501
                    extract_segment_formants(
                        workspace.sound,
                        transcript.segments,
                        voiced_times,
                        max_formant=selected_formant_ceiling,
                        pitch_median_hz=pitch_median_hz,
                        formant_obj=(
                            workspace.formant_analysis.formant
                            if workspace.formant_analysis is not None
                            else None
                        ),
                    )
                )
            )
            transcript.vowel_formants = vowel_formants
            phase_elapsed["transcript_segment_formants"] = elapsed

        _, elapsed = _timed_call(
            lambda result=result, timeline=timeline: _prepare_web_display_payload(
                result,
                timeline,
            )
        )
        phase_elapsed["web_display_summary_chart_prep"] = elapsed
        phase_elapsed["total"] = (time.perf_counter() - total_start) * 1000
        return phase_elapsed, transcription_status

    # Match measure_analysis: discard one warmup run so one-time imports,
    # Praat initialization, and optional in-process Whisper model loading do
    # not contaminate the timed steady-state sample.
    _, transcription_status = run_once()
    initial_transcription_state = transcription_status.get("status")

    for run_idx in range(runs):
        elapsed_by_phase, transcription_status = run_once()
        # Detect mid-loop divergence: if transcription succeeded earlier
        # and later failed (or vice versa), the analyze_sound and
        # transcript_segment_formants timings now mix transcript-aware
        # and transcript-less workloads. Reporting either as a single
        # aggregate would silently misrepresent steady-state cost.
        if transcription_status.get("status") != initial_transcription_state:
            raise RuntimeError(
                "Transcription status diverged between benchmark runs "
                f"(warmup={initial_transcription_state!r}, "
                f"run {run_idx + 1}={transcription_status.get('status')!r}). "
                "The remaining timings would mix transcript-aware and "
                "transcript-less workloads; aborting rather than reporting "
                "misleading aggregates."
            )
        for phase, elapsed in elapsed_by_phase.items():
            phase_timings[phase].append(elapsed)

    phases: dict[str, object] = {}
    for phase, timings in phase_timings.items():
        if phase == "transcription" and (
            not include_transcription or transcription_status.get("status") == "skipped"
        ):
            phases[phase] = transcription_status
        elif phase == "transcript_segment_formants" and not timings:
            phases[phase] = _skipped("no transcript segments")
        else:
            phases[phase] = _summarize_ms(timings)

    return {
        "runs": runs,
        "result_cache": {"enabled": False},
        "transcription": transcription_status,
        "phases": phases,
    }


def _prepare_web_display_payload(result, timeline) -> dict[str, object]:
    from vocal_analyzer.summaries.interpreter import generate_summary
    from vocal_analyzer.summaries.metric_registry import (
        build_metric_displays,
        metric_display_to_dict,
    )
    from vocal_analyzer.visualizations import (
        render_vowel_bars_svg,
        render_vowel_space_svg,
    )

    metric_displays = build_metric_displays(result)
    return {
        "analysis": result.to_dict(),
        "timeline": timeline.to_dict(),
        "metrics": [metric_display_to_dict(m) for m in metric_displays],
        "summary": generate_summary(result),
        "vowel_space_svg": render_vowel_space_svg(result) or None,
        "vowel_bars_svg": render_vowel_bars_svg(result) or None,
    }


def _analyze_via_workspace(
    sound: parselmouth.Sound,
    config: AnalysisConfig,
    fixture_path: Path,
    transcript_segments,
):
    workspace = prepare_analysis_workspace(
        sound,
        config=config,
        file_path=str(fixture_path),
    )
    result = analyze_workspace(
        workspace,
        config=config,
        transcript_segments=transcript_segments,
    )
    return workspace, result


def measure_cli_subprocesses(
    fixture_path: Path,
    runs: int = 5,
    *,
    include_transcription: bool = False,
    whisper_model: str = "tiny",
    whisper_backend: str = "auto",
) -> dict[str, object]:
    """Time CLI subprocesses using the same commands a local user runs."""
    if runs < 1:
        raise ValueError("runs must be >= 1")

    analyze_cmd = [
        "uv",
        "run",
        "vocal-analyzer",
        "analyze",
        str(fixture_path),
        "--format",
        "json",
        "--no-save",
    ]
    results: dict[str, object] = {
        "result_cache": {"enabled": False},
        "analyze": _measure_subprocess_command(analyze_cmd, runs=runs),
    }

    if include_transcription:
        if _transcription_deps_available(whisper_backend):
            transcribe_cmd = [
                "uv",
                "run",
                "vocal-analyzer",
                "transcribe",
                str(fixture_path),
                "--format",
                "json",
                "--model",
                whisper_model,
                "--backend",
                whisper_backend,
            ]
            results["transcribe"] = _measure_subprocess_command(
                transcribe_cmd,
                runs=runs,
            )
        else:
            results["transcribe"] = _skipped(
                f"transcription backend {whisper_backend!r} is not installed"
            )
    else:
        results["transcribe"] = _skipped("disabled")

    return results


def _transcription_deps_available(backend: str) -> bool:
    if backend == "mlx":
        try:
            import mlx_whisper  # type: ignore[import-untyped]
        except ImportError:
            return False
        return True

    if backend == "auto":
        try:
            import mlx_whisper  # noqa: F401  # type: ignore[import-untyped]
        except ImportError:
            pass
        else:
            return True

    try:
        import faster_whisper  # noqa: F401  # type: ignore[import-untyped]
    except ImportError as exc:
        # Mirror measure_web_pipeline's gating: only treat optional
        # transcription modules as "not installed". Any other ImportError
        # (e.g., a future faster_whisper submodule break) propagates so
        # the operator sees the real failure instead of a misleading
        # "faster-whisper is not installed" subprocess result.
        failed_module = (exc.name or "").split(".", 1)[0]
        if failed_module not in _OPTIONAL_TRANSCRIPTION_MODULES:
            raise
        return False
    return True


def _measure_subprocess_command(command: list[str], *, runs: int) -> dict[str, object]:
    timings: list[float] = []
    last_returncode = 0
    last_stderr = ""
    for _ in range(runs):
        t0 = time.perf_counter()
        completed = subprocess.run(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        timings.append((time.perf_counter() - t0) * 1000)
        last_returncode = completed.returncode
        last_stderr = completed.stderr.strip()
        if completed.returncode != 0:
            return {
                **_summarize_ms(timings),
                "status": "failed",
                "command": command,
                "returncode": completed.returncode,
                "stderr_tail": last_stderr[-1000:],
            }

    return {
        **_summarize_ms(timings),
        "command": command,
        "returncode": last_returncode,
        "stderr_tail": last_stderr[-1000:],
        "python_executable": sys.executable,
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

        cfg_both = _config_for_mode(config, mode="both")
        cfg_whole = _config_for_mode(config, mode="whole")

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
        rows.append(
            {
                "duration_s": round(actual_dur, 1),
                "both_ms": both_ms,
                "whole_ms": whole_ms,
                "segments": segments,
                "ms_per_s": round(both_ms / actual_dur, 1) if actual_dur > 0 else 0.0,
            }
        )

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
