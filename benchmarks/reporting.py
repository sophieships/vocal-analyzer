"""Reporting helpers for benchmark artifacts."""

from __future__ import annotations

import json
import platform
import subprocess
from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import parselmouth


def now_utc() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(UTC)


def timestamp_slug(value: datetime | None = None) -> str:
    """Return a sortable timestamp suitable for artifact directories."""
    value = value or now_utc()
    return value.strftime("%Y%m%dT%H%M%SZ")


def write_json(path: Path, payload: object) -> None:
    """Write pretty JSON to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def git_metadata() -> dict[str, object]:
    """Collect the git metadata needed to interpret benchmark runs."""
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    short_sha = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], text=True).strip()
    branch = subprocess.check_output(["git", "branch", "--show-current"], text=True).strip()
    dirty = bool(subprocess.check_output(["git", "status", "--short"], text=True).strip())
    return {
        "sha": sha,
        "short_sha": short_sha,
        "branch": branch,
        "dirty": dirty,
    }


def environment_metadata() -> dict[str, str]:
    """Collect local environment metadata for one benchmark run."""
    return {
        "machine": platform.node(),
        "platform": platform.platform(),
        "python_version": platform.python_version(),
        "parselmouth_version": parselmouth.__version__,
    }


def summarize_results(rows: list[dict[str, object]]) -> dict[str, object]:
    """Create a compact summary across analyzed files."""
    buckets = Counter(row["bucket"] for row in rows)
    source_kinds = Counter(row["source_kind"] for row in rows)
    return {
        "total_files": len(rows),
        "buckets": dict(buckets),
        "source_kinds": dict(source_kinds),
    }


def render_summary_markdown(metadata: dict[str, object], summary: dict[str, object]) -> str:
    """Render a readable benchmark run summary."""
    lines = [
        "# Benchmark Run",
        "",
        f"- Timestamp: {metadata['timestamp']}",
        f"- Suite: {metadata['suite']}",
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
    ]
    for bucket, count in sorted(summary["buckets"].items()):
        lines.append(f"- Bucket `{bucket}`: {count}")
    for source_kind, count in sorted(summary["source_kinds"].items()):
        lines.append(f"- Source kind `{source_kind}`: {count}")
    lines.append("")
    return "\n".join(lines)


def asdict_rows(values: list[object]) -> list[dict[str, object]]:
    """Convert dataclasses into dictionaries."""
    return [asdict(value) for value in values]
