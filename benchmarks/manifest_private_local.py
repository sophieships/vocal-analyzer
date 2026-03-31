"""Private benchmark suite placeholder.

Local-only manifests and baselines should live under ``benchmarks/private_local/``
and stay out of git. The public harness can import this module safely even when
no private data has been configured yet.
"""

from __future__ import annotations

from pathlib import Path

from benchmarks.paths import PRIVATE_LOCAL_DIR


def manifest_path() -> Path:
    """Return the expected location of the local-only manifest file."""
    return PRIVATE_LOCAL_DIR / "manifest.json"
