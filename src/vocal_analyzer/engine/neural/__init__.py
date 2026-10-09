"""Optional tier-3 neural inference infrastructure.

This module is the shared plumbing for neural models that future arcs
may opt into. It deliberately ships no models and no analyzer wiring
— importing this package does not import ``onnxruntime`` and does not
change the default install footprint.

Consumers opt in via::

    make sync

At call time, use :func:`is_available` to check whether
``onnxruntime`` is importable without raising.
"""

from __future__ import annotations

from types import ModuleType

from vocal_analyzer.engine.install_hints import SPEAKER_SIMILARITY_INSTALL_HINT


class OnnxRuntimeNotAvailableError(RuntimeError):
    """Raised when onnxruntime is not installed but a neural path was invoked."""


_INSTALL_HINT = f"onnxruntime is not installed. {SPEAKER_SIMILARITY_INSTALL_HINT}"


def is_available() -> bool:
    """Return True when onnxruntime imports and initialises cleanly.

    Contract: a clean import returns ``True``; the *expected* import
    failure modes of onnxruntime return ``False`` instead of raising:

    * ``ImportError`` — the package (or a C-extension dependency) is
      not installed.
    * ``OSError`` — a broken/incompatible wheel whose shared library
      cannot be loaded (e.g. a missing ``libcudart`` surfaces as
      ``OSError``).
    * ``RuntimeError`` — a GPU/execution-provider init failure raised
      at import time.

    Anything else (a programming error in our import probe, a
    ``ValueError``, etc.) is unexpected and propagates rather than
    being silently flattened to ``False``. ``BaseException`` subclasses
    like ``KeyboardInterrupt`` and ``SystemExit`` also still propagate
    so a user can Ctrl-C out of a hung import. Callers that want an
    actionable install hint for the missing-package case should call
    :func:`_require_onnxruntime`, which narrows to ``ImportError`` and
    re-raises :class:`OnnxRuntimeNotAvailableError`.
    """
    try:
        __import__("onnxruntime")
    except (ImportError, OSError, RuntimeError):
        return False
    return True


def _require_onnxruntime() -> ModuleType:
    """Import and return the onnxruntime module or raise a clear error."""
    try:
        module = __import__("onnxruntime")
    except ImportError as exc:
        raise OnnxRuntimeNotAvailableError(_INSTALL_HINT) from exc
    return module


__all__ = [
    "OnnxRuntimeNotAvailableError",
    "is_available",
]
