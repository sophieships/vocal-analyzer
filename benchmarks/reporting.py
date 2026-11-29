"""Reporting helpers for benchmark artifacts."""

from __future__ import annotations

import json
import platform
import resource
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import parselmouth

from benchmarks.models import EnvironmentMetadata, GitMetadata, Lane, RunMetadata, RunSummary
from vocal_analyzer.benchmark_reader.models import BenchmarkFailureRow, BenchmarkResultRow


def now_utc() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(UTC)


def peak_rss_bytes() -> int:
    """This process's peak resident memory in bytes (macOS reports bytes, Linux KiB)."""
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024


def timestamp_slug(value: datetime | None = None) -> str:
    """Return a sortable timestamp suitable for artifact directories."""
    value = value or now_utc()
    return value.strftime("%Y%m%dT%H%M%SZ")


def write_json(path: Path, payload: object) -> None:
    """Write pretty JSON to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def _run_git_command(*args: str) -> str | None:
    result = subprocess.run(
        ["git", *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    value = result.stdout.strip()
    return value or None


def git_metadata() -> GitMetadata:
    """Collect the git metadata needed to interpret benchmark runs."""
    sha = _run_git_command("rev-parse", "HEAD")
    short_sha = _run_git_command("rev-parse", "--short", "HEAD")
    branch = _run_git_command("branch", "--show-current")
    if sha is None or short_sha is None:
        return {
            "sha": "<unknown>",
            "short_sha": "nogit",
            "branch": "no-git",
            "dirty": False,
        }
    if branch is None:
        branch = f"detached-{short_sha}"
    dirty_output = _run_git_command("status", "--short")
    dirty = bool(dirty_output)
    return {
        "sha": sha,
        "short_sha": short_sha,
        "branch": branch,
        "dirty": dirty,
    }


def environment_metadata() -> EnvironmentMetadata:
    """Collect local environment metadata for one benchmark run."""
    return {
        "machine": platform.node(),
        "platform": platform.platform(),
        "python_version": platform.python_version(),
        "parselmouth_version": parselmouth.__version__,
    }


def summarize_results(
    rows: list[BenchmarkResultRow],
    failures: list[BenchmarkFailureRow] | None = None,
) -> RunSummary:
    """Create a compact summary across analyzed files."""
    failures = failures or []
    buckets = Counter(row["bucket"] for row in rows)
    source_kinds = Counter(row["source_kind"] for row in rows)
    return {
        "total_files": len(rows) + len(failures),
        "passed_files": len(rows),
        "failed_files": len(failures),
        "buckets": dict(buckets),
        "source_kinds": dict(source_kinds),
    }


def render_summary_markdown(
    metadata: RunMetadata,
    summary: RunSummary,
    failures: list[BenchmarkFailureRow] | None = None,
    *,
    lane: Lane,
) -> str:
    """Render a readable benchmark run summary."""
    failures = failures or []
    lines = [
        "# Benchmark Run",
        "",
        f"- Timestamp: {metadata['timestamp']}",
        f"- Suite: {metadata['suite']}",
        f"- Lane: {lane}",
        f"- Corridor ceiling search: {metadata.get('corridor', 'off')}",
        f"- Git SHA: {metadata['git']['sha']}",
        f"- Branch: {metadata['git']['branch']}",
        f"- Dirty worktree: {metadata['git']['dirty']}",
        f"- Machine: {metadata['environment']['machine']}",
        f"- Python: {metadata['environment']['python_version']}",
        f"- Parselmouth: {metadata['environment']['parselmouth_version']}",
        "",
        "## Counts",
        "",
        f"- Total files: {summary['total_files']}",
        f"- Passed files: {summary['passed_files']}",
        f"- Failed files: {summary['failed_files']}",
    ]
    for bucket, count in sorted(summary["buckets"].items()):
        lines.append(f"- Bucket `{bucket}`: {count}")
    for source_kind, count in sorted(summary["source_kinds"].items()):
        lines.append(f"- Source kind `{source_kind}`: {count}")
    if failures:
        lines.extend(["", "## Failed Entries", ""])
        for failure in failures:
            entry_id = failure.get("entry_id", "<unknown-entry>")
            error_type = failure.get("error_type", "Error")
            message = failure.get("error", "<no-message>")
            lines.append(f"- `{entry_id}`: {error_type} - {message}")
    lines.append("")
    return "\n".join(lines)
