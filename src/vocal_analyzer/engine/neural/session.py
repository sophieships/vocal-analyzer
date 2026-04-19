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

from pathlib import Path
from typing import Any

from vocal_analyzer.engine.neural import _require_onnxruntime
from vocal_analyzer.engine.neural.manifest import (
    NeuralModelManifest,
    verify_sha256,
)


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


__all__ = ["load_inference_session"]
