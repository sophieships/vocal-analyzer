"""Shared helpers for staging benchmark run artifacts before publish."""

from __future__ import annotations

import shutil
from contextlib import suppress
from pathlib import Path


def staging_run_dir(run_dir: Path) -> Path:
    """Return the hidden staging directory used before publishing a run."""
    return run_dir.parent / ".staging" / run_dir.name


def prepare_staging_dir(staging_dir: Path) -> None:
    """Start from an empty staging directory, even after a crashed prior run."""
    shutil.rmtree(staging_dir, ignore_errors=True)
    staging_dir.mkdir(parents=True, exist_ok=True)


def cleanup_staging_dir(staging_dir: Path) -> None:
    """Remove a staged run directory and clean up the parent when empty."""
    shutil.rmtree(staging_dir, ignore_errors=True)
    with suppress(OSError):
        staging_dir.parent.rmdir()
