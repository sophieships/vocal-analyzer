"""Probe for optional dependencies, shared by every layer that reports or picks one.

Uses :func:`importlib.util.find_spec`, so a probe never imports (or fails on) the
optional package itself. Stdlib-only, so the CLI, ``/api/v1/config`` and the
transcription backend resolver can all call it without loading the acoustics stack.
"""

from __future__ import annotations

import importlib.util


def module_installed(module: str) -> bool:
    """Return True when *module* can be located without importing it."""
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        # A parent package that fails to import, or a namespace edge case,
        # means the dependency is not usable — report it missing rather than
        # letting the probe raise.
        return False
