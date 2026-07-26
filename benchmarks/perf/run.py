"""Run performance benchmarks and record results.

Usage::

    uv run python -m benchmarks.perf.run
    uv run python -m benchmarks.perf.run --runs 10
    uv run python -m benchmarks.perf.run --fixture /alt/path.mp3
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import parselmouth

from benchmarks._staging import cleanup_staging_dir, prepare_staging_dir, staging_run_dir
from benchmarks.perf.measure import (
    check_scaling_linearity,
    measure_analysis,
    measure_cli_subprocesses,
    measure_file_info,
    measure_imports,
    measure_memory,
    measure_scaling,
    measure_web_pipeline,
)
from benchmarks.perf.paths import (
    PERF_HISTORY_FILE,
    PERF_RUNS_DIR,
    ensure_perf_layout,
    resolve_default_fixture,
)
from benchmarks.perf.realtime import measure_exercise_scoring_latency, measure_realtime_stream
from benchmarks.perf.realtime_websocket import measure_realtime_websocket_loopback
from benchmarks.reporting import (
    environment_metadata,
    git_metadata,
    timestamp_slug,
    write_json,
)

DEFAULT_SCALING_DURATIONS: list[int | str] = [30, 60, 120, "full"]


# ---- artifact helpers -------------------------------------------------------


def _build_run_dir(ts: str, git: dict[str, object]) -> Path:
    short_sha = str(git.get("short_sha", "nogit"))
    return PERF_RUNS_DIR / f"{ts}-{short_sha}"


def _append_history(record: dict[str, object]) -> None:
    ensure_perf_layout()
    with PERF_HISTORY_FILE.open("a") as fh:
        fh.write(json.dumps(record, sort_keys=True) + "\n")


def _build_history_record(
    *,
    timestamp: str,
    git: dict[str, object],
    env: dict[str, str],
    file_info: dict[str, object],
    analysis: dict[str, object],
    memory: dict[str, float],
    scaling_linear: bool,
    artifact_dir: str,
    realtime: dict[str, object] | None = None,
    realtime_exercise: dict[str, object] | None = None,
    realtime_websocket: dict[str, object] | None = None,
    cli: dict[str, object] | None = None,
    web_pipeline: dict[str, object] | None = None,
) -> dict[str, object]:
    modes = analysis.get("modes", {})
    both = modes.get("both", {})
    whole = modes.get("whole", {})
    record = {
        "timestamp": timestamp,
        "branch": git.get("branch", "unknown"),
        "short_sha": git.get("short_sha", "unknown"),
        "dirty": git.get("dirty", False),
        "machine": env.get("machine", "unknown"),
        "python_version": env.get("python_version", "unknown"),
        "parselmouth_version": env.get("parselmouth_version", "unknown"),
        "fixture_duration_s": file_info.get("duration_s"),
        "both_median_ms": both.get("median_ms"),
        "whole_median_ms": whole.get("median_ms"),
        "peak_rss_mb": memory.get("peak_rss_mb"),
        "scaling_linear": scaling_linear,
        "artifact_dir": artifact_dir,
    }
    if realtime:
        record["realtime_p95_ms"] = realtime.get("p95_ms")
        record["realtime_packet_count"] = realtime.get("packet_count")
    if realtime_exercise:
        record["realtime_exercise_p95_ms"] = realtime_exercise.get("p95_ms")
        record["realtime_exercise_packet_count"] = realtime_exercise.get("packet_count")
    if realtime_websocket:
        record["realtime_ws_p95_ms"] = realtime_websocket.get("p95_ms")
        record["realtime_ws_packet_count"] = realtime_websocket.get("packet_count")
        finalization = realtime_websocket.get("finalization", {})
        record["realtime_ws_finalization_p95_ms"] = (
            finalization.get("p95_ms") if isinstance(finalization, dict) else None
        )
    if web_pipeline:
        phases = web_pipeline.get("phases", {})
        total = phases.get("total", {}) if isinstance(phases, dict) else {}
        analyze = phases.get("analyze_sound", {}) if isinstance(phases, dict) else {}
        record["web_total_median_ms"] = total.get("median_ms") if isinstance(total, dict) else None
        record["web_analyze_median_ms"] = (
            analyze.get("median_ms") if isinstance(analyze, dict) else None
        )
    if cli:
        analyze_cli = cli.get("analyze", {})
        transcribe_cli = cli.get("transcribe", {})
        record["cli_analyze_median_ms"] = (
            analyze_cli.get("median_ms") if isinstance(analyze_cli, dict) else None
        )
        record["cli_transcribe_median_ms"] = (
            transcribe_cli.get("median_ms") if isinstance(transcribe_cli, dict) else None
        )
    return record


def _render_summary_md(
    *,
    timestamp: str,
    git: dict[str, object],
    env: dict[str, str],
    file_info: dict[str, object],
    imports: dict[str, float],
    analysis: dict[str, object],
    memory: dict[str, float],
    scaling: list[dict[str, object]],
    scaling_linear: bool,
    realtime: dict[str, object] | None = None,
    realtime_exercise: dict[str, object] | None = None,
    realtime_websocket: dict[str, object] | None = None,
    cli: dict[str, object] | None = None,
    web_pipeline: dict[str, object] | None = None,
) -> str:
    lines = [
        "# Performance Benchmark Run",
        "",
        f"- Timestamp: {timestamp}",
        f"- Git SHA: {git.get('sha', 'unknown')}",
        f"- Branch: {git.get('branch', 'unknown')}",
        f"- Dirty: {git.get('dirty', False)}",
        f"- Machine: {env.get('machine', 'unknown')}",
        f"- Python: {env.get('python_version', 'unknown')}",
        f"- Parselmouth: {env.get('parselmouth_version', 'unknown')}",
        "",
        "## Fixture",
        "",
        f"- Duration: {file_info.get('duration_s')}s",
        f"- Sample rate: {file_info.get('sample_rate')} Hz",
        f"- Channels: {file_info.get('channels')}",
        f"- Array size: {file_info.get('array_mb')} MB",
        "",
        "## Import Times",
        "",
        f"- parselmouth: {imports.get('parselmouth_ms')}ms",
        f"- vocal_analyzer: {imports.get('vocal_analyzer_ms')}ms",
        "",
        "## Analysis Times",
        "",
        "| Mode | Median | Min | Max | Std |",
        "|------|--------|-----|-----|-----|",
    ]
    for mode_name in ("whole", "per_vowel", "both"):
        m = analysis.get("modes", {}).get(mode_name, {})
        lines.append(
            f"| {mode_name} | {m.get('median_ms')}ms "
            f"| {m.get('min_ms')}ms | {m.get('max_ms')}ms "
            f"| {m.get('std_ms')}ms |"
        )
    lines.extend(
        [
            "",
            "## Memory",
            "",
            f"- Peak RSS: {memory.get('peak_rss_mb')} MB",
            f"- Analysis allocations: {memory.get('analysis_peak_mb')} MB",
            f"- Audio array: {memory.get('audio_array_mb')} MB",
            "",
            "## Scaling",
            "",
            "| Duration | both (ms) | whole (ms) | ms/s | Segments |",
            "|----------|-----------|------------|------|----------|",
        ]
    )
    for row in scaling:
        lines.append(
            f"| {row['duration_s']}s | {row['both_ms']} "
            f"| {row['whole_ms']} | {row['ms_per_s']} | {row['segments']} |"
        )
    marker = "linear" if scaling_linear else "NON-LINEAR"
    lines.extend(["", f"Scaling: **{marker}**", ""])
    if realtime:
        cadence = realtime.get("cadence", {})
        over_budget = cadence.get("over_budget_packets") if isinstance(cadence, dict) else None
        lines.extend(
            [
                "## Realtime Engine",
                "",
                f"- Status: {realtime.get('status')}",
                f"- p50/p95/p99: {realtime.get('p50_ms')}ms / "
                f"{realtime.get('p95_ms')}ms / {realtime.get('p99_ms')}ms",
                f"- Packets: {realtime.get('packet_count')}",
                f"- Over-budget packets: {over_budget}",
                "",
            ]
        )
    if realtime_exercise:
        cadence = realtime_exercise.get("cadence", {})
        over_budget = cadence.get("over_budget_packets") if isinstance(cadence, dict) else None
        lines.extend(
            [
                "## Realtime Exercise Scoring",
                "",
                f"- Status: {realtime_exercise.get('status')}",
                f"- Exercise: {realtime_exercise.get('exercise_id')}",
                f"- p50/p95/p99: {realtime_exercise.get('p50_ms')}ms / "
                f"{realtime_exercise.get('p95_ms')}ms / "
                f"{realtime_exercise.get('p99_ms')}ms",
                f"- Packets: {realtime_exercise.get('packet_count')}",
                f"- Over-budget packets: {over_budget}",
                "",
            ]
        )
    if realtime_websocket:
        cadence = realtime_websocket.get("cadence", {})
        queue = realtime_websocket.get("queue_depth", {})
        finalization = realtime_websocket.get("finalization", {})
        lines.extend(
            [
                "## Realtime WebSocket Loopback",
                "",
                f"- Status: {realtime_websocket.get('status')}",
                f"- p50/p95/p99: {realtime_websocket.get('p50_ms')}ms / "
                f"{realtime_websocket.get('p95_ms')}ms / "
                f"{realtime_websocket.get('p99_ms')}ms",
                f"- Packets: {realtime_websocket.get('packet_count')}",
                f"- Max queue depth: {queue.get('max') if isinstance(queue, dict) else None}",
                f"- Dropped packets: "
                f"{queue.get('dropped_packets') if isinstance(queue, dict) else None}",
                f"- Over-budget packets: "
                f"{cadence.get('over_budget_packets') if isinstance(cadence, dict) else None}",
                f"- Fell behind cadence: "
                f"{cadence.get('fell_behind') if isinstance(cadence, dict) else None}",
                f"- Finalization p50/p95: "
                f"{finalization.get('p50_ms') if isinstance(finalization, dict) else None}ms / "
                f"{finalization.get('p95_ms') if isinstance(finalization, dict) else None}ms",
                "",
            ]
        )
    if web_pipeline:
        lines.extend(
            [
                "## Web-equivalent Pipeline",
                "",
                "| Phase | Status | Median | Min | Max |",
                "|-------|--------|--------|-----|-----|",
            ]
        )
        phases = web_pipeline.get("phases", {})
        if isinstance(phases, dict):
            for name, payload in phases.items():
                if not isinstance(payload, dict):
                    continue
                lines.append(
                    f"| {name} | {payload.get('status')} | "
                    f"{payload.get('median_ms', '')}ms | "
                    f"{payload.get('min_ms', '')}ms | {payload.get('max_ms', '')}ms |"
                )
        lines.append("")
    if cli:
        lines.extend(
            [
                "## CLI Subprocesses",
                "",
                "| Command | Status | Median | Min | Max |",
                "|---------|--------|--------|-----|-----|",
            ]
        )
        for name in ("analyze", "transcribe"):
            payload = cli.get(name, {})
            if not isinstance(payload, dict):
                continue
            lines.append(
                f"| {name} | {payload.get('status')} | "
                f"{payload.get('median_ms', '')}ms | "
                f"{payload.get('min_ms', '')}ms | {payload.get('max_ms', '')}ms |"
            )
        lines.append("")
    return "\n".join(lines)


# ---- terminal output ---------------------------------------------------------


def _print_summary(
    *,
    fixture_path: Path,
    file_info: dict[str, object],
    git: dict[str, object],
    env: dict[str, str],
    imports: dict[str, float],
    analysis: dict[str, object],
    memory: dict[str, float],
    scaling: list[dict[str, object]],
    scaling_linear: bool,
    run_dir: Path,
    realtime: dict[str, object] | None = None,
    realtime_exercise: dict[str, object] | None = None,
    realtime_websocket: dict[str, object] | None = None,
    cli: dict[str, object] | None = None,
    web_pipeline: dict[str, object] | None = None,
) -> None:
    print()
    print("=== Performance Benchmark Results ===")
    print(
        f"Fixture: {fixture_path} "
        f"({file_info['duration_s']}s, {file_info['channels']}ch, "
        f"{file_info['sample_rate']} Hz)"
    )
    sha = git.get("short_sha", "?")
    branch = git.get("branch", "?")
    dirty = ", dirty" if git.get("dirty") else ", clean"
    print(f"Git: {sha} ({branch}{dirty})")
    print(
        f"Machine: {env.get('machine', '?')} "
        f"({env.get('platform', '?')}, Python {env.get('python_version', '?')})"
    )
    print()
    print(
        f"Imports: parselmouth {imports['parselmouth_ms']}ms, "
        f"vocal_analyzer {imports['vocal_analyzer_ms']}ms"
    )
    print()
    print(f"{'Mode':<12} {'Median':>8} {'Min':>8} {'Max':>8} {'Std':>8}")
    for mode_name in ("whole", "per_vowel", "both"):
        m = analysis.get("modes", {}).get(mode_name, {})
        print(
            f"{mode_name:<12} {m.get('median_ms', 0):>7.0f}ms "
            f"{m.get('min_ms', 0):>7.0f}ms {m.get('max_ms', 0):>7.0f}ms "
            f"{m.get('std_ms', 0):>7.0f}ms"
        )
    print()
    print(
        f"Memory: {memory['peak_rss_mb']} MB peak RSS, "
        f"{memory['analysis_peak_mb']} MB analysis allocations"
    )
    print()
    print("Scaling (both mode):")
    for row in scaling:
        print(f"  {row['duration_s']:>5.0f}s -> {row['both_ms']:>7.0f}ms  ({row['ms_per_s']} ms/s)")
    marker = "linear" if scaling_linear else "NON-LINEAR"
    print(f"  Scaling: {marker}")
    if realtime:
        print()
        print(
            "Realtime: "
            f"p50 {realtime.get('p50_ms')}ms, "
            f"p95 {realtime.get('p95_ms')}ms, "
            f"p99 {realtime.get('p99_ms')}ms"
        )
    if realtime_exercise:
        print()
        print(
            "Realtime exercise scoring: "
            f"p50 {realtime_exercise.get('p50_ms')}ms, "
            f"p95 {realtime_exercise.get('p95_ms')}ms, "
            f"p99 {realtime_exercise.get('p99_ms')}ms"
        )
    if realtime_websocket:
        cadence = realtime_websocket.get("cadence", {})
        finalization = realtime_websocket.get("finalization", {})
        print()
        print(
            "Realtime WebSocket: "
            f"p50 {realtime_websocket.get('p50_ms')}ms, "
            f"p95 {realtime_websocket.get('p95_ms')}ms, "
            f"fell behind {cadence.get('fell_behind') if isinstance(cadence, dict) else '?'}"
        )
        if isinstance(finalization, dict):
            print(
                "  Finalization: "
                f"p95 {finalization.get('p95_ms')}ms, "
                f"job ids {finalization.get('job_ids')}"
            )
    if web_pipeline:
        print()
        print("Web-equivalent pipeline:")
        phases = web_pipeline.get("phases", {})
        if isinstance(phases, dict):
            for name, payload in phases.items():
                if not isinstance(payload, dict):
                    continue
                if payload.get("status") == "ok":
                    print(f"  {name:<34} {payload.get('median_ms', 0):>7.0f}ms median")
                else:
                    print(f"  {name:<34} {payload.get('status')} ({payload.get('reason', '')})")
    if cli:
        print()
        print("CLI subprocesses:")
        for name in ("analyze", "transcribe"):
            payload = cli.get(name, {})
            if not isinstance(payload, dict):
                continue
            if payload.get("status") == "ok":
                print(f"  {name:<10} {payload.get('median_ms', 0):>7.0f}ms median")
            else:
                print(f"  {name:<10} {payload.get('status')} ({payload.get('reason', '')})")
    print()
    print(f"Artifacts: {run_dir}")


def _parse_scaling_durations(raw: str | None) -> list[int | str]:
    if raw is None:
        return DEFAULT_SCALING_DURATIONS.copy()

    durations: list[int | str] = []
    for token in raw.split(","):
        value = token.strip()
        if not value:
            raise ValueError(
                "--scaling-durations must be a comma-separated list of positive integers or 'full'."
            )
        if value == "full":
            durations.append("full")
            continue
        try:
            seconds = int(value)
        except ValueError as exc:
            raise ValueError(
                f"Invalid scaling duration '{value}'. Use positive integers or 'full'."
            ) from exc
        if seconds < 1:
            raise ValueError(
                f"Invalid scaling duration '{value}'. Use positive integers or 'full'."
            )
        durations.append(seconds)

    return durations


def _load_fixture_sound(fixture_path: Path) -> parselmouth.Sound:
    try:
        return parselmouth.Sound(str(fixture_path))
    except Exception as exc:
        raise ValueError(f"Failed to load fixture audio: {fixture_path}") from exc


def _measure_step(label: str, fn):
    try:
        return fn()
    except Exception as exc:
        raise ValueError(f"Failed during {label} measurement: {exc}") from exc


def _write_artifacts(
    *,
    run_dir: Path,
    results_payload: dict[str, object],
    summary_md: str,
    history_record: dict[str, object],
) -> None:
    """Publish a fully staged run directory atomically.

    Individual files are written into a hidden staging directory first. The
    final rename makes the published `run_dir` appear atomically, but the files
    inside staging are not individually transactional if the process is killed
    before the rename completes.
    """
    staging_dir = staging_run_dir(run_dir)
    try:
        prepare_staging_dir(staging_dir)
        write_json(staging_dir / "results.json", results_payload)
        (staging_dir / "summary.md").write_text(summary_md)
        _append_history(history_record)
        os.rename(staging_dir, run_dir)
    except OSError as exc:
        raise ValueError(f"Failed to write benchmark artifacts under {run_dir}: {exc}") from exc
    finally:
        cleanup_staging_dir(staging_dir)


# ---- main --------------------------------------------------------------------


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fixture",
        type=Path,
        default=None,
        help="Path to the audio fixture file.",
    )
    parser.add_argument(
        "--runs",
        type=int,
        default=5,
        help="Number of timed runs per mode (default: 5).",
    )
    parser.add_argument(
        "--scaling-durations",
        type=str,
        default=None,
        help="Comma-separated durations in seconds for scaling check (e.g. 30,60,120,full).",
    )
    parser.add_argument(
        "--include-cli",
        action="store_true",
        help="Measure CLI subprocess timings.",
    )
    parser.add_argument(
        "--include-web",
        action="store_true",
        help="Measure web-equivalent pipeline phase timings.",
    )
    parser.add_argument(
        "--include-transcription",
        action="store_true",
        help="Include Whisper transcription phases when available.",
    )
    parser.add_argument(
        "--whisper-model",
        default="tiny",
        help="Whisper model to use for transcription benchmarks (default: tiny).",
    )
    parser.add_argument(
        "--whisper-backend",
        default="auto",
        help="Whisper backend to use for transcription benchmarks (default: auto).",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    fixture_path: Path = args.fixture or resolve_default_fixture()

    if not fixture_path.exists():
        raise SystemExit(
            f"Fixture not found: {fixture_path}\n"
            "Run: uv run python -m benchmarks.perf.setup --source /path/to/recording.<format>"
        )

    if args.runs < 1:
        raise SystemExit("--runs must be >= 1")

    try:
        scaling_durations = _parse_scaling_durations(args.scaling_durations)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    ensure_perf_layout()

    print(f"Loading fixture: {fixture_path}")
    try:
        sound = _load_fixture_sound(fixture_path)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    file_info = measure_file_info(sound)

    print(
        f"  {file_info['duration_s']}s, {file_info['channels']}ch, "
        f"{file_info['sample_rate']} Hz, {file_info['array_mb']} MB"
    )

    print("Measuring imports...")
    try:
        imports = _measure_step("imports", measure_imports)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    print(f"Measuring analysis ({args.runs} runs per mode)...")
    try:
        analysis = _measure_step(
            "analysis",
            lambda: measure_analysis(sound, runs=args.runs),
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    print("Measuring memory...")
    try:
        memory = _measure_step("memory", lambda: measure_memory(sound))
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    print("Measuring scaling...")
    try:
        scaling = _measure_step(
            "scaling",
            lambda: measure_scaling(sound, scaling_durations),
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    scaling_linear = check_scaling_linearity(scaling)

    print("Measuring realtime engine...")
    try:
        realtime = _measure_step(
            "realtime",
            lambda: measure_realtime_stream(runs=args.runs),
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    print("Measuring realtime exercise scoring...")
    try:
        realtime_exercise = _measure_step(
            "realtime exercise scoring",
            lambda: measure_exercise_scoring_latency(runs=args.runs),
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    print("Measuring realtime WebSocket loopback...")
    try:
        realtime_websocket = _measure_step(
            "realtime websocket",
            lambda: measure_realtime_websocket_loopback(runs=args.runs),
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    include_web = bool(getattr(args, "include_web", False))
    include_cli = bool(getattr(args, "include_cli", False))
    include_transcription = bool(getattr(args, "include_transcription", False))
    whisper_model = str(getattr(args, "whisper_model", "tiny"))
    whisper_backend = str(getattr(args, "whisper_backend", "auto"))

    web_pipeline = None
    if include_web:
        print("Measuring web-equivalent pipeline phases...")
        try:
            web_pipeline = _measure_step(
                "web pipeline",
                lambda: measure_web_pipeline(
                    fixture_path,
                    runs=args.runs,
                    include_transcription=include_transcription,
                    whisper_model=whisper_model,
                    whisper_backend=whisper_backend,
                ),
            )
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc

    cli = None
    if include_cli:
        print("Measuring CLI subprocesses...")
        try:
            cli = _measure_step(
                "cli subprocesses",
                lambda: measure_cli_subprocesses(
                    fixture_path,
                    runs=args.runs,
                    include_transcription=include_transcription,
                    whisper_model=whisper_model,
                    whisper_backend=whisper_backend,
                ),
            )
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc

    # Collect metadata.
    git = git_metadata()
    env = environment_metadata()
    ts = timestamp_slug()
    run_dir = _build_run_dir(ts, git)

    _print_summary(
        fixture_path=fixture_path,
        file_info=file_info,
        git=git,
        env=env,
        imports=imports,
        analysis=analysis,
        memory=memory,
        scaling=scaling,
        scaling_linear=scaling_linear,
        run_dir=run_dir,
        realtime=realtime,
        realtime_exercise=realtime_exercise,
        realtime_websocket=realtime_websocket,
        cli=cli,
        web_pipeline=web_pipeline,
    )

    # Write artifacts.
    results_payload = {
        "timestamp": ts,
        "git": git,
        "environment": env,
        "file_info": file_info,
        "imports": imports,
        "analysis": analysis,
        "memory": memory,
        "scaling": scaling,
        "scaling_linear": scaling_linear,
        "realtime": realtime,
        "realtime_exercise": realtime_exercise,
        "realtime_websocket": realtime_websocket,
        "web_pipeline": web_pipeline,
        "cli": cli,
    }

    summary_md = _render_summary_md(
        timestamp=ts,
        git=git,
        env=env,
        file_info=file_info,
        imports=imports,
        analysis=analysis,
        memory=memory,
        scaling=scaling,
        scaling_linear=scaling_linear,
        realtime=realtime,
        realtime_exercise=realtime_exercise,
        realtime_websocket=realtime_websocket,
        cli=cli,
        web_pipeline=web_pipeline,
    )

    # Append to history.
    history_record = _build_history_record(
        timestamp=ts,
        git=git,
        env=env,
        file_info=file_info,
        analysis=analysis,
        memory=memory,
        scaling_linear=scaling_linear,
        artifact_dir=str(run_dir),
        realtime=realtime,
        realtime_exercise=realtime_exercise,
        realtime_websocket=realtime_websocket,
        cli=cli,
        web_pipeline=web_pipeline,
    )
    try:
        _write_artifacts(
            run_dir=run_dir,
            results_payload=results_payload,
            summary_md=summary_md,
            history_record=history_record,
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
