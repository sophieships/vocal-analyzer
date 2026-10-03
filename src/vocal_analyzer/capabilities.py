"""Optional-capability detection shared by the CLI ``doctor`` command and the
GET ``/api/v1/config`` ``capabilities`` field.

Probes use :func:`importlib.util.find_spec` so checking a capability never
imports (or fails on) an optional dependency. The WeSpeaker model-presence
check reads the manifest and cache resolver — both stdlib-only leaf modules,
not the parselmouth-backed ``speaker_embedding`` — so neither importing this
module nor calling any probe pulls the acoustics stack. That keeps ``cli.app``
(and the ``doctor`` command it registers) and every ``/api/v1/config`` request
free of parselmouth/numpy.
"""

from __future__ import annotations

import importlib.util


def _module_installed(module: str) -> bool:
    """Return True when *module* can be located without importing it."""
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        # A parent package that fails to import, or a namespace edge case,
        # means the dependency is not usable — report it missing rather than
        # letting the probe raise.
        return False


def wespeaker_model_present() -> bool:
    """Whether the WeSpeaker ONNX model file is present in the model cache.

    Imports the manifest and cache resolver lazily so importing this module
    stays free of the acoustics stack.
    """
    try:
        from vocal_analyzer.engine.neural.cache import resolve_model_path
        from vocal_analyzer.engine.neural.manifest import (
            WESPEAKER_VOXCELEB_RESNET34_MANIFEST,
        )

        manifest = WESPEAKER_VOXCELEB_RESNET34_MANIFEST
        return resolve_model_path(manifest.name, manifest.version, manifest.filename).exists()
    except Exception:
        return False


def transcription_capabilities() -> dict[str, bool]:
    """Which whisper backends are installed (faster-whisper CPU, MLX on Apple)."""
    return {
        "faster_whisper": _module_installed("faster_whisper"),
        "mlx": _module_installed("mlx_whisper"),
    }


def speaker_similarity_capabilities() -> dict[str, bool]:
    """Whether the ONNX runtime and the enrolled WeSpeaker model are available."""
    return {
        "onnxruntime": _module_installed("onnxruntime"),
        "model_present": wespeaker_model_present(),
    }


def synthesis_capabilities() -> dict[str, bool]:
    """Whether the pinned optional sketch renderer can be located."""
    return {"klattwerk": _module_installed("klattwerk")}


def capabilities() -> dict[str, dict[str, bool]]:
    """Full per-capability report for the ``/api/v1/config`` response."""
    return {
        "transcription": transcription_capabilities(),
        "synthesis": synthesis_capabilities(),
        "speaker_similarity": speaker_similarity_capabilities(),
    }
