"""Versioned manifest and integrity verification for neural models.

A manifest is the static contract between a neural arc and the
``.onnx`` file it expects on disk: name, version, expected sha256,
and a human-readable description of the input/output shape. The
engine verifies a file against its manifest before handing it to
``onnxruntime``, so a corrupted or mismatched download fails with a
clear error instead of producing silently wrong inference results.

No model ships with the repo. The pinned WeSpeaker manifest lives here
as a lightweight, stdlib-only constant so capability probes (``doctor``,
``/api/v1/config``) can read it without importing the parselmouth-backed
embedding module. Each future neural arc (ONNX-PESTO, ...) adds its own
manifest object here and passes it into :func:`load_inference_session`.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, NamedTuple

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
            raise ValueError(f"manifest.sha256 must be a {_SHA256_HEX_LENGTH}-character hex digest")
        if any(ch not in "0123456789abcdef" for ch in normalized):
            raise ValueError("manifest.sha256 must be lowercase hex digits")
        object.__setattr__(self, "sha256", normalized)


# Pinned to the WeSpeaker "Large Margin" fine-tuned ResNet34 checkpoint
# released on Hugging Face (Wespeaker/wespeaker-voxceleb-resnet34-LM).
# When the upstream publisher re-releases the file, bump `version` and
# update `sha256` together; mismatched hashes are a hard integrity
# failure at session-load time, not a silent fallback. Lives in this
# stdlib-only module (not speaker_embedding.py) so capability probes can
# read it without pulling parselmouth/numpy.
WESPEAKER_VOXCELEB_RESNET34_MANIFEST: Final[NeuralModelManifest] = NeuralModelManifest(
    name="wespeaker_voxceleb_resnet34",
    version="LM",
    filename="voxceleb_resnet34_LM.onnx",
    sha256="7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068",
    description=(
        "WeSpeaker VoxCeleb ResNet34 large-margin fine-tuned speaker "
        "embedder (256-d). Accepts an 80-bin log-mel fbank feature "
        "matrix; returns a single 256-d embedding."
    ),
    input_spec="float32[1, T, 80]",
    output_spec="float32[1, 256]",
    tags=("speaker-embedding", "wespeaker", "voxceleb"),
)


# sha256 of the UTF-8 preprocessing recipe in docs/neural/wespeaker.md
# ("Cohorts and upgrades"), which names engine/neural/features.py by its own
# sha256. The browser stamps the same value (web/app/inference/speaker-identity.ts),
# so editing features.py or the recipe needs a new identity on both sides.
WESPEAKER_PREPROCESSING_ID: Final[str] = (
    "114537c08f23d34dbf0df7b208717449af19ed6b9690fc54ff1a998312dce3d5"
)


class SpeakerEmbeddingIdentity(NamedTuple):
    """Everything that must match for two speaker embeddings to be compared.

    Records written before the artifact and preprocessing fields existed carry
    ``None`` there, so they never equal a current identity.
    """

    model_name: str
    model_version: str
    artifact_sha256: str | None
    preprocessing_id: str | None


WESPEAKER_EMBEDDING_IDENTITY: Final[SpeakerEmbeddingIdentity] = SpeakerEmbeddingIdentity(
    model_name=WESPEAKER_VOXCELEB_RESNET34_MANIFEST.name,
    model_version=WESPEAKER_VOXCELEB_RESNET34_MANIFEST.version,
    artifact_sha256=WESPEAKER_VOXCELEB_RESNET34_MANIFEST.sha256,
    preprocessing_id=WESPEAKER_PREPROCESSING_ID,
)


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
    "WESPEAKER_EMBEDDING_IDENTITY",
    "WESPEAKER_PREPROCESSING_ID",
    "WESPEAKER_VOXCELEB_RESNET34_MANIFEST",
    "ModelIntegrityError",
    "NeuralModelManifest",
    "SpeakerEmbeddingIdentity",
    "compute_sha256",
    "verify_sha256",
]
