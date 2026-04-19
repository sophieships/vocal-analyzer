"""Optional tier-3 neural inference infrastructure.

This module is the shared plumbing for neural models that future arcs
may opt into. It deliberately ships no models and no analyzer wiring
— importing this package does not import ``onnxruntime`` and does not
change the default install footprint.

Consumers opt in via::

    uv sync --extra neural

At call time, use :func:`is_available` to check whether
``onnxruntime`` is importable without raising.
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
    """Return True when onnxruntime imports and initialises cleanly.

    Contract: this function never raises. A clean import returns
    ``True``; any exception (missing package, failed GPU-provider
    init, broken wheel) returns ``False``. Callers that need the
    specific reason should call :func:`_require_onnxruntime` instead.
    """
    try:
        import onnxruntime  # type: ignore[import-not-found] # noqa: F401
    except Exception:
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
