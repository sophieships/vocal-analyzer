"""The installed runtime's identity for report provenance (ADR 0004)."""

from __future__ import annotations

import functools
import importlib
import subprocess
from pathlib import Path
from typing import Any

from vocal_analyzer import __version__

_PACKAGE_DIR = Path(__file__).resolve().parent


def _source_checkout_revision() -> str | None:
    """HEAD of the checkout this package is imported from, for an editable install."""
    root = _PACKAGE_DIR.parent.parent
    if root / "src" / "vocal_analyzer" != _PACKAGE_DIR or not (root / "pyproject.toml").is_file():
        return None
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return completed.stdout.strip() or None


@functools.cache
def runtime_descriptor() -> dict[str, Any]:
    """Package version and source revision, read once per process.

    A wheel or sdist carries the revision ``scripts/hatch_build.py`` wrote into
    ``vocal_analyzer/_build.py``; an editable install reads ``git rev-parse HEAD``
    from its checkout; otherwise the revision is null.
    """
    try:
        build = importlib.import_module("vocal_analyzer._build")
    except ModuleNotFoundError:
        build = None
    if build is not None and getattr(build, "REVISION", None):
        revision, source = build.REVISION, "build"
    else:
        revision = _source_checkout_revision()
        source = "git" if revision is not None else "none"
    return {
        "kind": "installed",
        "package_version": __version__,
        "revision": revision,
        "revision_source": source,
    }
