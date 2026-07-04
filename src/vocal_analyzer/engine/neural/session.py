"""Thin loader for ``onnxruntime.InferenceSession`` objects.

This module is intentionally minimal. It verifies the artifact
against its manifest, opens an ``InferenceSession``, and hands it
back to the caller. Inference itself stays on the raw session
object so downstream arcs (WeSpeaker, ONNX-PESTO) can use the
standard onnxruntime API without a bespoke wrapper dialect.

The ``onnxruntime`` import happens inside the loader so importing
``vocal_analyzer.engine.neural.session`` does not require the
``[neural]`` extra.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from vocal_analyzer.engine.neural import _require_onnxruntime
from vocal_analyzer.engine.neural.manifest import (
    NeuralModelManifest,
    verify_sha256,
)

# Process-local cache of built InferenceSessions. Constructing one costs 100s of
# ms (weight load + graph optimization) and analyses run on a ThreadPoolExecutor,
# so building a fresh session per embedding was pure waste. ``InferenceSession``
# is documented thread-safe for concurrent ``run()`` calls, so one shared session
# per model is safe across worker threads. Keyed on the resolved path plus the
# file's size/mtime and the manifest sha256 so a re-downloaded or swapped model
# rebuilds instead of serving a stale handle. Mirrors the faster-whisper model
# cache in engine/_whisper_faster.py.
_SessionCacheKey = tuple[str, int, int, str]
_SESSION_CACHE: dict[_SessionCacheKey, Any] = {}
_SESSION_CACHE_LOCK = threading.Lock()


def load_inference_session(
    manifest: NeuralModelManifest,
    model_path: Path,
    *,
    providers: list[str] | None = None,
    session_options: Any | None = None,
) -> Any:
    """Load and return an ``onnxruntime.InferenceSession``.

    Args:
        manifest: Static description of the expected artifact.
        model_path: On-disk path to the ``.onnx`` file.
        providers: Optional explicit execution providers. When
            ``None``, onnxruntime's default resolution order applies
            (CPU on most installs; GPU-enabled wheels negotiate
            their own order).
        session_options: Optional ``onnxruntime.SessionOptions``
            instance. Passed through untouched when provided.

    Raises:
        OnnxRuntimeNotAvailableError: if onnxruntime cannot be
            imported. Raised before the file and sha checks so a
            user missing the ``[neural]`` extra gets the install
            hint before being asked to re-download or re-verify a
            model they could not load anyway.
        FileNotFoundError: if ``model_path`` does not exist.
        ModelIntegrityError: if the file's sha256 does not match the
            manifest.
    """
    onnxruntime = _require_onnxruntime()
    verify_sha256(model_path, manifest)
    return onnxruntime.InferenceSession(
        str(model_path),
        sess_options=session_options,
        providers=providers,
    )


def _session_cache_key(manifest: NeuralModelManifest, model_path: Path) -> _SessionCacheKey:
    stat = model_path.stat()
    return (str(model_path.resolve()), stat.st_size, stat.st_mtime_ns, manifest.sha256)


def get_cached_inference_session(
    manifest: NeuralModelManifest,
    model_path: Path,
) -> Any:
    """Return a process-cached ``InferenceSession``, building it on first use.

    Loads the session with default providers/options and caches it keyed on the
    model's resolved path, size, mtime, and manifest sha256. On a cache hit the
    file is not re-read or re-hashed. Use :func:`load_inference_session` directly
    when non-default ``providers``/``session_options`` are needed (those are not
    cached). Call :func:`clear_session_cache` for test isolation.
    """
    key = _session_cache_key(manifest, model_path)
    with _SESSION_CACHE_LOCK:
        cached = _SESSION_CACHE.get(key)
        if cached is not None:
            return cached
        # Build under the lock: there is effectively one model, so serializing
        # concurrent cold loads (rare, one-time) is simpler than a per-key
        # construction lock and cannot double-build.
        session = load_inference_session(manifest, model_path)
        _SESSION_CACHE[key] = session
        return session


def clear_session_cache() -> None:
    """Clear the process-local InferenceSession cache (test isolation)."""
    with _SESSION_CACHE_LOCK:
        _SESSION_CACHE.clear()


__all__ = [
    "clear_session_cache",
    "get_cached_inference_session",
    "load_inference_session",
]
