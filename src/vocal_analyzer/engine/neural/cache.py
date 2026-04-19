"""Filesystem conventions for neural model artifacts.

Models are never bundled with the wheel. A downstream consumer (a
specific neural arc, a CI pipeline, or a developer) provides the
ONNX file, and this module tells them where it should live on disk.

Default layout::

    <cache>/models/<name>/<version>/<filename>

``<cache>`` is resolved in order:

1. ``VOCAL_ANALYZER_MODEL_CACHE`` environment variable, when set.
2. :func:`platformdirs.user_cache_dir` for ``vocal-analyzer``.

The helpers only compute paths. They do not create directories,
download files, or touch the filesystem — callers own acquisition.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Final

from platformdirs import user_cache_dir

CACHE_ENV_VAR: Final[str] = "VOCAL_ANALYZER_MODEL_CACHE"
_MODELS_SUBDIR: Final[str] = "models"


def default_model_cache_dir() -> Path:
    """Return the root directory where neural model files should live."""
    override = os.environ.get(CACHE_ENV_VAR, "").strip()
    if override:
        return Path(override)
    return Path(user_cache_dir("vocal-analyzer")) / _MODELS_SUBDIR


def resolve_model_path(
    name: str,
    version: str,
    filename: str,
    *,
    cache_dir: Path | None = None,
) -> Path:
    """Return the expected path for a neural model artifact.

    Args:
        name: Model identifier (e.g. ``"wespeaker-voxceleb-resnet34"``).
        version: Model version tag (e.g. ``"v1"``, ``"2024-03-01"``).
        filename: ONNX file name as shipped by the model publisher.
        cache_dir: Optional override for the cache root. Defaults to
            :func:`default_model_cache_dir`. Tests pass a tmp_path.
    """
    if not name:
        raise ValueError("name must be a non-empty string")
    if not version:
        raise ValueError("version must be a non-empty string")
    if not filename:
        raise ValueError("filename must be a non-empty string")

    root = cache_dir if cache_dir is not None else default_model_cache_dir()
    return root / name / version / filename


__all__ = [
    "CACHE_ENV_VAR",
    "default_model_cache_dir",
    "resolve_model_path",
]
