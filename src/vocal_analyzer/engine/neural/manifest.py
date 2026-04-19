"""Versioned manifest and integrity verification for neural models.

A manifest is the static contract between a neural arc and the
``.onnx`` file it expects on disk: name, version, expected sha256,
and a human-readable description of the input/output shape. The
engine verifies a file against its manifest before handing it to
``onnxruntime``, so a corrupted or mismatched download fails with a
clear error instead of producing silently wrong inference results.

No model ships with the repo; no manifest is registered here. Each
future neural arc (WeSpeaker, ONNX-PESTO) supplies its own manifest
object and passes it into :func:`load_inference_session`.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

_SHA256_HEX_LENGTH: Final[int] = 64
_READ_CHUNK_BYTES: Final[int] = 1024 * 1024


class ModelIntegrityError(RuntimeError):
    """Raised when a model file does not match its manifest's sha256."""


@dataclass(frozen=True)
class NeuralModelManifest:
    """Static, versioned description of a single neural model artifact.

    ``input_spec`` and ``output_spec`` are plain strings so the
    manifest stays JSON-friendly and easy to diff; strict shape
    checking is the caller's responsibility once the ONNX session
    is live.
    """

    name: str
    version: str
    sha256: str
    filename: str
    description: str = ""
    input_spec: str = ""
    output_spec: str = ""
    tags: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("manifest.name must be non-empty")
        if not self.version:
            raise ValueError("manifest.version must be non-empty")
        if not self.filename:
            raise ValueError("manifest.filename must be non-empty")
        normalized = self.sha256.lower()
        if len(normalized) != _SHA256_HEX_LENGTH:
            raise ValueError(
                f"manifest.sha256 must be a {_SHA256_HEX_LENGTH}-character hex digest"
            )
        if any(ch not in "0123456789abcdef" for ch in normalized):
            raise ValueError("manifest.sha256 must be lowercase hex digits")
        object.__setattr__(self, "sha256", normalized)


def compute_sha256(path: Path) -> str:
    """Return the lowercase hex sha256 of ``path``."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(_READ_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def verify_sha256(path: Path, manifest: NeuralModelManifest) -> None:
    """Raise :class:`ModelIntegrityError` if ``path`` does not match.

    The file must exist; a missing file is surfaced as
    ``FileNotFoundError`` so the caller can distinguish "model never
    downloaded" from "model corrupted".
    """
    if not path.exists():
        raise FileNotFoundError(f"model file not found: {path}")
    actual = compute_sha256(path)
    if actual != manifest.sha256:
        raise ModelIntegrityError(
            f"sha256 mismatch for {manifest.name}@{manifest.version}: "
            f"expected {manifest.sha256}, got {actual}"
        )


__all__ = [
    "ModelIntegrityError",
    "NeuralModelManifest",
    "compute_sha256",
    "verify_sha256",
]
