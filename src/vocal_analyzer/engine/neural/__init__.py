"""Optional tier-3 neural inference infrastructure.

This module is the shared plumbing for neural models that future arcs
may opt into (e.g. WeSpeaker embeddings, ONNX-backed pitch trackers).
It deliberately ships no models and no analyzer wiring — importing
this package does not import ``onnxruntime`` and does not change
default install footprint.

Consumers opt in via::

    uv sync --extra neural

At call time, use :func:`is_available` to check whether
``onnxruntime`` is importable, or let :func:`_require_onnxruntime`
raise :class:`OnnxRuntimeNotAvailableError` with an actionable hint.
"""

from __future__ import annotations

from types import ModuleType


class OnnxRuntimeNotAvailableError(RuntimeError):
    """Raised when onnxruntime is not installed but a neural path was invoked."""


_INSTALL_HINT = (
    "onnxruntime is not installed. Install it with:\n"
    "  uv sync --extra neural"
)


def is_available() -> bool:
    """Return True when onnxruntime can be imported, False otherwise.

    Safe to call in hot paths — this function never raises and never
    triggers onnxruntime's first-import side effects unless the
    runtime is already installed.
    """
    try:
        import onnxruntime  # type: ignore[import-not-found] # noqa: F401
    except ImportError:
        return False
    return True


def _require_onnxruntime() -> ModuleType:
    """Import and return the onnxruntime module or raise a clear error."""
    try:
        import onnxruntime  # type: ignore[import-not-found]
    except ImportError as exc:
        raise OnnxRuntimeNotAvailableError(_INSTALL_HINT) from exc
    return onnxruntime


__all__ = [
    "OnnxRuntimeNotAvailableError",
    "is_available",
]
