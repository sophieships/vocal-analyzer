"""Private per-session WeSpeaker embedding sidecars.

Raw speaker embeddings are sensitive and are not part of the public analysis
or session JSON. The web worker stores one validated sidecar inside the owning
job directory; deleting the job therefore removes the embedding automatically.
"""

from __future__ import annotations

import contextlib
import json
import stat
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from typing import Final

from vocal_analyzer.storage.atomic import atomic_write_text

SESSION_EMBEDDING_FILENAME: Final[str] = "speaker-embedding.json"
SESSION_EMBEDDING_SCHEMA_VERSION: Final[int] = 1


@dataclass(frozen=True)
class SessionEmbedding:
    """A model-versioned embedding owned by one saved analysis session."""

    embedding: tuple[float, ...]
    model_name: str
    model_version: str

    def __post_init__(self) -> None:
        if not self.embedding:
            raise ValueError("session embedding must be non-empty")
        if not all(isfinite(float(value)) for value in self.embedding):
            raise ValueError("session embedding must contain finite floats only")
        if not sum(value * value for value in self.embedding) > 0.0:
            # Embeddings are L2-normalised at creation, so a vector with no
            # representable norm is malformed input; rejecting it here lets
            # trajectory math treat every loaded embedding as cosine-usable.
            # Sum of squares, not any(): components like 1e-300 are truthy
            # but their squares underflow to exactly the zero norm that
            # cosine_similarity rejects.
            raise ValueError("session embedding must have non-zero norm")
        if not self.model_name:
            raise ValueError("session embedding model_name must be non-empty")
        if not self.model_version:
            raise ValueError("session embedding model_version must be non-empty")

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": SESSION_EMBEDDING_SCHEMA_VERSION,
            "embedding": list(self.embedding),
            "model_name": self.model_name,
            "model_version": self.model_version,
        }

    @classmethod
    def from_dict(cls, data: object) -> SessionEmbedding:
        if not isinstance(data, dict):
            raise ValueError("session embedding payload must be an object")
        if data.get("schema_version") != SESSION_EMBEDDING_SCHEMA_VERSION:
            raise ValueError("unsupported session embedding schema_version")
        raw = data.get("embedding")
        if not isinstance(raw, list) or not raw:
            raise ValueError("session embedding must be a non-empty list")
        return cls(
            embedding=tuple(float(value) for value in raw),
            model_name=str(data.get("model_name") or ""),
            model_version=str(data.get("model_version") or ""),
        )


def save_session_embedding(path: Path, embedding: SessionEmbedding) -> None:
    """Atomically persist a private sidecar without recreating its owner."""
    atomic_write_text(
        path,
        json.dumps(embedding.to_dict(), indent=2, sort_keys=True),
        create_parent=False,
        file_mode=0o600,
    )


def load_session_embedding(path: Path) -> SessionEmbedding:
    """Load and validate an embedding sidecar, hardening legacy permissions.

    ``FileNotFoundError`` remains distinct so trajectory callers can count an
    ordinary legacy/missing embedding without treating it as malformed state.
    """
    data = json.loads(path.read_text())
    # Early sidecars were written with the process umask, commonly 0644.
    # Narrow them lazily as history is read — but only best-effort and only
    # after the read: a chmod failure (read-only mount, foreign-owned file)
    # must never turn a perfectly readable embedding into a hard error.
    if stat.S_IMODE(path.stat().st_mode) & 0o077:
        with contextlib.suppress(OSError):
            path.chmod(0o600)
    return SessionEmbedding.from_dict(data)


__all__ = [
    "SESSION_EMBEDDING_FILENAME",
    "SESSION_EMBEDDING_SCHEMA_VERSION",
    "SessionEmbedding",
    "load_session_embedding",
    "save_session_embedding",
]
