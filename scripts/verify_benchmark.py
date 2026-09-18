"""Run a verification lane repeatedly and append durable NDJSON telemetry."""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import resource
import shlex
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DEFAULT_OUTPUT = Path(".timings/verify.ndjson")


def percentile(values: Sequence[float], quantile: float) -> float:
    """Return the nearest-rank percentile used by the human summary."""
    if not values:
        raise ValueError("cannot compute a percentile of an empty sequence")
    ordered = sorted(values)
    rank = max(1, math.ceil(quantile * len(ordered)))
    return ordered[rank - 1]


def _git(args: list[str]) -> str:
    result = subprocess.run(
        ["git", *args], check=False, text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    )
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def _child_cpu_seconds() -> float:
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def _requested_workers(command: Sequence[str]) -> str:
    for index, token in enumerate(command):
        if token in {"-n", "--numprocesses"} and index + 1 < len(command):
            return command[index + 1]
        if token.startswith("--numprocesses="):
            return token.partition("=")[2]
    return os.environ.get("PYTEST_XDIST_AUTO_NUM_WORKERS", "command-default")


def _load_pytest_summary(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    if not path.exists():
        return None, "pytest telemetry was not emitted (lane may not invoke pytest)"
    try:
        return json.loads(path.read_text()), None
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"invalid pytest telemetry: {exc}"


def _run_once(
    command: Sequence[str], *, lane: str, cache_state: str, run_number: int
) -> dict[str, Any]:
    started_at = datetime.now(UTC).isoformat()
    before_cpu = _child_cpu_seconds()
    started = time.perf_counter()
    interrupted = False

    with tempfile.TemporaryDirectory(prefix="vocal-verify-") as tmp_dir:
        pytest_summary_path = Path(tmp_dir) / "pytest-summary.json"
        env = os.environ.copy()
        existing_plugins = env.get("PYTEST_PLUGINS", "").strip()
        plugin = "scripts.pytest_timing"
        env["PYTEST_PLUGINS"] = f"{existing_plugins},{plugin}" if existing_plugins else plugin
        env["VOCAL_PYTEST_TIMING_FILE"] = str(pytest_summary_path)

        process = subprocess.Popen(list(command), env=env, start_new_session=True)
        try:
            exit_status = process.wait()
        except KeyboardInterrupt:
            interrupted = True
            os.killpg(process.pid, signal.SIGTERM)
            try:
                exit_status = process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                exit_status = process.wait()
            exit_status = 130

        total_wall = time.perf_counter() - started
        cpu_seconds = _child_cpu_seconds() - before_cpu
        pytest_summary, instrumentation_error = _load_pytest_summary(pytest_summary_path)

    return {
        "schema_version": 1,
        "timestamp": started_at,
        "lane": lane,
        "cache_state": cache_state,
        "run_number": run_number,
        "command": list(command),
        "command_shell": shlex.join(command),
        "exit_status": exit_status,
        "interrupted": interrupted,
        "wall_seconds": round(total_wall, 6),
        "aggregate_cpu_seconds": round(cpu_seconds, 6),
        "git_sha": _git(["rev-parse", "HEAD"]),
        "git_tracked_dirty": bool(_git(["status", "--short", "--untracked-files=no"])),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "logical_cpu_count": os.cpu_count(),
        "requested_workers": _requested_workers(command),
        "pytest": pytest_summary,
        "instrumentation_error": instrumentation_error,
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--lane", default="verify")
    parser.add_argument("--cache-state", choices=("warm", "cold"), default="warm")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    command = list(args.command)
    if command and command[0] == "--":
        command.pop(0)
    if args.runs < 1:
        raise SystemExit("--runs must be at least 1")
    if not command:
        raise SystemExit("provide a command after --")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []
    first_failure = 0
    for run_number in range(1, args.runs + 1):
        print(f"[{args.lane}] run {run_number}/{args.runs}: {shlex.join(command)}", flush=True)
        record = _run_once(
            command,
            lane=args.lane,
            cache_state=args.cache_state,
            run_number=run_number,
        )
        with args.output.open("a") as stream:
            stream.write(json.dumps(record, sort_keys=True) + "\n")
        records.append(record)
        print(
            f"[{args.lane}] run {run_number}: wall={record['wall_seconds']:.3f}s "
            f"cpu={record['aggregate_cpu_seconds']:.3f}s exit={record['exit_status']}",
            flush=True,
        )
        if record["exit_status"] != 0:
            print(f"recorded failed/interrupted run in {args.output}", file=sys.stderr)
            if first_failure == 0:
                first_failure = int(record["exit_status"])

    walls = [float(record["wall_seconds"]) for record in records]
    cpus = [float(record["aggregate_cpu_seconds"]) for record in records]
    print(
        f"[{args.lane}] {len(records)} {args.cache_state} runs: "
        f"wall p50={percentile(walls, 0.50):.3f}s p95={percentile(walls, 0.95):.3f}s; "
        f"CPU p50={percentile(cpus, 0.50):.3f}s p95={percentile(cpus, 0.95):.3f}s; "
        f"records={args.output}",
        flush=True,
    )
    return first_failure


if __name__ == "__main__":
    raise SystemExit(main())
